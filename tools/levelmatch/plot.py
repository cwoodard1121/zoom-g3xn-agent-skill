"""Waveform and EQ pictures with numpy only (no matplotlib here): PNGs an agent can look at.

    plot.py <clip> <slot> [<slot> ...]

Writes ~/.g3xn/levelmatch/plots/<clip>-wave.png (DI on top, then each slot's take, same time axis,
each scaled to its own peak and labelled by a coloured bar) and <clip>-eq.png (long-term spectrum,
1/6-octave smoothed, each curve shifted so its overall level matches the DI's: shape only).
Prints the EQ difference vs the DI in octave bands.

Each take is compared with the stretch of the DI it was made from: start_s from the take's .json
(written by measure.py), length = the take's length. Colours: DI grey, then orange, blue, green, pink.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import json
import os
import struct
import sys
import zlib

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio_io import HOME, RATE, load24  # noqa: E402

COLOURS = [(200, 200, 200), (255, 140, 40), (80, 180, 255), (120, 230, 120), (240, 90, 160)]


def png(path, img):
    h, w, _ = img.shape
    raw = b"".join(b"\x00" + img[y].astype(np.uint8).tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def line(img, x0, y0, x1, y1, c):
    n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
    xs = np.clip(np.round(np.linspace(x0, x1, n)).astype(int), 0, img.shape[1] - 1)
    ys = np.clip(np.round(np.linspace(y0, y1, n)).astype(int), 0, img.shape[0] - 1)
    img[ys, xs] = c
    img[np.clip(ys + 1, 0, img.shape[0] - 1), xs] = c


def waves(path, tracks, W=1600, H=160):
    img = np.full((H * len(tracks), W, 3), 18, np.uint8)
    for k, (x, c) in enumerate(tracks):
        top = k * H
        img[top:top + H, :6] = c
        img[top + H // 2, :] = 50
        cols = np.array_split(x, W)
        peak = max(np.max(np.abs(x)), 1e-9)
        for i, col in enumerate(cols):
            if not len(col):
                continue
            lo, hi = col.min() / peak, col.max() / peak
            y0, y1 = top + H // 2 - int(hi * (H // 2 - 4)), top + H // 2 - int(lo * (H // 2 - 4))
            img[y0:y1 + 1, i] = c
            r = np.sqrt(np.mean(col.astype("float64") ** 2)) / peak
            img[top + H // 2 - int(r * (H // 2 - 4)):top + H // 2 + int(r * (H // 2 - 4)) + 1, i] = np.minimum(255, np.array(c) * 0.55 + 60)
        img[top + H - 1, :] = 60
    png(path, img)


def spectrum(x, N=16384):
    win = np.hanning(N)
    acc = np.zeros(N // 2 + 1)
    for i in range(0, len(x) - N, N // 2):
        acc += np.abs(np.fft.rfft(x[i:i + N] * win)) ** 2
    f = np.fft.rfftfreq(N, 1 / RATE)
    centres = 20 * 2 ** (np.arange(0, 10 * 6 + 1) / 6)          # 20 Hz .. 20 kHz, 1/6 octave
    out = []
    for c in centres:
        m = (f >= c / 2 ** (1 / 12)) & (f < c * 2 ** (1 / 12))
        out.append(10 * np.log10(np.mean(acc[m]) + 1e-30) if m.any() else np.nan)
    return centres, np.array(out)


def eq(path, curves, W=1200, H=500, top_db=10, span=60):
    img = np.full((H, W, 3), 18, np.uint8)
    for d in range(0, span + 1, 10):
        img[int(d / span * (H - 1)), :] = 45
    for fr in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
        img[:, int(np.log10(fr / 20) / 3 * (W - 1))] = 45
    for (c, s), col in curves:
        xs = np.log10(c / 20) / 3 * (W - 1)
        ys = (top_db - s) / span * (H - 1)
        for i in range(len(xs) - 1):
            if np.isfinite(ys[i]) and np.isfinite(ys[i + 1]):
                line(img, xs[i], ys[i], xs[i + 1], ys[i + 1], col)
    png(path, img)


def di_for(full, take, info):
    """The stretch of the full DI clip a take was made from."""
    a = int(float(info.get("start_s", 0.0)) * RATE)
    return full[a:a + len(take)]


def main():
    clip, slots = sys.argv[1], [int(s) for s in sys.argv[2:]]
    full = load24(os.path.join(HOME, "di", clip + ".wav"))
    takes, infos = [], []
    for s in slots:
        folder = os.path.join(HOME, "takes", "%03d" % s)
        takes.append(load24(os.path.join(folder, clip + ".wav")))
        with open(os.path.join(folder, clip + ".json")) as f:
            infos.append(json.load(f))
    starts = {round(float(i.get("start_s", 0.0)), 3) for i in infos}
    if len(starts) > 1:
        print("note: the takes start at different points of the DI (%s); the waveform picture lines them "
              "up from their own start" % ", ".join("%g s" % s for s in sorted(starts)))
    dis = [di_for(full, t, i) for t, i in zip(takes, infos)]
    n = min(min(len(t) for t in takes), min(len(d) for d in dis))
    tracks = [(dis[0][:n], COLOURS[0])] + [(t[:n], COLOURS[(i + 1) % len(COLOURS)]) for i, t in enumerate(takes)]
    plots = os.path.join(HOME, "plots")
    waves(os.path.join(plots, clip + "-wave.png"), tracks)
    ref_c, ref_s0 = spectrum(dis[0][:n])
    curves = [((ref_c, ref_s0 - np.nanmax(ref_s0)), COLOURS[0])]
    for i, t in enumerate(takes):
        ref_c, ref_s = spectrum(dis[i][:len(t)])
        c, s = spectrum(t[:len(dis[i])])
        shift = 10 * np.log10(np.nansum(10 ** (ref_s / 10)) / np.nansum(10 ** (s / 10)))
        curves.append(((c, s + shift - np.nanmax(ref_s)), COLOURS[(i + 1) % len(COLOURS)]))
        diff = s + shift - ref_s
        print("slot %d EQ vs DI (same overall level), octave bands:" % slots[i])
        print("  " + "  ".join("%dHz %+.1f" % (fc, np.nanmean(diff[(c >= fc / 1.41) & (c < fc * 1.41)]))
                               for fc in (31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)))
    eq(os.path.join(plots, clip + "-eq.png"), curves)
    print("wrote", os.path.join(plots, clip + "-wave.png"), "and", os.path.join(plots, clip + "-eq.png"))


if __name__ == "__main__":
    main()
