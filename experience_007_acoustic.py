#!/usr/bin/env python3
"""007: offline acoustic continuation of a recorded 006 observation."""
import argparse
import json
import math
import sqlite3
import statistics
import struct
import wave
from pathlib import Path

RATE = 8000
FRAME = RATE * 80 // 1000
PEAK = 260
ROOT = Path(__file__).resolve().parent


def read_pcm(path):
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise ValueError("Expected mono PCM16, 8000 Hz")
        if w.getnframes() > RATE * 120:
            raise ValueError("Recording exceeds 120 seconds")
        raw = w.readframes(w.getnframes())
    return struct.unpack("<" + "h" * (len(raw) // 2), raw)


def contour(pcm):
    """Conservative zero-crossing estimates, for relatively clean tonal frames."""
    values = []
    for start in range(0, len(pcm) - FRAME + 1, FRAME):
        block = pcm[start:start + FRAME]
        if max(map(abs, block)) < 18:
            continue
        mean = statistics.mean(block)
        crossings = [i for i in range(1, len(block))
                     if block[i-1] <= mean < block[i]]
        periods = [b-a for a, b in zip(crossings, crossings[1:])]
        if len(periods) < 5:
            continue
        period = statistics.median(periods)
        if not 5 <= period <= 80:
            continue
        spread = statistics.median(abs(p-period) for p in periods)
        if spread > 0.16 * period:
            continue
        values.append(RATE / statistics.mean(periods))
    return values


def sample_shape(values, count=6):
    if not values:
        raise ValueError("No usable tonal contour")
    return [values[round(i*(len(values)-1)/(count-1))] for i in range(count)]


def continuation(own, reply):
    a, b = sample_shape(own), sample_shape(reply)
    # Explicit design choice: move halfway in log-frequency space.
    return [round(min(1200, max(120, math.sqrt(x*y))), 2)
            for x, y in zip(a, b)]


def synth(shape, peak=PEAK):
    if len(shape) != 6 or any(not 120 <= hz <= 1200 for hz in shape):
        raise ValueError("Invalid output contour")
    if not 0 <= peak <= 32767:
        raise ValueError("Invalid PCM16 amplitude")
    n = RATE // 2
    phase = 0.0
    result = []
    for i in range(n):
        pos = i * (len(shape)-1) / (n-1)
        j = min(int(pos), len(shape)-2)
        hz = shape[j] + (shape[j+1]-shape[j])*(pos-j)
        phase += math.tau * hz / RATE
        fade = min(1., i / 240, (n-1-i) / 240)
        result.append(round(peak * fade * math.sin(phase)))
    return result


def save_pcm(path, pcm):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        with wave.open(f, "wb") as w:
            w.setparams((1, 2, RATE, 0, "NONE", ""))
            w.writeframes(struct.pack("<" + "h"*len(pcm), *pcm))


def archive_file(directory, name):
    if not isinstance(name, str) or Path(name).name != name:
        raise ValueError("Invalid archive filename")
    path = directory / name
    if not path.resolve().is_relative_to(directory.resolve()):
        raise ValueError("Archive path escapes directory")
    return path


def select_record(directory):
    db = directory / "history.sqlite3"
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        rows = conn.execute("SELECT id, body FROM journal WHERE kind='observation' ORDER BY id DESC")
        for row_id, body in rows:
            row = json.loads(body)
            if not row.get("sent") or not row.get("output") or not row.get("mic"):
                continue
            for event in row.get("events", []):
                if event.get("kind") != "candidate_response":
                    continue
                try:
                    own = contour(read_pcm(archive_file(directory, row["output"])))
                    audio = read_pcm(archive_file(directory, row["mic"]))
                    start = round(float(event["delay_s"]) * RATE)
                    end = start + round(float(event["duration_s"]) * RATE)
                    if not 0 <= start < end <= len(audio):
                        continue
                    reply = contour(audio[start:end])
                    if len(own) >= 2 and len(reply) >= 2:
                        return row_id, own, reply
                except (ValueError, OSError, wave.Error, KeyError, TypeError, OverflowError):
                    continue
    raise ValueError("No usable candidate_response in 006 archive")


def tone(hz):
    return [round(1000*math.sin(math.tau*hz*i/RATE)) for i in range(RATE//2)]


def self_test():
    a, b = contour(tone(400)), contour(tone(625))
    assert abs(statistics.mean(a)-400) < 5
    assert abs(statistics.mean(b)-625) < 5
    shape = continuation(a, b)
    assert all(490 < x < 510 for x in shape)
    audio = synth(shape)
    assert len(audio) == RATE//2 and max(map(abs, audio)) <= PEAK
    assert audio[0] == audio[-1] == 0
    assert not contour([0]*RATE)
    print("007 acoustic self-test OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--self-test", action="store_true")
    modes.add_argument("--demo", action="store_true")
    modes.add_argument("--archive", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if args.demo:
        row_id, own, reply = None, contour(tone(400)), contour(tone(625))
    else:
        row_id, own, reply = select_record(ROOT / "data" / "experiment_006")
    shape = continuation(own, reply)
    print(json.dumps(dict(observation_006=row_id, own_hz=sample_shape(own),
                          reply_hz=sample_shape(reply), proposed_hz=shape,
                          duration_s=.5, peak_pcm=PEAK), indent=2))
    if args.output:
        save_pcm(args.output, synth(shape))
        print("Saved:", args.output)


if __name__ == "__main__":
    main()
