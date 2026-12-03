"""Frequency response of the loop: DI excerpt vs the take that came back through a slot.

    response.py <clip> <slot> <start s> <seconds>

Welch-averaged H = Sxy / Sxx (8192-point frames): level per third-octave band, the delay the phase
implies, coherence, and how deep the take nulls once H is applied (what is left is noise or distortion).
<start s> and <seconds> must be the ones measure.py used for that take.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio_io import HOME, RATE, load24, rms_db  # noqa: E402

name, slot, start, secs = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
di = load24(os.path.join(HOME, "di", name + ".wav"))[int(start * RATE):int((start + secs) * RATE)].astype("float64")
take = load24(os.path.join(HOME, "takes", "%03d" % slot, name + ".wav")).astype("float64")[:len(di)]

N, hop = 8192, 2048
win = np.hanning(N)
Sxx = np.zeros(N // 2 + 1)
Syy = np.zeros(N // 2 + 1)
Sxy = np.zeros(N // 2 + 1, complex)
for i in range(0, len(di) - N, hop):
    X = np.fft.rfft(di[i:i + N] * win)
    Y = np.fft.rfft(take[i:i + N] * win)
    Sxx += np.abs(X) ** 2
    Syy += np.abs(Y) ** 2
    Sxy += Y * np.conj(X)
H = Sxy / np.maximum(Sxx, 1e-30)
coh = np.abs(Sxy) ** 2 / np.maximum(Sxx * Syy, 1e-30)
f = np.fft.rfftfreq(N, 1 / RATE)

# delay from the phase slope over 200 Hz - 4 kHz, weighted by coherence
band = (f > 200) & (f < 4000) & (coh > 0.9)
ph = np.unwrap(np.angle(H[band]))
slope = np.polyfit(2 * np.pi * f[band], ph, 1, w=coh[band])[0]
print("residual delay from phase: %.1f us (%.2f samples)" % (-slope * 1e6, -slope * RATE))

centres = [31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000,
           2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500]
rows = []
for c in centres:
    m = (f >= c / 2 ** (1 / 6)) & (f < c * 2 ** (1 / 6))
    if not m.any():
        continue
    g = 10 * np.log10(np.sum(np.abs(H[m]) ** 2 * Sxx[m]) / np.sum(Sxx[m]))
    energy = 10 * np.log10(np.sum(Sxx[m]) / np.sum(Sxx))
    rows.append((c, g, float(np.mean(coh[m])), energy))
    print("%6.0f Hz  %+5.2f dB  coherence %.3f  (DI energy here %5.1f dB)" % (c, g, np.mean(coh[m]), energy))

# null after applying H (whole excerpt, in the frequency domain)
n = 1 << int(np.ceil(np.log2(len(di))))
Hfull = np.interp(np.fft.rfftfreq(n, 1 / RATE), f, H.real) + 1j * np.interp(np.fft.rfftfreq(n, 1 / RATE), f, H.imag)
pred = np.fft.irfft(np.fft.rfft(di, n) * Hfull, n)[:len(di)]
print("null with plain level: %.1f dB; null after applying the measured response: %.1f dB" % (
    rms_db(take - np.dot(take, di) / np.dot(di, di) * di) - rms_db(take), rms_db(take - pred) - rms_db(take)))
with open(os.path.join(HOME, "takes", "%03d" % slot, name + ".response.json"), "w") as fh:
    json.dump({"bands": [{"hz": c, "db": round(g, 2), "coherence": round(k, 3), "di_energy_db": round(e, 1)} for c, g, k, e in rows]}, fh, indent=1)
