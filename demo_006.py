"""Отделяем повтор внешнего тона от возврата сигнала и его эха."""
from demo_audio import folder, pcm, tone, write
from contact_acoustics import RATE, WINDOW, observe, probe


def trials(background_tone=False):
    history = []
    for sent in (False, True, True):
        audio = [0] * WINDOW
        ref = probe(320, amplitude=1600) if sent else []
        if sent:
            for delay, divisor in ((.08, 1), (.4, 2)):
                start = round(delay * RATE)
                audio[start:start+len(ref)] = [x // divisor for x in ref]
        if sent or background_tone:
            audio[RATE:RATE+RATE//4] = tone(RATE, 640, .25, 1100)
        events = observe(ref, audio, 3, history)
        history.append(dict(sent=sent, events=[e.record() for e in events]))
        yield audio, events


if __name__ == '__main__':
    directory = folder('006')
    for background in (False, True):
        print('Контроль с тоном' if background else 'Контроль без тона')
        for number, (audio, events) in enumerate(trials(background), 1):
            print(number, ' '.join(f'{e.delay_s:.2f} с {e.kind}' for e in events) or 'тишина')
            if not background:
                write(directory / f'input-{number}.wav', RATE, pcm(audio))
