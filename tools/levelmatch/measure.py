"""Play a DI clip through a pedal slot and measure what comes back.

    measure.py <clip name> <slot> [gain dB] [seconds from start] [seconds long] [stomps]

Selects the slot (no edits), plays the clip out the BenQ (left only) into the pedal, records the
Rocksmith, lines the recording up with the clip, and prints: delay, clock drift, loudness (BS.1770
K-weighted, gated), VU-style level (300 ms RMS), peak, crest, clipping, level vs the DI, how well
it nulls against the DI (only meaningful on an Empty patch), and the squash (output level against
input level). Saves the lined-up take under ~/.g3xn/levelmatch/takes/<slot>/<clip>.wav and the
numbers in ~/.g3xn/levelmatch/takes/<slot>/<clip>.json.

stomps: "61.7=AnalogCho:on,70=Room:off" flips effects live at those seconds into the clip, the way
the player stomps them (the pedal must be on the scratch slot). Pass 0 0 for start and length to
play the whole clip.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import json
import os
import sys
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))          # the repo root, for g3xn
from audio_io import HOME, RATE, align, db, load24, reamp, rms_db, save24  # noqa: E402

# BS.1770 K-weighting at 48 kHz: high shelf then high-pass
K = [([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585]),
     ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])]


def k_weight(x):
    n = 1 << int(np.ceil(np.log2(len(x) + RATE)))
    X = np.fft.rfft(x, n)
    z = np.exp(-1j * np.pi * np.arange(len(X)) / (len(X) - 1))      # e^-jw over 0..pi
    for b, a in K:
        X *= np.polyval(b[::-1], z) / np.polyval(a[::-1], z)
    return np.fft.irfft(X, n)[:len(x)]


def loudness(x):
    """Integrated loudness (LUFS-style, mono): 400 ms blocks, 75 % overlap, -70 absolute and -10 relative gates."""
    y = k_weight(np.asarray(x, "float64"))
    blk, hop = int(0.4 * RATE), int(0.1 * RATE)
    ms = np.array([np.mean(y[i:i + blk] ** 2) for i in range(0, len(y) - blk, hop)])
    lk = -0.691 + 10 * np.log10(ms + 1e-20)
    keep = ms[lk > -70]
    if not len(keep):
        return -99.0
    rel = -0.691 + 10 * np.log10(np.mean(keep)) - 10
    keep = ms[lk > max(-70, rel)]
    return float(-0.691 + 10 * np.log10(np.mean(keep)))


def vu(x):
    """300 ms RMS while playing: (median, 95th percentile) in dBFS."""
    w = int(0.3 * RATE)
    levels = np.array([rms_db(x[i:i + w]) for i in range(0, len(x) - w, w // 3)])
    playing = levels[levels > -60]
    if not len(playing):
        return -99.0, -99.0
    return float(np.median(playing)), float(np.percentile(playing, 95))


def squash(di, take):
    """How the patch answers loud vs soft playing: 100 ms levels of the take against the DI's, where the
    DI is playing. slope 1.0 = no compression; 0.5 = output moves half as much as input (2:1 overall)."""
    w = int(0.1 * RATE)
    a = np.array([rms_db(di[i:i + w]) for i in range(0, len(di) - w, w)])
    b = np.array([rms_db(take[i:i + w]) for i in range(0, len(di) - w, w)])
    m = a > max(-50.0, np.percentile(a, 95) - 30)
    if m.sum() < 20:
        return {}
    s, c = np.polyfit(a[m], b[m], 1)
    lo, hi = np.percentile(a[m], 20), np.percentile(a[m], 90)
    return {"slope": round(float(s), 3), "ratio": round(1 / max(float(s), 1e-3), 2),
            "in_spread_db": round(float(hi - lo), 2), "out_spread_db": round(float(s * (hi - lo)), 2),
            "gain_soft_db": round(float(c + (s - 1) * lo), 2), "gain_loud_db": round(float(c + (s - 1) * hi), 2)}


def numbers(x):
    med, top = vu(x)
    peak = float(np.max(np.abs(x)))
    return {"loudness": round(loudness(x), 2), "vu_median": round(med, 2), "vu_top": round(top, 2),
            "peak": round(db(peak), 2), "crest": round(db(peak) - rms_db(x), 2),
            "clipped": int(np.sum(np.abs(x) > 0.999))}


def main():
    name, slot = sys.argv[1], int(sys.argv[2])
    gain = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    start = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
    length = float(sys.argv[5]) if len(sys.argv) > 5 else None
    di = load24(os.path.join(HOME, "di", name + ".wav"))
    di = di[int(start * RATE):int((start + length) * RATE) if length else None]

    from g3xn.pedal import Pedal
    with Pedal(model="g3xn") as p:
        if p.current() != slot:
            p.select(slot)
        patch = p.read(slot)
    time.sleep(0.5)                                  # let the patch settle

    lead = 0.3
    # stomps: "61.7=AnalogCho:on,70=Room:off" (seconds into the clip): flipped live on the pedal
    # while the clip plays, the way the player would stomp them
    stomps = []
    if len(sys.argv) > 6 and sys.argv[6]:
        for item in sys.argv[6].split(","):
            when, what = item.split("=")
            effect, state = what.split(":")
            pos = next(c.position for c in patch.chain if c.name.lower() == effect.lower())
            stomps.append((float(when), effect, pos, state.lower() == "on"))
    go = threading.Event()

    def stomper():
        with Pedal(model="g3xn") as sp:
            go.wait()
            began = time.perf_counter()
            for when, effect, pos, on in sorted(stomps):
                time.sleep(max(0.0, lead + when - (time.perf_counter() - began)))
                sp.set_enabled(pos, on)
                print("stomp %s %s at %.2f s" % (effect, "on" if on else "off", time.perf_counter() - began - lead),
                      file=sys.stderr, flush=True)

    worker = threading.Thread(target=stomper, daemon=True) if stomps else None
    if worker:
        worker.start()
        time.sleep(1.0)                              # let it open the MIDI port first
    go.set()
    played, rec = reamp(di, gain, lead=lead)
    if worker:
        worker.join(timeout=5)
    d = align(played, rec)
    take = rec[d + int(lead * RATE): d + int(lead * RATE) + len(di)]
    take = np.pad(take, (0, len(di) - len(take)))
    # clock drift: line up the first and last 3 s separately
    w = 3 * RATE
    drift_ms = None
    if len(di) > 4 * w:
        d0 = align(di[:w], take[:w + RATE // 10], 100)
        d1 = align(di[-w:], np.concatenate([take[-w:], np.zeros(RATE // 10)]), 100)
        drift_ms = round((d1 - d0) / RATE * 1000, 2)
    ref = di * 10 ** (gain / 20)
    scale = float(np.dot(take, di) / max(np.dot(di, di), 1e-20))
    resid = take - scale * di
    out = {"clip": name, "slot": slot, "patch": patch.name.strip(), "patch_volume": patch.volume,
           "chain": [c.name for c in patch.chain], "gain_db": gain, "start_s": start, "seconds": round(len(di) / RATE, 2),
           "delay_ms": round((d - 0) / RATE * 1000, 2), "drift_ms": drift_ms,
           "di": numbers(di), "sent": numbers(ref), "back": numbers(take),
           "back_vs_di_db": round(rms_db(take) - rms_db(di), 2),
           "loudness_vs_di": round(loudness(take) - loudness(di), 2),
           "null_db": round(rms_db(resid) - rms_db(take), 2),
           "squash": squash(ref, take),
           "stomps": [{"at_s": w, "effect": e, "on": o} for w, e, _, o in stomps]}
    folder = os.path.join(HOME, "takes", "%03d" % slot)
    save24(os.path.join(folder, name + ".wav"), take)
    with open(os.path.join(folder, name + ".json"), "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
