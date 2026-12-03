"""Shared helpers for the level match trial: devices, 24-bit WAV in/out, dB, play-and-record, alignment.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import os
import wave

import numpy as np
import sounddevice as sd

RATE = 48000
HOME = os.path.expanduser(r"~/.g3xn/levelmatch")


def device(name, kind):
    """A WASAPI device by part of its name (indices change after replugging, names don't)."""
    apis = sd.query_hostapis()
    for i, d in enumerate(sd.query_devices()):
        if apis[d["hostapi"]]["name"] == "Windows WASAPI" and name in d["name"] and d["max_%s_channels" % kind] > 0:
            return i, d
    raise SystemExit("no WASAPI %s device %r" % (kind, name))


def db(x):
    return 20 * np.log10(max(float(x), 1e-12))


def rms_db(x):
    return db(np.sqrt(np.mean(np.asarray(x, "float64") ** 2)))


def save24(path, x):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pcm = np.clip(np.round(np.asarray(x) * 8388607), -8388608, 8388607).astype("<i4")
    raw = pcm.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(3)
        w.setframerate(RATE)
        w.writeframes(raw)


def load24(path):
    with wave.open(path, "rb") as w:
        assert w.getsampwidth() == 3 and w.getnchannels() == 1 and w.getframerate() == RATE
        raw = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, 3)
    b = np.zeros((len(raw), 4), np.uint8)
    b[:, :3] = raw
    v = b.view("<i4")[:, 0]
    v = np.where(v >= 1 << 23, v - (1 << 24), v)
    return (v / 8388607.0).astype("float32")


def reamp(clip, gain_db=0.0, out="BenQ", inp="Rocksmith", lead=0.3, tail=1.0):
    """Play `clip` (left channel only, right silent) into the pedal and record what comes back.
    Returns (played, recorded) as float32 arrays of the same length."""
    IN, din = device(inp, "input")
    OUT, _ = device(out, "output")
    sig = np.concatenate([np.zeros(int(lead * RATE)), clip * 10 ** (gain_db / 20), np.zeros(int(tail * RATE))]).astype("float32")
    if np.max(np.abs(sig)) > 0.99:
        raise SystemExit("playback would clip: peak %.1f dBFS" % db(np.max(np.abs(sig))))
    out2 = np.zeros((len(sig), 2), "float32")
    out2[:, 0] = sig
    rec = sd.playrec(out2, samplerate=RATE, channels=din["max_input_channels"], dtype="float32",
                     device=(IN, OUT), blocking=True)
    return sig, rec[:, 0].copy()


def align(ref, rec, max_ms=200):
    """Delay (samples) of `ref` inside `rec`, by FFT cross-correlation, searching 0..max_ms."""
    n = 1 << int(np.ceil(np.log2(len(ref) + len(rec))))
    c = np.fft.irfft(np.fft.rfft(rec, n) * np.conj(np.fft.rfft(ref, n)), n)
    lim = int(max_ms / 1000 * RATE)
    return int(np.argmax(np.abs(c[:lim])))
