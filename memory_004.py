"""Обработка сигнала и изменение состояния в опыте 004."""
import array
import math
import sys

RATE = 16000
DEFAULT_VOLUME = 2.5


def samples_from_raw(raw):
    if len(raw) % 2:
        raise ValueError('Неполный PCM-отсчёт')
    buf = array.array('h')
    buf.frombytes(raw)
    if sys.byteorder != 'little':
        buf.byteswap()
    return buf


def audio_metrics(raw):
    data = samples_from_raw(raw)
    if not data:
        return 0.0, 0.0, 0
    mean = sum(data) / len(data)
    rms = math.sqrt(sum((x - mean) ** 2 for x in data) / len(data))
    crossings = sum((a < mean <= b or b < mean <= a)
                    for a, b in zip(data, data[1:]))
    return rms, crossings / max(len(data) - 1, 1), max(abs(x) for x in data)


def default_state():
    return {
        'version': 1,
        'responses': 0,
        'pitch_hz': 169.0,
        'ratio': 1.41,
        'coupling': 0.22,
        'phase_memory': 0.0,
        'average_peak': 0.0,
        'average_zcr': 0.0,
    }


def clamp(value, low, high):
    return min(high, max(low, value))


def update_state(state, peak, zcr, threshold):
    """Небольшая ограниченная адаптация от признаков прошлого события.

    Числа изменяются медленно и сохраняются между запусками. Это не
    обучение языку и не оценка эмоционального состояния человека.
    """
    new = dict(state)
    intensity = clamp(peak / max(threshold, 1.0) - 1.0, 0.0, 3.0)
    texture = clamp(zcr * 12.0, 0.0, 1.0)
    new['pitch_hz'] = round(clamp(0.96 * new['pitch_hz'] +
                                      0.04 * (145 + 14 * intensity + 16 * texture), 125, 230), 3)
    new['ratio'] = round(clamp(0.97 * new['ratio'] +
                                   0.03 * (1.24 + 0.20 * texture), 1.18, 1.76), 5)
    new['coupling'] = round(clamp(0.94 * new['coupling'] +
                                      0.06 * (0.12 + 0.22 * intensity / 3), 0.04, 0.48), 5)
    new['phase_memory'] = round((new['phase_memory'] + 0.18 + 0.6 * texture) % (2 * math.pi), 6)
    new['average_peak'] = round(0.85 * new['average_peak'] + 0.15 * peak, 2)
    new['average_zcr'] = round(0.85 * new['average_zcr'] + 0.15 * zcr, 5)
    new['responses'] += 1
    return new


def synthesize(state, volume=DEFAULT_VOLUME):
    """Создаёт короткий звуковой сигнал с заданной амплитудой."""
    amplitude = volume * 32767 / 100
    duration = 0.34 + 0.04 * math.sin(state['phase_memory'])
    count = round(RATE * duration)
    output = array.array('h')
    phase_a = 0.0
    phase_b = state['phase_memory']
    for i in range(count):
        t = i / RATE
        env = min(1.0, t / 0.045, (duration - t) / 0.13)
        env = clamp(env, 0, 1) ** 2
        # Колебания связаны, но исходят из собственного состояния модели,
        # а не из записи, текста или готовой человеческой интонации.
        freq_a = state['pitch_hz'] * (1 + 0.02 * math.sin(phase_b * 0.17))
        freq_b = state['pitch_hz'] * state['ratio'] * (
            1 + 0.017 * state['coupling'] * math.sin(phase_a * 0.21))
        phase_a += 2 * math.pi * freq_a / RATE
        phase_b += 2 * math.pi * freq_b / RATE
        signal = 0.7 * math.sin(phase_a) + 0.3 * math.sin(phase_b)
        value = int(clamp(signal * env * amplitude, -32767, 32767))
        output.append(value)
    if sys.byteorder != 'little':
        output.byteswap()
    return output.tobytes()
