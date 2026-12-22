"""Look for the dispatched 007 waveform in the physical input, even below the burst gate."""
import math
import audio_math_008 as fast
from statistics import median
from itertools import accumulate
from operator import mul

from contact_acoustics import CLIP, RATE, WINDOW, Event, rms

RESPONSE_START = .85
RESPONSE_END = .5 + 5  # Five seconds after the half-second form, also used for silent controls.
CAPTURE_FRAMES = 68 * RATE // 10  # Include a full 1.2 s response and a quiet margin.

def foreground_contrast(mic, events):
    """Find a sustained change relative to the typical level in the same frequency band."""
    if len(mic) < WINDOW or not any(mic):
        return None
    frame = RATE // 25  # 40 ms
    masked = [(e['delay_s'], e['delay_s'] + e['duration_s']) for e in events
              if e['kind'] in ('own_sound', 'possible_echo', 'input_peak') or e['correlation'] >= .32]
    response_end = RESPONSE_END if len(mic) >= CAPTURE_FRAMES else 2.65
    offsets = [p for p in range(0, min(len(mic), CAPTURE_FRAMES) - frame + 1, frame)
               if p / RATE >= RESPONSE_START and
               max(map(abs, mic[p:p+frame])) < CLIP and
               not any(p / RATE < end and (p + frame) / RATE > start for start, end in masked)]
    if len(offsets) < 15:
        return None
    best = None
    for low, high in ((125, 400), (400, 1000), (1000, 2200), (2200, 3500)):
        samples = _bandpass(mic, low, high)
        levels = {p: rms(samples[p:p + frame]) for p in offsets}
        floor = max(2., median(levels.values()))
        for p in offsets:
            if p / RATE > response_end or p + frame not in levels or p + 2 * frame not in levels:
                continue
            level = min(levels[p], levels[p + frame], levels[p + 2 * frame])
            db = 20 * math.log10(max(level, 1.) / floor)
            distinct = level >= 18 and db >= 6
            if best is None or (distinct, db) > best[:2]:
                best = distinct, db, p
    if best is None:
        return None
    distinct, db, p = best
    return dict(distinct=distinct, db=round(db, 1), delay_s=p / RATE)


def _bandpass(samples, low, high):
    # Constant-peak bandpass biquad. Apply the same filter to the reference and input.
    center = math.sqrt(low * high)
    omega = math.tau * center / RATE
    alpha = math.sin(omega) * (high - low) / (2 * center)
    b = alpha / (1 + alpha)
    a1 = 2 * math.cos(omega) / (1 + alpha)
    a2 = (1 - alpha) / (1 + alpha)
    x1 = x2 = y1 = y2 = 0.
    output = []
    for x in samples:
        y = b * (x - x2) + a1 * y1 - a2 * y2
        output.append(y)
        x2, x1, y2, y1 = x1, x, y1, y
    return output


def _dot(a, b):
    return sum(map(mul, a, b))


_sumprod = getattr(math, 'sumprod', _dot)


def second_harmonic(ref, shape):
    # Squaring doubles the phase of a sweep. Remove DC before matching echoes.
    return _bandpass([v*v for v in ref], 2 * min(shape) - 20, 2 * max(shape) + 20)


def quiet_return(ref, mic, shape, onset, *, harmonic=False, max_delay_s=.22):
    """Require a close match in the output window and a weaker match in a later control window."""
    low, high = max(1, min(shape) - 20), min(RATE / 2 - 1, max(shape) + 20)

    def filtered(samples):
        return _bandpass(_bandpass(samples, low, high), low, high)[::2]

    template = filtered(ref)
    signal = filtered(mic)
    n = len(template)
    energy = _sumprod(template, template)
    earliest = max(0, onset // 2 - RATE // 200)  # tolerate 10 ms of alignment error
    latest = (onset + round(max_delay_s * RATE)) // 2
    control_start = len(signal) - n - (latest - earliest)
    if energy == 0 or control_start <= latest + n:
        return None

    threshold = .65 if harmonic else .50
    backend = fast.backend()
    if backend is not None:
        best, position, control = backend.band(fast.packed(template), fast.packed(signal),
                                                earliest, latest, control_start, threshold, energy)
        pos = int(position)
        if best < threshold:
            return None
    else:
        powers = list(accumulate((v*v for v in signal), initial=0.))

        def score(pos):
            power = powers[pos+n] - powers[pos]
            if power < 4 * n:  # below two PCM counts RMS in this band
                return 0.
            return abs(_sumprod(template, signal[pos:pos+n])) / math.sqrt(energy * power)

        best, pos = max((score(i), i) for i in range(earliest, latest + 1))
        if best < threshold:
            return None
        control = max(score(i) for i in range(control_start, len(signal)-n+1))
    if best < 1.7 * control:
        return None
    # Both halves must follow the dispatched phase trajectory at the same delay.
    parts = []
    for a, b in ((0, n//2), (n//2, n)):
        x, y = template[a:b], signal[pos+a:pos+b]
        norm = math.sqrt(_sumprod(x,x) * _sumprod(y,y))
        parts.append(_sumprod(x,y) / norm if norm else 0.)
    if parts[0] * parts[1] <= 0 or min(map(abs, parts)) < .30:
        return None
    arrival = 2 * pos
    return Event('own_sound', round(arrival/RATE, 3), len(ref)/RATE,
                 round(rms(mic[arrival:arrival+len(ref)])), round(best, 3), 0,
                 'Совпала вторая гармоника сигнала; проверено по фону' if harmonic else
                 'Совпали обе половины формы в полосе сигнала; проверено по фону')
