"""Signal generation and offline observations for experiment 006 (mono, 8 kHz)."""
import math
import audio_math_008 as fast
import statistics
from dataclasses import asdict, dataclass

RATE = 8000
BLOCK = RATE // 50
WINDOW = 3 * RATE
DURATION = .18
AMPLITUDE = 260  # Less than 0.8% of signed 16-bit full scale.
CLIP = 30000


def end_frequency(hz, duration):
    return min(RATE / 2 - 1, hz + 900 * duration)


def probe(frequency, duration=DURATION, amplitude=AMPLITUDE):
    if not 0 < frequency < RATE / 2 or not math.isfinite(duration) or duration <= 0 or not 0 <= amplitude <= 32767:
        raise ValueError('Параметры сигнала вне диапазона PCM')
    count = max(1, round(RATE * duration))
    duration = count / RATE
    sweep = (end_frequency(frequency, duration) - frequency) / duration
    fade = min(count / 2, .04 * RATE)
    return [round(amplitude * math.sin(math.pi / 2 * min(1., i / fade, (count-1-i) / fade))**2 *
                  math.sin(math.tau * (frequency*i/RATE + sweep/2*(i/RATE)**2)))
            for i in range(count)]


def return_in_band(audio, hz, duration):
    crossings = [i for i in range(1, len(audio)) if audio[i-1] <= 0 < audio[i]]
    if len(crossings) < 3:
        return False
    measured = RATE * (len(crossings)-1) / (crossings[-1]-crossings[0])
    return hz * .9 <= measured <= end_frequency(hz, duration) * 1.1


def rms(samples):
    return math.sqrt(sum(x*x for x in samples) / len(samples)) if samples else 0.


@dataclass
class Event:
    kind: str
    delay_s: float
    duration_s: float
    rms: int
    correlation: float
    pitch_hz: int
    reason: str
    response_like: bool = False

    def record(self):
        return asdict(self)


def match(reference, audio, start, end):
    """Normalized matched filter; search around a measured onset including room latency."""
    # Compare the same number of points for a short beep and a long sweep. A staggered
    # grid includes both sample parities, including for notes near the Nyquist frequency.
    step = max(1, len(reference) // 160)
    indices = [min(i + ((i // step) % 2 if step > 1 else 0), len(reference)-1)
               for i in range(0, len(reference), step)]
    template = [reference[i] for i in indices]
    energy = sum(x*x for x in template)
    best, arrival = 0., start
    if not energy:
        return best, arrival
    first, last = max(0, start - RATE//12), min(end, len(audio)-len(reference))
    backend = fast.backend()
    if backend is not None and first <= last:
        found = backend.alignment(fast.packed(template), fast.packed(indices, 'i'),
                                  fast.packed(audio, 'h'), float(energy), first, last)
        if found >= 0:
            best, arrival = 1., found  # Full-precision verification below.
    else:
        for offset in range(first, last+1):
            part = [audio[offset+i] for i in indices]
            power = sum(x*x for x in part)
            if power:
                score = abs(sum(a*b for a,b in zip(template, part))) / math.sqrt(energy * power)
                if score > best:
                    best, arrival = score, offset
    # Recheck the best alignment on all samples; a few matching points in noise
    # should not increase the confidence reported for the complete sound.
    if best:
        segment = audio[arrival:arrival+len(reference)]
        power = sum(x*x for x in segment) * sum(x*x for x in reference)
        best = abs(sum(a*b for a,b in zip(reference, segment))) / math.sqrt(power) if power else 0.
    return best, arrival


def periodic_pitch(samples):
    # Normalized autocorrelation of a central slice rejects most impulsive/broadband noise.
    part = samples[::2]
    mid = len(part)//2
    part = part[max(0, mid-160):mid+160]
    if len(part) < 150:
        return 0
    best, pitch = .80, 0
    for lag in range(4, 51):
        a, b = part[lag:], part[:-lag]
        power = math.sqrt(sum(x*x for x in a) * sum(x*x for x in b))
        score = sum(x*y for x,y in zip(a,b)) / power if power else 0.
        if score > best + .008:
            best, pitch = score, round(RATE / (2*lag))
    return pitch


def bursts(audio, threshold):
    start = last = None
    for i in range(0, len(audio), BLOCK):
        if rms(audio[i:i+BLOCK]) >= threshold:
            if start is None:
                start = i
            last = i
        elif start is not None and i-last >= 2*BLOCK:
            yield start, min(last+BLOCK, len(audio))
            start = None
    if start is not None:
        yield start, min(last+BLOCK, len(audio))


def event_threshold(noise):
    return max(18., noise*3)


def observe(reference, audio, noise, history, *, playback_confirmed=False, response_window=None,
            max_response_seconds=1.2, alternate_reference=None):
    """All delays are relative to dispatch (or the start of a silent control)."""
    events = []
    if not audio or (response_window is None and max(map(abs, audio)) >= CLIP):
        return [Event('uncertain', 0., 0., 0, 0., 0, 'Нет входа или перегрузка')]
    recent = history[-20:]
    direct_delays = [e['delay_s'] for t in recent if t['sent'] for e in t['events']
                     if e['kind'] == 'own_sound']
    tails = [e['delay_s'] + e['duration_s'] for t in recent if t['sent'] for e in t['events']
             if e['kind'] == 'possible_echo']
    direct_latency = statistics.median(direct_delays) if direct_delays else None
    probe_seconds = len(reference) / RATE
    first_response, last_response = response_window or (0., probe_seconds + (2.4 - DURATION))
    echo_guard = max(probe_seconds+.28, max(tails, default=0.)+.08)
    for start, end in bursts(audio, event_threshold(noise)):
        if response_window and max(map(abs, audio[start:end])) >= CLIP:
            events.append(Event('input_peak', start/RATE, (end-start)/RATE, round(rms(audio[start:end])),
                                0., 0, 'Высокий пик в этом звуке'))
            continue
        score, arrival = match(reference, audio, start, end) if reference else (0., start)
        if alternate_reference is not None and score < .68:
            alternate_score, alternate_arrival = match(alternate_reference, audio, start, end)
            if alternate_score > score:
                score, arrival = alternate_score, alternate_arrival
        delay = start / RATE
        duration = (end-start)/RATE
        pitch = periodic_pitch(audio[start:end])
        response_like = False
        if response_window and score >= .32 and max(map(abs, audio[arrival:arrival+len(reference)]), default=0) >= CLIP:
            kind, reason = 'uncertain', 'Высокий пик в участке сравнения с сигналом'
        elif score >= .68:
            delay = arrival/RATE
            direct = (delay <= .22 if direct_latency is None else abs(delay-direct_latency) <= .08)
            direct = direct and not any(e.kind == 'own_sound' for e in events)
            kind = 'own_sound' if direct else 'possible_echo'
            reason = 'Совпала форма отправленного сигнала'
        elif reference and (score >= .32 or delay < echo_guard):
            kind, reason = 'uncertain', 'Сигнал мог смешаться с отражением'
        elif (not reference or not pitch or duration < .1
              or (max_response_seconds is not None and duration > max_response_seconds)
              or not first_response <= delay <= last_response):
            kind, reason = 'unrelated_external', 'Фон, короткий шум или звук вне окна ответа'
        else:
            response_like = playback_confirmed or any(e.kind == 'own_sound' for e in events)

            def similar(e):
                return (e['pitch_hz'] and abs(e['pitch_hz']-pitch) <= .12*pitch
                        and abs(e['delay_s']-delay) <= .25)
            repeated = any(t['sent'] and any(e.get('response_like') and similar(e)
                                             for e in t['events']) for t in recent)
            controls = [t for t in recent if not t['sent']]
            in_background = any(any(e['pitch_hz'] and abs(e['pitch_hz']-pitch) <= .12*pitch
                                    for e in t['events']) for t in controls)
            if response_like and repeated and controls and not in_background:
                kind, reason = 'candidate_response', 'Повтор после сигнала с близкой задержкой, в контрольной тишине отсутствовал'
            else:
                kind, reason = 'uncertain', 'Для связи с сигналом недостаточно совпадений'
        events.append(Event(kind, round(delay, 3), round(duration, 3), round(rms(audio[start:end])),
                            round(score, 3), pitch, reason, response_like))
    return events
