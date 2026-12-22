"""Portable 008 core. Time advances from captured frames, independent of wall clock and I/O."""
from copy import deepcopy
import math
import statistics
import random

import contact_acoustics as ac
import contour_008
import relation_008
from audio_math_008 import stage
from experience_007_acoustic import contour, continuation, synth
from experience_007_hearing import quiet_return, second_harmonic
from overlap_008 import simultaneous_events
from experience_007_model import Contingency
from oscillators_005 import STEP, advance, voice_parameters

FORMS = ('form_a', 'form_b', 'form_c')
MIN_VOICE_FRAMES = 3  # Two zero endpoints and at least one interior sample.
MAX_SECONDS = 4
MAX_PEAK = 32767
CALIBRATION_PEAK = 260
MISSED_RETURN = 'Свой сигнал не услышан'
TICK = round(STEP * ac.RATE)


def archived_voice(shape):
    return dict(hz=list(shape), seconds=.5, envelope='007', brightness=0.)


def remember(repertoire, family, voice):
    """Slots are stable within a family. Equal sounds reuse the same slot."""
    variants = repertoire[family]
    try:
        return variants.index(voice)
    except ValueError:
        variants.append(voice)
        return len(variants)-1


def seed_state(oscillators, counts, shapes, history):
    repertoire = {family: [archived_voice(shapes[family])] for family in FORMS}
    return dict(version=2, oscillators=deepcopy(oscillators), counts=deepcopy(counts),
                repertoire=repertoire, history=list(history)[-20:], drive=0., color=0.,
                seconds=.5, interval=18., brightness=.4, remainder=0, control_due=False)


def tick(state, ready):
    osc = state['oscillators']
    age = osc['since_emission_s']
    reason = advance(osc, state['drive'], playback_ready=ready and (age is None or age >= state['interval']))
    voice = voice_parameters(osc)
    # A slow envelope retains continuity across emissions and checkpoints.
    alpha = -math.expm1(-STEP / 8)
    # Map the inherited oscillator's duration range (0.12–1.20 s) onto 008's range.
    duration_phase = min(1., max(0., (voice['duration_s'] - .12) / 1.08))
    # Follow the duration phase within four ticks. The 8 s smoothing used for
    # timbre would average away even the entire short half of its cycle.
    state['seconds'] += -math.expm1(-1/4) * (MAX_SECONDS * duration_phase - state['seconds'])
    for name, target in (('interval', 15 + 15*(1-osc['energy'])),
                         ('brightness', voice['brightness'])):
        state[name] += alpha*(target-state[name])
    state['drive'] *= math.exp(-STEP/2)
    state['color'] *= math.exp(-STEP/18)
    return reason


def ambient(state, level, floor):
    """The excess room level can perturb the clock even far outside a reply window."""
    if level < 6000:
        state['drive'] = max(state['drive'],min(1.,max(0., level - max(16.,2*floor))/2400.))


def advance_frames(state, frames, ready=False):
    steps, state['remainder'] = divmod(state['remainder'] + frames, TICK)
    emission = None
    for _ in range(steps):
        emission = tick(state, ready and emission is None) or emission
    return emission


def select_voice(state):
    """Sample with replacement. Age, novelty and number of siblings do not weight a family."""
    osc = state['oscillators']
    phases = osc['phases']
    rng = random.Random(f"{osc['active_s'].hex()}:{osc['emissions']}")
    model = Contingency()
    model.counts = state['counts']
    weights = [math.exp(2*math.cos(p-i*math.tau/3) + 3*model.score(form))
               for i, (p, form) in enumerate(zip(phases, FORMS))]
    repertoire = state['repertoire']

    def pick():
        family = rng.choices(FORMS, weights=weights)[0]
        slot = rng.randrange(len(repertoire[family]))
        return family, slot, repertoire[family][slot]

    family, slot, first = pick()
    if rng.random() >= (1-math.cos(phases[1]-phases[0]))/2:
        return first, [(family, slot, 1.)]

    second_family, second_slot, second = pick()
    share = .5 + .25*math.sin(phases[2])
    # Follow the same internal trajectory as the live clock over the projected sound.
    projected = dict(state, oscillators=deepcopy(osc))
    voice_frames = max(MIN_VOICE_FRAMES, round(state['seconds'] * ac.RATE))
    frames = 0
    hz = []
    for j, (a, b) in enumerate(zip(first['hz'], second['hz'])):
        until = round((voice_frames-1)*j/5)
        advance_frames(projected, until-frames)
        frames = until
        p = projected['oscillators']['phases']
        shift = .45*math.sin(p[0]) + .16*projected['color'] + .20*math.sin(p[1]+math.tau*j/5)
        mixed = 2**(share*math.log2(a)+(1-share)*math.log2(b)+shift)
        hz.append(round(min(1200., max(120., mixed)), 3))
    voice = dict(hz=hz, seconds=voice_frames/ac.RATE, envelope='008',
                 attack=voice_parameters(osc)['attack_fraction'], brightness=state['brightness'])
    return voice, [(family, slot, share), (second_family, second_slot, 1-share)]


def waveform(voice, peak):
    if not 1 <= peak <= MAX_PEAK:
        raise ValueError('008: недопустимый уровень выхода')
    if voice['envelope'] == '007':
        return synth(voice['hz'], peak)
    n = round(voice['seconds']*ac.RATE)
    bright, attack = voice['brightness'], voice['attack']
    phase = 0.
    samples = []
    for i in range(n):
        pos = i/(n-1)
        j = min(4, int(pos*5))
        a,b = voice['hz'][j:j+2]
        hz = a+(b-a)*(pos*5-j)
        phase = (phase+math.tau*hz/ac.RATE) % math.tau
        tone = ((1-.45*bright)*math.sin(phase) + .30*bright*math.sin(2*phase)
                + .15*bright*math.sin(3*phase))
        env = math.sin(math.pi/2 * min(pos/attack, (1-pos)/(1-attack)))**2
        samples.append(round(peak*env*tone))
    return samples


def output_plan(state, peak):
    voice, parents = select_voice(state)
    weights = [sum(w for family, _, w in parents if family == form) for form in FORMS]
    plan = dict(voice=voice, parents=parents, weights=weights, hz=voice['hz'],
                seconds=voice['seconds'], brightness=voice['brightness'],
                interval=state['interval'], peak=peak)
    return plan


def render(state, peak):
    plan = output_plan(state, peak)
    return waveform(plan['voice'], peak), plan


def output_peak(state, cap, previous):
    """Ramp from the last confirmed output toward the oscillators' level."""
    amplitude = voice_parameters(state['oscillators'])['amplitude']
    fraction = max(0., min(1., (amplitude - .005) / .015))
    target = max(1, round(cap * fraction))
    return max(1, min(cap, max(round(previous*.8), min(target, round(previous*1.25)))))


def terminal_feature(mic, end):
    """Describe the physical ending around the matched tone, including a brief transient."""
    def differences(start, stop):
        return [abs(mic[i]-mic[i-1]) for i in range(max(1,start),min(len(mic),stop))]
    baseline = differences(end-ac.RATE//20, end-ac.RATE//50)
    edge = differences(end-ac.RATE//50, end+ac.RATE//15)
    if not baseline or not edge:
        return None
    strength = max(edge)
    return dict(peak_difference=strength, offset_ms=round(
        1000*(edge.index(strength)-ac.RATE//50)/ac.RATE, 2),
        transient=strength > max(30, 4*max(baseline)))


def retain_output(state,plan,result):
    """Keep a played voice accessible even when the following observation was inconclusive."""
    family=max(plan['parents'], key=lambda parent: parent[2])[0]
    slot=remember(state['repertoire'],family,plan['voice'])
    result.setdefault('repertoire',{})['played']=[family,slot]


def measure(ref, path, mic, monitor):
    """Match the actual emitted PCM, including its duration, envelope and harmonics."""
    with stage('direct'):
        digital, onset = ac.match(ref, monitor, 0, ac.RATE//2) if monitor is not None else (None, 0)
        heard, arrival = ac.match(ref, mic, onset, onset+ac.RATE//2)
        late, _ = ac.match(ref, mic, len(mic)-len(ref)-ac.RATE//5, len(mic)-len(ref))
    tonal = min(ref) < 0 < max(ref)
    direct = heard >= .68 and heard >= 1.7*late
    band = None
    octave = False
    if tonal and not direct:
        with stage('band'):
            band = quiet_return(ref, mic, path, onset, max_delay_s=.5)
        if band is None:
            with stage('harmonic'):
                doubled = [2*f for f in path]
                band = quiet_return(second_harmonic(ref, path), mic, doubled, onset, harmonic=True, max_delay_s=.5)
                octave = band is not None
        if band:
            arrival = round(band.delay_s*ac.RATE)
    contour = None
    if tonal and not direct and band is None and late < .68:
        with stage('contour'):
            contour = contour_008.match(ref, path, mic, onset)
        if contour:
            arrival = contour['start']
    # A timing slip can move the end of playback relative to the first half.
    end = len(ref) + (contour['end_lag'] if contour else arrival)
    # The route can click immediately before or after the reference ends. A
    # single terminal spike does not invalidate the well-matched tonal body.
    ending = terminal_feature(mic, end)
    guard = min(len(ref)//2, ac.RATE//50) if ending and ending['transient'] else 0
    clean = max(map(abs, mic[arrival:end-guard]), default=0)<ac.CLIP
    own = tonal and clean and (band is not None or direct or contour is not None)
    check = dict(digital=None if digital is None else round(digital,4), ending=ending if own else None,
                 tonal=tonal, heard=own, match=round(heard,4), onset=onset, arrival=arrival,
                 late=round(late,4), harmonic_match=band.correlation if octave and own else None)
    if contour and own:
        check['contour_match'] = contour
    return check


def calibration_result(ref, path, mic, monitor, interrupted):
    check = measure(ref, path, mic, monitor)
    reason = interrupted
    if not reason:
        if not any(mic):
            reason = 'Нет входа'
        elif max(map(abs, mic)) >= ac.CLIP:
            reason = 'Перегрузка входа'
        elif monitor is not None and check['digital'] < .75:
            reason = 'Выход не подтверждён'
        elif monitor is not None and any(ac.bursts(monitor[check['onset']+len(ref)+ac.RATE//10:],8)):
            reason = 'Сторонний выход'
        elif not check['heard']:
            reason = 'Повтор собственного сигнала на входе' if check['late'] >= .68 else MISSED_RETURN
    return dict(check=check,reason=reason)


def next_calibration_peak(peak, cap):
    return min(cap, max(peak+1, round(peak*1.25)))


def eligible_events(events, window, frames, check):
    lag = check.get('contour_match', {}).get('end_lag', check.get('arrival', 0))
    return [e for e in events if window[0] <= e['delay_s'] <= window[1]
                and e['duration_s'] >= .1 and e['pitch_hz'] and e['correlation'] < .32
                and e['kind'] not in ('own_sound','possible_echo','input_peak')
                and (not frames or e['delay_s'] >= (lag+frames)/ac.RATE+.08)]


def assess(state, ref, plan, mic, monitor, noise, interrupted=None):
    observation = analyze(state['history'], ref, plan, mic, monitor, noise, interrupted)
    return learn(state, ref, plan, mic, observation)


def analyze(history, ref, plan, mic, monitor, noise, interrupted=None):
    """Read-only acoustic pass. The worker never sees the live clock or database."""
    seconds = len(ref)/ac.RATE
    window = (seconds+.35, seconds+5.) if ref else (plan['seconds']+.35,plan['seconds']+5.)
    check = measure(ref, plan['hz'], mic, monitor) if ref else {}
    onset = check.get('onset',0)
    tail = onset+len(ref)+ac.BLOCK*5 if ref else 0
    competing = monitor is not None and (any(ac.bursts(monitor[tail:],8)) or (bool(ref) and any(ac.bursts(monitor[:onset],8))))
    reason = interrupted or ('Нет входа' if not any(mic) else 'Сторонний выход' if competing else None)
    if ref and not reason:
        if check['digital'] is not None and check['digital'] < .75:
            reason = 'Выход не подтверждён'

    with stage('events'):
        harmonic_ref = second_harmonic(ref, plan['hz']) if check.get('harmonic_match') else None
        events = [e.record() for e in ac.observe(ref if check.get('tonal') else [],mic,noise,history,
                  playback_confirmed=check.get('heard',False),response_window=window, max_response_seconds=None, alternate_reference=harmonic_ref)]
    eligible = eligible_events(events, window, len(ref), check)
    end_lag = check.get('contour_match', {}).get('end_lag', check.get('arrival', 0))
    if ref and any(e['kind'] == 'possible_echo' and e['correlation'] >= .68
            and e['delay_s'] > (end_lag+len(ref))/ac.RATE+.28 for e in events):
        reason = reason or 'Повтор собственного сигнала на входе'
    if not eligible and any(e['kind']=='input_peak' and e['delay_s'] <= window[1]
                            and e['delay_s']+e['duration_s'] >= window[0] for e in events):
        reason = reason or 'Пик в окне ответа'
    if ref and not reason and not check['heard']:
        reason = 'Перегрузка входа' if max(map(abs,mic),default=0) >= ac.CLIP else MISSED_RETURN
    if reason is None:
        with stage('overlap'):
            start = check.get('arrival', 0)
            early = simultaneous_events(mic, plan['hz'] if ref else [], start,
                                        len(ref)+end_lag-start if ref else round(plan['seconds']*ac.RATE), noise, history)
        if ref:
            # A continuous tone can outlast playback and also be found by the later detector.
            # Prefer its separated contour and keep a single observation for learning.
            for tone in early:
                duplicates = [e for e in eligible if
                    tone['delay_s'] <= e['delay_s'] < tone['delay_s'] + tone['duration_s']
                    and abs(e['pitch_hz']-tone['pitch_hz']) <= .12*tone['pitch_hz']]
                for event in duplicates:
                    eligible.remove(event)
                    events.remove(event)
            eligible.extend(early)
        events.extend(early)
    if ref and reason is None:
        # Keep the diagnostic out of the rolling history used by the detector.
        eligible = [dict(e, comparison=relation_008.compare(ref, plan['hz'], mic, e))
                    if e['kind']=='candidate_response' else e for e in eligible]
    return check, reason, events, eligible


def learn(state, ref, plan, mic, observation):
    check, reason, events, eligible = observation
    result_slots = dict(replies=[])
    if reason is None:
        state['history'] = (state['history']+[dict(sent=bool(ref),events=events,overlap_checked=True)])[-20:]
        weights = zip(FORMS,plan['weights']) if ref else [('silence',1.)]
        candidates = [e for e in eligible if e['kind']=='candidate_response']
        replies = []
        for e in candidates:
            start = round(e['delay_s']*ac.RATE)
            pitches = e.get('pitch_contour') or contour(mic[start:start+round(e['duration_s']*ac.RATE)])
            if len(pitches)>=2:
                replies.append(pitches)
        for form, weight in weights:
            counts = state['counts'][form]
            counts[0] += weight
            counts[1] += weight*bool(eligible)
        if ref:
            family = max(plan['parents'], key=lambda parent: parent[2])[0]
            voice = plan['voice']
            result_slots['played'] = [family, remember(state['repertoire'], family, voice)]
            for pitches in replies:
                # Retain each tonal reply as its own continuation of the actual sound.
                child = dict(voice, hz=continuation(voice['hz'], pitches))
                slot = remember(state['repertoire'], family, child)
                if [family, slot] not in result_slots['replies']:
                    result_slots['replies'].append([family, slot])
        if candidates:
            pitch = statistics.median(e['pitch_hz'] for e in candidates)
            state['drive'] = min(1.,state['drive']+.27)
            state['color'] = max(-1.,min(1.,state['color']+.35*math.tanh(math.log2(pitch/300))))
    return dict(check=check,reason=reason,events=events,eligible=len(eligible), repertoire=result_slots,
                comparisons=[e['comparison'] for e in eligible if e.get('comparison')] if not reason and ref else [],
                candidate_response=reason is None and any(e['kind']=='candidate_response' for e in eligible))
