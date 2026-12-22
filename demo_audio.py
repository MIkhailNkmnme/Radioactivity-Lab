"""Готовит отдельный каталог для каждого запуска и монофонические WAV."""
import math
from pathlib import Path
import struct
import tempfile
import wave


def folder(number):
    return Path(tempfile.mkdtemp(prefix=f'example-{number}-', dir='.'))


def pcm(samples):
    values = list(samples)
    return struct.pack(f'<{len(values)}h', *values)


def tone(rate, frequency, seconds, peak):
    return [round(peak * math.sin(math.tau * frequency * i / rate))
            for i in range(round(rate * seconds))]


def write(path, rate, raw):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'NONE'))
        stream.writeframes(raw)
    print(path)
