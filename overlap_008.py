"""Find sustained external tones during 008 playback outside the emitted harmonics."""
import math
import statistics

from contact_acoustics import CLIP, RATE, event_threshold

# A Hann window of 40 ms resolves 25 Hz bins. Two bins on either side of each
# harmonic cover its main lobe. Use the whole sweep so a delayed echo is masked too.
FRAME = RATE // 25
STEP = FRAME // 2
WINDOW = [0.5 - 0.5 * math.cos(math.tau*i/FRAME) for i in range(FRAME)]
BINS = [(hz, 2 * math.cos(math.tau*hz/RATE)) for hz in range(100, 1201, 25)]


def external_bins(shape):
    if not shape:
        return BINS
    low, high = min(shape), max(shape)
    return [(hz, coeff) for hz, coeff in BINS if not any(
        k*low-50 <= hz <= k*high+50 for k in range(1, int((hz+50)/low)+1))]


def strongest_tone(block, bins, floor):
    if max(map(abs, block)) >= CLIP:
        return None
    samples = [x*w for x, w in zip(block, WINDOW)]
    level = math.sqrt(sum(x*x for x in samples) / FRAME)
    if level < floor/2:
        return None
    best, pitch = 0., 0
    for hz, coeff in bins:
        a = b = 0.
        for x in samples:
            a, b = x + coeff*a - b, a
        power = a*a + b*b - coeff*a*b
        if power > best:
            best, pitch = power, hz
    rms = math.sqrt(best*8) / FRAME
    return (pitch, rms) if rms >= max(floor, .08*level) else None


def simultaneous_events(mic, shape, arrival, frames, noise, history):
    """Track a separate pitch for at least 100 ms. Times stay relative to dispatch."""
    bins = external_bins(shape)
    if not bins or frames < FRAME:
        return []
    floor = event_threshold(noise)
    events = []
    pitches, levels = [], []
    start = arrival

    def finish():
        duration = (len(pitches)-1)*STEP + FRAME
        if (not pitches or duration < RATE//10 or start < arrival-STEP or
                start+FRAME > arrival+frames):
            return
        pitch = int(statistics.median(pitches))
        delay = start/RATE
        def similar(e):
            return abs((e.get('pitch_hz') or 0)-pitch) <= .12*pitch
        controls = [t for t in history[-20:] if not t['sent']]
        repeated = any(t['sent'] and any(e.get('response_like') and similar(e)
                       and abs(e['delay_s']-delay) <= .25 for e in t['events']) for t in history[-20:])
        background = any(any(similar(e) for e in t['events']) for t in controls)
        candidate = bool(shape and repeated and any(t.get('overlap_checked') for t in controls) and not background)
        events.append(dict(kind='candidate_response' if candidate else 'uncertain', delay_s=round(delay,3),
            duration_s=round(duration/RATE,3), rms=round(statistics.mean(levels)), pitch_hz=pitch,
            response_like=bool(shape), overlap=True, pitch_contour=list(pitches), correlation=0.,
            reason='Отдельный тон во время сигнала' if shape else 'Тон в контрольной тишине'))

    # A tone already present before playback must not gain a new onset at arrival.
    pre_roll = min(arrival//STEP, 5)*STEP
    for pos in range(arrival-pre_roll, len(mic)-FRAME+1, STEP):
        if not pitches and pos+FRAME > arrival+frames:
            break
        tone = strongest_tone(mic[pos:pos+FRAME], bins, floor)
        if pitches and (tone is None or abs(tone[0]-pitches[-1]) > max(50, .15*pitches[-1])):
            finish()
            pitches.clear()
            levels.clear()
        if tone is not None:
            if not pitches and pos+FRAME > arrival+frames:
                break
            if not pitches:
                start = pos
            pitches.append(tone[0])
            levels.append(tone[1])
    finish()
    return events
