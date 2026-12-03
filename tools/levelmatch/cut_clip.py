"""Cut a stretch out of a DI take, and optionally report the hum in a quiet stretch.

    cut_clip.py <take.wav> <start s> <end s> <name> [<quiet start s> <quiet end s>]

Saves ~/.g3xn/levelmatch/di/<name>.wav with 20 ms fades.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio_io import HOME, RATE, db, load24, rms_db, save24  # noqa: E402

take, a, b, name = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
x = load24(take)
clip = x[int(a * RATE):int(b * RATE)]
fade = int(0.02 * RATE)
clip[:fade] *= np.linspace(0, 1, fade)
clip[-fade:] *= np.linspace(1, 0, fade)
path = os.path.join(HOME, "di", name + ".wav")
save24(path, clip)
print("saved %s: %.1f s, peak %.1f dBFS, rms %.1f dBFS" % (path, len(clip) / RATE, db(np.max(np.abs(clip))), rms_db(clip)))
if len(sys.argv) > 6:
    q0, q1 = float(sys.argv[5]), float(sys.argv[6])
    quiet = x[int(q0 * RATE):int(q1 * RATE)]
    spec = np.abs(np.fft.rfft(quiet * np.hanning(len(quiet)))) / len(quiet) * 2
    f = np.fft.rfftfreq(len(quiet), 1 / RATE)
    top = sorted(((spec[i], f[i]) for i in range(1, len(f)) if f[i] < 1000), reverse=True)[:4]
    print("guitar plugged in, not playing (%.0f-%.0f s): rms %.1f dBFS; loudest: %s" % (
        q0, q1, rms_db(quiet), ", ".join("%.0f Hz %.0f dB" % (fr, db(m)) for m, fr in top)))
