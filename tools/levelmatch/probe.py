"""Probe the test loop: PC output jack -> pedal input -> pedal (Empty patch) -> mixer -> Rocksmith USB -> PC.

    probe.py [output device name part, default "BenQ"]

1. Hum: record 3 s with silence playing.
2. Chirps: a 60 ms log chirp, left channel only (right stays silent: a stereo plug in a mono jack
   shorts the right channel), at rising levels. For each: round-trip delay from cross-correlation,
   peak and level of what came back, any echo (a feedback loop), any clipping.
Stops raising the level once the return peak passes -12 dBFS.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import sys

import numpy as np
import sounddevice as sd

RATE = 48000


def find(name, kind):
    apis = sd.query_hostapis()
    for i, d in enumerate(sd.query_devices()):
        if apis[d["hostapi"]]["name"] == "Windows WASAPI" and name in d["name"] and d["max_%s_channels" % kind] > 0:
            return i, d
    raise SystemExit("no WASAPI %s device with %r in its name" % (kind, name))


IN, din = find("Rocksmith", "input")
OUT, dout = find(sys.argv[1] if len(sys.argv) > 1 else "BenQ", "output")
print("in :", IN, din["name"], din["max_input_channels"], "ch")
print("out:", OUT, dout["name"])


def db(x):
    return 20 * np.log10(max(float(x), 1e-12))


def playrec(left, seconds_after=0.6):
    pad = np.zeros(int(seconds_after * RATE), "float32")
    sig = np.concatenate([np.zeros(int(0.2 * RATE), "float32"), left.astype("float32"), pad])
    out = np.zeros((len(sig), 2), "float32")
    out[:, 0] = sig                                    # left only; right silent
    rec = sd.playrec(out, samplerate=RATE, channels=din["max_input_channels"], dtype="float32",
                     device=(IN, OUT), blocking=True)
    return sig, rec


# 1. hum / noise floor
_, rec = playrec(np.zeros(int(3.0 * RATE)), 0.0)
for ch in range(rec.shape[1]):
    x = rec[int(0.3 * RATE):, ch]
    rms, peak = np.sqrt(np.mean(x ** 2)), np.max(np.abs(x))
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) / len(x) * 2
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    top = sorted(((spec[i], f[i]) for i in range(1, len(f)) if f[i] < 2000), reverse=True)[:5]
    print("noise ch%d: rms %.1f dBFS, peak %.1f dBFS, loudest tones: %s" % (
        ch, db(rms), db(peak), ", ".join("%.0f Hz %.0f dB" % (fr, db(a)) for a, fr in top)))
same = rec.shape[1] == 2 and np.allclose(rec[:, 0], rec[:, 1], atol=1e-6)
print("input channels identical:", same)

# 2. chirps at rising levels
n = int(0.06 * RATE)
t = np.arange(n) / RATE
f0, f1 = 150.0, 5000.0
k = np.log(f1 / f0) / t[-1]
chirp = np.sin(2 * np.pi * f0 * (np.exp(k * t) - 1) / k) * np.hanning(n)
for level in (-46, -40, -34, -28, -22, -16):
    sig, rec = playrec(chirp * 10 ** (level / 20))
    x = rec[:, 0]
    corr = np.correlate(x, chirp, mode="valid")
    lag = int(np.argmax(np.abs(corr)))
    sent_at = int(0.2 * RATE)
    delay_ms = (lag - sent_at) / RATE * 1000
    main = np.abs(corr[lag])
    later = np.abs(corr[lag + int(0.02 * RATE):]) if lag + int(0.02 * RATE) < len(corr) else np.zeros(1)
    echo = db(np.max(later) / main) if main > 0 else 0
    seg = x[max(lag - 100, 0): lag + n + 100]
    peak = np.max(np.abs(seg))
    noise = np.sqrt(np.mean(x[: int(0.15 * RATE)] ** 2))
    clipped = int(np.sum(np.abs(x) > 0.999))
    print("sent %4d dBFS -> delay %6.1f ms, back peak %6.1f dBFS (gain %+5.1f dB), SNR %5.1f dB, "
          "strongest later copy %6.1f dB, clipped samples %d" % (
              level, delay_ms, db(peak), db(peak) - level, db(peak) - db(noise), echo, clipped))
    sys.stdout.flush()
    if db(peak) > -12:
        break
