"""Second opinion for 008 when phase and relative harmonic levels change in transit."""
from array import array
from itertools import accumulate
import math
from operator import mul

import audio_math_008 as fast
from contact_acoustics import RATE

STEP = RATE // 200  # 5 ms lag grid
DRIFT = RATE // 25  # at most 40 ms between the two halves
MIN_SCORE = .80
MIN_HALF = .60
MIN_BAND = .05  # require evidence in two different harmonics
_dot = getattr(math, 'sumprod', lambda a, b: sum(map(mul, a, b)))


def _templates(shape, n):
    # Whole cycles need not line up across windows. Fit sine and cosine at
    # each harmonic of the instantaneous synthesis frequency in each window.
    count = min(16, max(6, n // (2 * 480) * 2))
    width = min(480, n // count)
    starts = [round(i * (n - width) / (count - 1)) for i in range(count)]
    templates = []
    for start in starts:
        freqs = []
        for i in range(start, start + width):
            u = 5 * i / (n - 1)
            j = min(int(u), 4)
            freqs.append((shape[j] + (shape[j+1] - shape[j]) * (u-j)) * math.tau / RATE)
        phases = list(accumulate(freqs))
        templates.append([[trig(k * p) for p in phases]
                          for k in (1, 2, 3) for trig in (math.sin, math.cos)])
    return starts, templates


def _powers(samples, starts, templates, offsets):
    """Yield input power and three quadrature projection powers per block."""
    width = len(templates[0][0])
    backend = fast.backend()
    if backend is not None:
        packed = fast.packed((v for block in templates for wave in block for v in wave))
        raw = backend.contourPowers(packed, fast.packed(samples, 'h'), fast.packed(starts, 'i'),
                                    fast.packed(offsets, 'i'), width)
        return array('d', bytes(raw))
    result = array('d')
    for offset in offsets:
        for pos, waves in zip(starts, templates):
            x = samples[offset+pos:offset+pos+width]
            power = _dot(x, x)
            result.append(power)
            for k in (0, 2, 4):
                result.append(2 * (_dot(x, waves[k])**2 + _dot(x, waves[k+1])**2) / width)
    return result


def _halves(samples, starts, templates, offsets):
    values = _powers(samples, starts, templates, offsets)
    half = len(starts) // 2
    width = len(templates[0][0])
    for pos in range(0, len(values), half * 4):
        block = values[pos:pos+half*4]
        power = sum(block[::4])
        # Energy alone could reward a single loud matching fragment.
        support = sum(block[i] >= 4*width and sum(block[i+1:i+4]) >= .50*block[i]
                      for i in range(0, len(block), 4))
        bands = [sum(block[k::4]) for k in (1, 2, 3)]
        score = min(1., sum(bands) / power) if power else 0.
        yield score, power, bands, support


def _search(samples, starts, templates, first, last):
    offsets = list(range(first, last+1, STEP))
    if offsets[-1] != last:
        offsets.append(last)
    parts = list(_halves(samples, starts, templates, offsets))
    best = None
    for a, left in zip(offsets, parts[::2]):
        if left[0] < MIN_HALF or left[3]*4 < len(starts):
            continue
        for b, right in zip(offsets, parts[1::2]):
            if abs(b-a) > DRIFT or right[0] < MIN_HALF or right[3]*4 < len(starts):
                continue
            total = left[1] + right[1]
            bands = [(x+y)/total for x, y in zip(left[2], right[2])]
            if sorted(bands)[1] < MIN_BAND:
                continue
            score = min(1., sum(bands))
            if best is None or score > best[0]:
                best = score, a, b, bands
    return best


def match(ref, shape, mic, onset):
    """Bounded search, with an independent control of equal length at the tail."""
    n = len(ref)
    first, last = onset, onset + RATE//2
    control = len(mic) - n - RATE//2
    if (n < 6 * (RATE//25) or control <= last+n or len(shape) != 6
            or max(shape) - min(shape) < 30):
        return None
    starts, templates = _templates(shape, n)
    # A plan alone is insufficient if the recorded output differs from it.
    if any(part[0] < .85 for part in _halves(ref, starts, templates, [0])):
        return None
    best = _search(mic, starts, templates, first, last)
    if not best or best[0] < MIN_SCORE:
        return None
    score, start, end, bands = best
    background = _search(mic, starts, templates, control, len(mic)-n)
    baseline = background[0] if background else 0.
    if score < 1.7 * baseline:
        return None
    return dict(score=round(score, 4), start=start, end_lag=end,
                bands=[round(x, 4) for x in bands], control=round(baseline, 4))
