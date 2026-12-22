"""Один и тот же вход до и после восстановления накопленного состояния."""
import json
from demo_audio import folder, pcm, tone, write
from memory_004 import RATE, audio_metrics, default_state, synthesize, update_state


def repeat(state):
    rms, zcr, _ = audio_metrics(pcm(tone(RATE, 440, .4, 3000)))
    return update_state(state, rms, zcr, threshold=650)


if __name__ == '__main__':
    directory = folder('004')
    path = directory / 'state.json'
    first = repeat(default_state())
    state = first
    for _ in range(18):
        state = repeat(state)
    path.write_text(json.dumps(state, indent=2), encoding='utf-8')
    last = repeat(json.loads(path.read_text(encoding='utf-8')))
    for state in (first, last):
        print(f"Ответ {state['responses']} · {state['pitch_hz']} Гц · отношение {state['ratio']}")
    write(directory / 'memory.wav', RATE, synthesize(first) + bytes(RATE) + synthesize(last))
