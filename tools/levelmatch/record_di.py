"""Record the dry guitar (guitar -> pedal on an Empty patch -> mixer -> Rocksmith USB).

Waits for sound, keeps 1 s before it, and stops after 10 s of quiet once at least 30 s are in
(or at 4 minutes). Saves ~/.g3xn/levelmatch/di/take-<time>.wav (mono, 48 kHz, 24-bit) and prints
the playing stretches it finds (split at 1.5 s of quiet).

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import os
import queue
import struct
import time
import wave

import numpy as np
import sounddevice as sd

RATE = 48000
BLOCK = 2400                    # 50 ms
GATE = -60.0                    # dBFS: louder than this counts as playing (noise floor is -82)
OUT = os.path.expanduser(r"~/.g3xn/levelmatch/di")


def find(name):
    apis = sd.query_hostapis()
    for i, d in enumerate(sd.query_devices()):
        if apis[d["hostapi"]]["name"] == "Windows WASAPI" and name in d["name"] and d["max_input_channels"] > 0:
            return i, d
    raise SystemExit("no input %r" % name)


def db(x):
    return 20 * np.log10(max(float(x), 1e-12))


def save24(path, x):
    pcm = np.clip(np.round(x * 8388607), -8388608, 8388607).astype("<i4")
    raw = b"".join(struct.pack("<i", v)[:3] for v in pcm.tolist())
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(3)
        w.setframerate(RATE)
        w.writeframes(raw)


IN, din = find("Rocksmith")
q = queue.Queue()
blocks, pre, started, quiet = [], [], None, 0
t0 = time.time()
with sd.InputStream(device=IN, samplerate=RATE, channels=din["max_input_channels"], dtype="float32",
                    blocksize=BLOCK, callback=lambda d, *_: q.put(d[:, 0].copy())):
    print("waiting for sound...", flush=True)
    while True:
        b = q.get()
        loud = db(np.sqrt(np.mean(b * b))) > GATE
        if started is None:
            pre = (pre + [b])[-20:]
            if loud:
                started = time.time()
                blocks = list(pre)
                print("recording (started %.0f s after launch)" % (started - t0), flush=True)
            elif time.time() - t0 > 900:
                raise SystemExit("no sound for 15 minutes")
            continue
        blocks.append(b)
        quiet = 0 if loud else quiet + 1
        took = len(blocks) * BLOCK / RATE
        if (took >= 30 and quiet * BLOCK / RATE >= 10) or took >= 240:
            break

x = np.concatenate(blocks)
os.makedirs(OUT, exist_ok=True)
path = os.path.join(OUT, "take-%s.wav" % time.strftime("%Y%m%d-%H%M%S"))
save24(path, x)
print("saved", path, "%.1f s, peak %.1f dBFS, clipped %d" % (len(x) / RATE, db(np.max(np.abs(x))), int(np.sum(np.abs(x) > 0.999))))

# playing stretches
env = np.array([db(np.sqrt(np.mean(x[i:i + BLOCK] ** 2))) for i in range(0, len(x) - BLOCK, BLOCK)])
on = env > GATE
segs, start, gap = [], None, 0
for i, v in enumerate(on):
    if v:
        if start is None:
            start = i
        gap = 0
    elif start is not None:
        gap += 1
        if gap * BLOCK / RATE >= 1.5:
            segs.append((start, i - gap + 1))
            start, gap = None, 0
if start is not None:
    segs.append((start, len(on)))
for n, (a, b) in enumerate(segs, 1):
    s = x[a * BLOCK:b * BLOCK]
    print("stretch %d: %.1f-%.1f s (%.1f s), peak %.1f dBFS, rms %.1f dBFS" % (
        n, a * BLOCK / RATE, b * BLOCK / RATE, (b - a) * BLOCK / RATE, db(np.max(np.abs(s))), db(np.sqrt(np.mean(s * s)))))
