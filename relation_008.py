"""Descriptive comparison of a detected response and the actual 008 output.

No thresholds here participate in detection, learning or the choice of a voice.
"""
import math
from operator import mul
from statistics import median

from contact_acoustics import RATE


def _hz(path, pos):
    x = pos * (len(path)-1)
    j = min(int(x), len(path)-2)
    return path[j] + (path[j+1]-path[j])*(x-j)


def _semitones(hz, base):
    return 12*math.log2(hz/base)


def _pitch(frame):
    # Normalized autocorrelation, as in periodic_pitch, but retain 8 kHz here.
    # An integer lag can fit the second or third period better than the first.
    # Prefer the first comparable local peak and refine its fractional lag.
    mean = sum(frame)/len(frame)
    x = [v-mean for v in frame]
    energy = [0.]
    for v in x:
        energy.append(energy[-1]+v*v)
    if not energy[-1]:
        return None
    scores = {}
    for lag in range(5,102):
        power = (energy[-1]-energy[lag])*energy[-1-lag]
        scores[lag] = sum(map(mul,x,x[lag:]))/math.sqrt(power) if power>0 else 0.
    threshold = max(.80, max(scores.values())-.06)
    for lag in range(6,101):
        left,mid,right = scores[lag-1],scores[lag],scores[lag+1]
        if mid >= threshold and left < mid >= right:
            return RATE/(lag+.5*(left-right)/(left-2*mid+right))
    return None


def _track(segment, separate):
    # Nine evenly spaced instants on the reply's own time scale. During overlap
    # use only the separated track, never the loudspeaker in the raw mix.
    if separate:
        if len(separate) < 5:
            return []
        return [(i/8, _hz(separate, i/8)) for i in range(9)]
    width = RATE*80//1000
    if len(segment) < 3*width:
        return []
    track = []
    for i in range(9):
        start = round((len(segment)-width)*i/8)
        hz = _pitch(segment[start:start+width])
        if hz:
            track.append(((start+width/2)/len(segment), hz))
    return track


def _contour(path, track):
    if len(track) < 6 or track[0][0] > .25 or track[-1][0] < .75:
        return 'unknown', None
    a = [_semitones(_hz(path, t), 440) for t,_ in track]
    b = [_semitones(hz, 440) for _,hz in track]
    # Reject octave flips and isolated outliers rather than labelling a jump
    # a reproduction of the contour.
    if any(abs(x-y)>10 for x,y in zip(b,b[1:])):
        return 'unknown', None
    if max(b)-min(b) < 1.0:
        return 'flat', None
    if max(a)-min(a) < 1.0:
        return 'different', None
    offsets = [y-x for x,y in zip(a,b)]
    shift = median(offsets)
    error = math.sqrt(sum((v-shift)**2 for v in offsets)/len(offsets))
    # Agreement after transposition alone is insufficient for shallow curves.
    x = [v-sum(a)/len(a) for v in a]
    y = [v-sum(b)/len(b) for v in b]
    corr = sum(i*j for i,j in zip(x,y))/math.sqrt(sum(i*i for i in x)*sum(j*j for j in y))
    if corr >= .8 and error <= 1.5:
        return 'similar', round(corr, 3)
    return ('opposite' if corr <= -.8 else 'different'), round(corr, 3)


def _accents(wave):
    # Require a 6 dB valley between peaks, not just two adjacent high frames.
    hop = RATE//50
    levels = [sum(abs(x) for x in wave[i:i+hop]) for i in range(0,len(wave)-hop+1,hop)]
    floor = max(levels,default=0)*.25
    peaks = []
    for i,v in enumerate(levels):
        if v <= floor or v != max(levels[max(0,i-2):i+3]):
            continue
        if peaks:
            prev = peaks[-1]
            if i-prev < 5 or min(levels[prev:i+1]) > min(levels[prev],v)*.5:
                if v > levels[prev]:
                    peaks[-1] = i
                continue
        peaks.append(i)
    return [b-a for a,b in zip(peaks,peaks[1:])]


def _rhythm(ref, segment):
    a = _accents(ref)
    if len(a) < 2:
        return 'unknown'
    b = _accents(segment)
    if len(b) < 2:
        return 'unknown'
    if len(a) != len(b):
        return 'different'
    ratio = sum(b)/sum(a)
    return 'similar' if all(abs(y-x*ratio) <= .15*x*ratio for x,y in zip(a,b)) else 'different'


def compare(ref, path, mic, event):
    start = round(event['delay_s']*RATE)
    length = round(event['duration_s']*RATE)
    if not ref or not path or len(path)!=6 or not event.get('pitch_hz') or start<0 or length<=0:
        return None
    segment = mic[start:start+length]
    overlap = event.get('overlap', False)
    track = _track(segment, event.get('pitch_contour')) if not overlap or event.get('pitch_contour') else []
    label, corr = _contour(path,track) if len(ref) >= RATE*.1 else ('unknown',None)
    # A continuation is a local join. It may also have a similar overall contour.
    join = None
    if not overlap and label not in ('unknown','flat') and track[0][0] <= .17:
        tail = _semitones(path[-1],path[-2])
        head = _semitones(track[2][1],track[0][1])
        if abs(_semitones(track[0][1],path[-1])) <= 2 and min(abs(tail),abs(head)) >= 1 and tail*head>0:
            join = 'up' if tail>0 else 'down'
    # Use the same representative pitch as the response detector.
    base = median([_hz(path,i/8) for i in range(9)]) if overlap else _hz(path,.5)
    return dict(delay_s=event['delay_s'], hz=event['pitch_hz'], own_hz=round(base,1),
                shift=round(_semitones(event['pitch_hz'],base),1), contour=label,
                correlation=corr, continuation=join, overlap=overlap,
                rhythm='unknown' if overlap else _rhythm(ref,segment))


def describe(item):
    contour = {'similar':'похожий контур','different':'иной контур','flat':'ровный тон',
               'opposite':'обратный контур','unknown':'контур неясен'}[item['contour']]
    join = {'up':'возможное продолжение подъёма','down':'возможное продолжение спада'}
    rhythm = {'similar':'похожий ритм','different':'иной ритм','unknown':'ритм не оценён'}[item['rhythm']]
    shift = item['shift']
    height = 'на той же высоте' if abs(shift)<.5 else ('выше' if shift>0 else 'ниже')
    brief = ' · '.join(filter(None,[height,contour,join.get(item['continuation']),
                                    rhythm if item['rhythm']!='unknown' else None]))
    when = f"+{item['delay_s']:g} с"
    pitch = f"Лаба {item['own_hz']:g} Гц · отклик {item['hz']} Гц"
    details = f"{when} · {pitch} · сдвиг в полутонах {shift:+g} · {brief}"
    if item['rhythm']=='unknown':
        details += ' · '+rhythm
    return dict(brief=brief.replace('.',','),
                details=details.replace('.',','))
