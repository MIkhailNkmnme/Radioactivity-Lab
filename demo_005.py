"""Опыт 005. Повтор численного сравнения при одинаковом входе."""
from oscillators_005 import STEP, advance, initial_state


def comparison():
    print('Модельный тест · три этапа по 60 с · одинаковое начальное состояние')
    stages = (('А · тишина', False), ('Б · тестовый вход', True), ('В · вход отключён', False))
    for coupled in (True, False):
        state = initial_state()
        for stage, input_enabled in stages:
            before = state['emissions']
            for i in range(round(60 / STEP)):
                drive = .7 if input_enabled and i % 140 < 36 else 0.
                advance(state, drive, coupled)
            print(f"{'Со связью' if coupled else 'Без связи'} · {stage} · "
                  f"событий {state['emissions'] - before} · энергия {state['energy']:.3f}")


if __name__ == '__main__':
    comparison()
