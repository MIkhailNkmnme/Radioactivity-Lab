"""Слышимая демонстрация синтеза 008 без микрофона, сети и рабочей памяти."""
import struct
import tempfile
import wave
from pathlib import Path

import continuation_008 as lab
from contact_acoustics import RATE
from experience_007_core import INITIAL
from experience_007_model import Contingency
from oscillators_005 import initial_state


def examples():
    state = lab.seed_state(initial_state(), Contingency().counts, INITIAL, [])
    count = 0
    for _ in range(1800 * RATE // lab.TICK):
        if lab.advance_frames(state, lab.TICK, ready=True):
            samples, plan = lab.render(state, peak=2400)
            yield state['oscillators']['active_s'], samples, plan
            count += 1
            if count == 8:
                return


def main():
    folder = Path(tempfile.mkdtemp(prefix='example-', dir='.'))
    path = folder / 'lab-008.wav'
    with wave.open(str(path), 'wb') as audio, (folder / 'events.tsv').open('w', encoding='utf-8') as table:
        audio.setparams((1, 2, RATE, 0, 'NONE', 'NONE'))
        print('Номер', 'Начало в модели, с', 'Начало в WAV, с', 'Длительность, с',
              'Исходные формы', 'Контур, Гц', sep='\t', file=table)
        for i, (at, samples, plan) in enumerate(examples(), 1):
            if i > 1:
                audio.writeframesraw(bytes(2 * RATE))
            start = audio.tell()/RATE
            audio.writeframesraw(struct.pack(f'<{len(samples)}h', *samples))
            families = ' + '.join(f'{f[-1].upper()} {w:.0%}' for f, _, w in plan['parents'])
            hz = ' → '.join(str(round(v)) for v in plan['hz'])
            print(i, round(at, 3), round(start, 3), round(len(samples)/RATE, 4),
                  families, hz, sep='\t', file=table)
            print(f'{i}. {at:.2f} с модели · {start:.2f} с WAV · {families} · {hz} Гц')
    print(f'Звук сохранён в {path}. Между сигналами оставлена одна секунда.')


if __name__ == '__main__':
    main()
