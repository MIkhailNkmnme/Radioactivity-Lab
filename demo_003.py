"""Опыт 003. Тестовый вход по 100 мс и синтез после паузы."""
import array
import math
import statistics
import sys
from demo_audio import folder, pcm, tone, write

RATE = 16000

MAX_AMPLITUDE = .025


def rms(raw):
    values = array.array('h')
    values.frombytes(raw)
    if sys.byteorder != 'little':
        values.byteswap()
    if not values:
        return 0.0
    return math.sqrt(sum(value * value for value in values) / len(values))


def synthesize(frequency, duration=0.48):
    """Quiet original two-oscillator sound with attack/release fades."""
    samples = array.array('h')
    n = round(RATE * duration)
    for i in range(n):
        t = i / RATE
        attack = min(1.0, i / (0.05 * RATE))
        release = min(1.0, (n - 1 - i) / (0.20 * RATE))
        env = max(0.0, min(attack, release)) ** 1.5
        osc = 0.75 * math.sin(2 * math.pi * (frequency * t + 0.8 * t * t))
        osc += 0.25 * math.sin(2 * math.pi * (frequency * 1.47 * t))
        sample = int(max(-1, min(1, osc)) * MAX_AMPLITUDE * env * 32767)
        samples.append(sample)
    if sys.byteorder != 'little':
        samples.byteswap()
    return samples.tobytes()


def reply_at(blocks):
    threshold = max(650., 3.5 * statistics.median(rms(b) for b in blocks[:30]))
    loud = quiet = 0
    peak = 0.
    for index, block in enumerate(blocks[30:], 30):
        level = rms(block)
        if loud < 3:
            loud = loud + 1 if level >= threshold else 0
            if loud == 3:
                peak = level
        else:
            peak = max(peak, level)
            quiet = quiet + 1 if level < .65 * threshold else 0
            if quiet == 9:
                target = 158 + 20 * min(3., max(0., peak / threshold - 1))
                return index + 1, round(.92 * 175 + .08 * target, 3)
    return None


if __name__ == '__main__':
    silence = bytes(2 * (RATE // 10))
    note = pcm(tone(RATE, 440, .1, 2000))
    blocks = [silence] * 30 + [note] * 4 + [silence] * 9
    end, hz = reply_at(blocks)
    print(f'Начало ответа {end / 10:.1f} с · частота {hz} Гц')
    write(folder('003') / 'exchange.wav', RATE, b''.join(blocks[:end]) + synthesize(hz))
