"""Portable oscillator state and 50 ms integration used by experiments 005 and 008."""
import math

NOTE_NAMES = ('До', 'До♯', 'Ре', 'Ре♯', 'Ми', 'Фа', 'Фа♯', 'Соль', 'Соль♯', 'Ля', 'Ля♯', 'Си')
STEP = .05
FREQUENCIES = (.17, .23, .31)
PAIRS = ((0, 1), (1, 2), (2, 0))
MIC_FULL_DRIVE_RMS = 2400
ENERGY_GATE = .65
SYNC_GATE = .73
PAUSE = 4.


def initial_state():
    return dict(phases=[0., 2., 4.], links=[.08] * 3, energy=.20, active_s=0.,
                since_emission_s=None, emissions=0, last_played=None)


def phase_synchrony(phases):
    return math.hypot(sum(map(math.cos, phases)), sum(map(math.sin, phases))) / 3


def advance(state, drive, coupled=True, playback_ready=True):
    """One 50 ms integration step. All phases use the same previous state."""
    phases = state['phases']
    speeds = [math.tau * f for f in FREQUENCIES]
    for k, (i, j) in enumerate(PAIRS):
        delta = phases[j] - phases[i]
        target = .08 + .04 * math.cos(delta) + .08 * drive
        state['links'][k] += STEP * .12 * (target - state['links'][k])
        if coupled:
            pull = state['links'][k] * math.sin(delta)
            speeds[i] += pull
            speeds[j] -= pull
    phases[:] = [(p + STEP * (v + .35 * (i + 1) * drive)) % math.tau
                 for i, (p, v) in enumerate(zip(phases, speeds))]
    sync = phase_synchrony(phases)
    target_energy = .32 + .60 * sync + .25 * drive
    state['energy'] += STEP * .28 * (min(1., target_energy) - state['energy'])
    state['active_s'] += STEP
    age = state['since_emission_s']
    if age is not None:
        state['since_emission_s'] = age + STEP
    if (playback_ready and state['energy'] >= ENERGY_GATE and sync >= SYNC_GATE
            and (age is None or state['since_emission_s'] >= PAUSE)):
        reason = dict(energy=state['energy'], energy_threshold=ENERGY_GATE,
                      synchrony=sync, synchrony_threshold=SYNC_GATE, drive=drive,
                      since_previous_emission_s=state['since_emission_s'], min_pause_s=PAUSE)
        state['energy'] *= .55
        state['emissions'] += 1
        state['since_emission_s'] = 0.
        return reason
    return None


def note_name(midi):
    return f'{NOTE_NAMES[midi % 12]}{midi // 12 - 1}'


def voice_parameters(state):
    a, b, c = state['phases']
    midi = 48 + round(18 * (1 + math.sin(a)))
    return {
        'note': note_name(midi),
        'hz': 440 * 2 ** ((midi - 69) / 12),
        'duration_s': .12 + .54 * (1 + math.cos(b)),
        'amplitude': .005 + .0075 * (1 + math.sin(c + b)),
        'brightness': .5 + .5 * math.cos(a + c),
        'attack_fraction': .04 + .18 * (1 + math.sin(b + c + a)),
    }
