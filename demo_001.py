"""Первый генератор. Ограниченный по времени вариант с повторяемым шумом."""
import math
import random
from demo_audio import folder, pcm, write

RATE = 16000


def generate(seconds=16):
    rng = random.Random(1)
    a = b = 0.
    for i in range(round(seconds * RATE)):
        t = i / RATE
        f1 = 125 + 38 * math.sin(.41 * t + math.sin(.07 * t))
        f2 = 190 + 57 * math.sin(.23 * t + .08 * a)
        a += math.tau * f1 / RATE
        b += math.tau * f2 / RATE
        activity = (1 + math.sin(.9 * t + math.sin(.17 * t))) / 2
        gain = .015 + .09 * activity ** 3
        sample = .65 * math.sin(a) + .3 * math.sin(b) + .05 * rng.uniform(-1, 1)
        yield int(32767 * gain * sample)


if __name__ == '__main__':
    write(folder('001') / 'first.wav', RATE, pcm(generate()))
