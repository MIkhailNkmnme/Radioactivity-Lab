"""Shared 007 learning, acoustic evaluation and memory format."""
from collections import deque
from math import exp, log
import json
import sqlite3

import contact_acoustics as ac
from experience_007_acoustic import continuation, contour, synth
from experience_007_hearing import CAPTURE_FRAMES, RESPONSE_END, RESPONSE_START, foreground_contrast, quiet_return, second_harmonic
from experience_007_model import Contingency

INITIAL = {'form_a': [320, 340, 360, 380, 400, 420],
           'form_b': [620, 590, 560, 530, 500, 470],
           'form_c': [400, 450, 500, 500, 450, 400]}
LABEL = {'silence': 'Тишина', 'form_a': 'Форма A', 'form_b': 'Форма B', 'form_c': 'Форма C'}
PAUSE = 15  # At most four half-second sounds per minute, also after a restart.

def candidate_time(started, result):
    if not result.get('valid') or not result.get('sent'):
        return None
    return max((started + event['delay_s'] for event in result['events']
                if event['kind'] == 'candidate_response'), default=None)


def exclusion_label(plan, result):
    reasons = {
        'overload': 'Перегрузка',
        'signal_peak': 'Пик при подаче сигнала',
        'response_peak': 'Пик в окне ответа',
        'output_stopped': 'Подача прервана',
        'no_acoustic_return': 'Сигнал не распознан',
        'phone_unconfirmed': 'Нет подтверждения звука',
        'disconnected': 'Запись прервана',
        'phone_interrupted': 'Динамик выключен',
        'center_muted': 'Центр выключен',
        'no_input': 'Нет звука на входе',
    }
    if result.get('overload') is not None:
        return reasons['overload']
    reason = result.get('reason')
    if reason in reasons:
        return reasons[reason]
    if result.get('other_output'):
        return 'Другой звук на выходе'
    if result.get('sent'):
        if plan.get('source') == 'Android' and result.get('phone_played') is False:
            return reasons['phone_unconfirmed']
        match = result.get('output_match')
        if match is not None and match < .75:
            return 'Выход не подтверждён'
    return 'Причина не записана'


def compact_trial(started, plan, result):
    action = plan.get('action')
    sounding = action in INITIAL
    valid = result.get('valid') is True
    checked = valid or result.get('reason') in ('no_acoustic_return', 'signal_peak', 'response_peak')
    heard = result.get('mic_heard') if sounding and checked else None
    played = ((plan.get('source') == 'Android' and plan.get('output')) or result.get('phone_played')
              or (result.get('output_match') or 0) >= .75
              or heard is True or (valid and result.get('sent')))
    sound = LABEL.get(action, '—')
    if sounding and not played:
        sound += '?'
    events = result.get('events', [])
    external = None
    if result.get('response_observed') or result.get('external') or any(e['kind'] in ('unrelated_external','candidate_response') for e in events):
        external = True
    elif valid and all(e['kind'] != 'uncertain' for e in events):
        external = False
    row = dict(at=round(started * 1000), sound=sound, heard=heard, external=external,
               accepted=candidate_time(started,result) is not None if sounding and valid else None)
    if action == 'silence':
        row['output_peak'] = 0
    elif sounding and played and isinstance(plan.get('amplitude'), int) and 0 <= plan['amplitude'] <= 32767:
        row['output_peak'] = plan['amplitude']
    if result.get('foreground') is not None:
        row['foreground'] = result['foreground']
    if 'captured_frames' in result:
        row['recorded_ms'] = round(result['captured_frames'] * 1000 / ac.RATE)
        row['window_ms'] = round(plan.get('window_frames', ac.WINDOW) * 1000 / ac.RATE)
    if result.get('valid') is False:
        row['excluded'] = exclusion_label(plan, result)
    return row


def latest_candidate(db):
    rows = db.execute("""SELECT started,result FROM trials
                         WHERE started>0 AND instr(result,'candidate_response')>0 ORDER BY started DESC""")
    latest = None
    for started, body in rows:
        if latest is not None and started + CAPTURE_FRAMES / ac.RATE < latest:
            break
        at = candidate_time(started, json.loads(body))
        if at is not None:
            latest = max(latest or 0, at)
    return latest


def open_history(directory):
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(directory / 'history.sqlite3')
    db.execute('CREATE TABLE IF NOT EXISTS trials (id INTEGER PRIMARY KEY, started REAL, plan TEXT, result TEXT)')
    db.execute("""CREATE INDEX IF NOT EXISTS candidate_trials ON trials(started)
                  WHERE started>0 AND instr(result,'candidate_response')>0""")
    db.execute('CREATE TABLE IF NOT EXISTS input_alerts (started REAL, peak INTEGER, rms REAL)')
    columns = {row[1] for row in db.execute('PRAGMA table_info(input_alerts)')}
    with db:
        for column in ('mic', 'output'):
            if column not in columns:
                db.execute(f'ALTER TABLE input_alerts ADD COLUMN {column} TEXT')
    return db



def restore(db, source=None):
    model = Contingency()
    shapes = {name: list(shape) for name, shape in INITIAL.items()}
    history = deque(maxlen=20)
    latest = db.execute('SELECT result FROM trials WHERE result IS NOT NULL ORDER BY id DESC LIMIT 1').fetchone()
    if latest:
        saved = json.loads(latest[0])
        model.counts = saved['counts']
        shapes = saved['shapes']
    rows = db.execute("""SELECT result FROM trials WHERE json_extract(result,'$.valid')=1
                         AND (CASE WHEN ?='Android' THEN json_extract(plan,'$.source')='Android'
                              ELSE COALESCE(json_extract(plan,'$.source'),'')!='Android' END)
                         ORDER BY id DESC LIMIT 20""", (source,)).fetchall()
    for (body,) in reversed(rows):
        saved = json.loads(body)
        history.append({'sent': saved['sent'], 'events': saved['events']})
    return model, shapes, history


def phone_peak(db):
    row = db.execute("""SELECT json_extract(result, '$.next_peak') FROM trials
                        WHERE json_extract(plan, '$.source') = 'Android'
                        AND json_extract(result, '$.next_peak') IS NOT NULL
                        ORDER BY id DESC LIMIT 1""").fetchone()
    return min(32767, max(1, int(row[0]))) if row else ac.AMPLITUDE


def evaluate(model, shapes, action, ref, mic, monitor, noise, history, *, phone_played=False, phone_other_audio=False,
             interrupted_reason=None):
    sent = bool(ref)
    onset = 0
    # The monitor must contain the expected output and be quiet in the response window.
    if monitor is None:
        # Android reports rendered frames and competing media, not a system output monitor.
        similarity = None
        other_output = phone_other_audio
        valid = (not sent or phone_played) and not other_output and any(mic)
    else:
        similarity, onset = ac.match(ref, monitor, 0, ac.RATE//2) if sent else (0., 0)
        tail = onset + len(ref) + ac.RATE//10 if sent else 0
        other_output = any(ac.bursts(monitor[tail:], 8)) or (sent and any(ac.bursts(monitor[:onset], 8)))
        valid = (not sent or similarity >= .75) and not other_output and any(mic)
    detected = None
    observed_ref = ref
    valid = valid and not interrupted_reason
    if sent and valid:
        shape = shapes[action]
        detected = quiet_return(ref, mic, shape, onset)
        if not detected and monitor is None and max(shape) - min(shape) >= 40:
            harmonic_ref = second_harmonic(ref, shape)
            detected = quiet_return(harmonic_ref, mic, [2*f for f in shape], onset, harmonic=True)
            if detected:
                observed_ref = harmonic_ref
        if detected:
            first = round(detected.delay_s * ac.RATE)
            if max(map(abs, mic[first:first+len(ref)]), default=0) >= ac.CLIP:
                detected, observed_ref = None, ref
    events = [e.record() for e in ac.observe(observed_ref, mic, noise, list(history),
                                             playback_confirmed=detected is not None,
                                             response_window=(RESPONSE_START, RESPONSE_END))]
    heard = any(e['kind'] == 'own_sound' for e in events) if sent else None
    if detected and not heard:
        events = [e for e in events if not (e['kind'] in ('uncertain', 'possible_echo')
                  and abs(e['delay_s'] - detected.delay_s) <= ac.BLOCK/ac.RATE)]
        events.append(detected.record())
        events.sort(key=lambda event: event['delay_s'])
        heard = True
    missing_return = sent and valid and not heard
    valid = valid and not missing_return
    peaks = [e for e in events if e['kind'] == 'input_peak']
    # Compare the same delayed tonal window in a sounding trial and a silent control.
    eligible = [e for e in events if e['kind'] not in ('own_sound', 'possible_echo')
                and e['correlation'] < .32
                and RESPONSE_START <= e['delay_s'] <= RESPONSE_END and .1 <= e['duration_s'] <= 1.2 and e['pitch_hz']]
    masked_answer = not eligible and any(e['delay_s'] <= RESPONSE_END and
        e['delay_s'] + e['duration_s'] >= RESPONSE_START and e['duration_s'] >= .1 for e in peaks)
    valid = valid and not masked_answer
    if valid:
        model.observe(action, bool(eligible))
        history.append({'sent': sent, 'events': events})
        continuations = []
        for event in eligible:
            if event['kind'] == 'candidate_response':
                start = round(event['delay_s'] * ac.RATE)
                reply = contour(mic[start:start+round(event['duration_s']*ac.RATE)])
                if len(reply) >= 2:
                    continuations.append(continuation(shapes[action], reply))
        if continuations:
            shapes[action] = [round(exp(sum(map(log, values))/len(values)), 2) for values in zip(*continuations)]
    reason = 'no_acoustic_return' if missing_return else None
    if not valid and not any(mic):
        reason = 'no_input'
    elif sent and not heard and any(e['delay_s'] < (onset+len(ref))/ac.RATE+.22 for e in peaks):
        reason = 'signal_peak'
    elif masked_answer and (not sent or heard) and not other_output:
        reason = 'response_peak'
    reason = interrupted_reason or reason
    return dict(valid=valid, sent=sent, events=events, mic_heard=heard, foreground=foreground_contrast(mic, events),
                reason=reason, external=bool(eligible) if valid else None, response_observed=bool(eligible),
                output_match=round(similarity, 3) if similarity is not None else None, phone_played=phone_played, other_output=other_output,
                counts=model.counts, shapes=shapes, score=round(model.score(action), 4))
