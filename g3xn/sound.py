"""Level match analysis in numpy: how loud a take is, how it lines up with its DI, how much
the patch squashes, its tone, and PNG pictures an agent or the app can show.

    levels(x, offset_db)          loudness, VU, peak, crest and clipped samples (an LmLevels dict)
    align(ref, rec)               where ref starts in rec, in samples
    drift(ref, rec)               how many samples rec drifts from ref over ref's length
    squash(sent, take, baseline)  the take's level against the sent signal's (an LmSquash dict)
    response, eq_bands, null_db   the take against its DI
    echo_db, tones                the probe's echo and hum
    sine_db                       one steady sine's level: the test tone and the 60 Hz hum
    spectrum, envelope            what the Levels screen draws
    wave_picture, eq_picture      PNG files, drawn with numpy and zlib only

Every signal is a mono float array at 48 kHz. Levels are in dB: dBFS on raw samples, and on
the DI's scale once levels() adds the rig's offset. Only g3xn.levelmatch loads this module,
and only when level match runs, because numpy comes with the `levelmatch` extra.
"""
import os
import struct
import zlib

import numpy as np

RATE = 48000
SILENT = -99.0          # loudness and VU when nothing plays
CLIP = 0.999            # a sample at or over this is clipped
SPECTRUM_HZ = [20 * 2 ** (k / 6) for k in range(61)]       # 1/6 octave, 20 Hz to 20.5 kHz
THIRD_OCTAVES = [31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600,
                 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500]
OCTAVES = [63, 125, 250, 500, 1000, 2000, 4000, 8000]
# BS.1770 K-weighting at 48 kHz, a high shelf then a high-pass: ((b0, b1, b2), (a0, a1, a2))
K_WEIGHT = [((1.53512485958697, -2.69169618940638, 1.19839281085285), (1.0, -1.69065929318241, 0.73248077421585)),
            ((1.0, -2.0, 1.0), (1.0, -1.99004745483398, 0.99007225036621))]
WELCH = 16384           # frame of the spectrum and the EQ bands
RESPONSE = 8192         # frame of the loop response
WAVE_WIDTH, WAVE_LANE = 1600, 160
EQ_WIDTH, EQ_HEIGHT, EQ_SPAN = 1200, 500, 60
BACKGROUND, GRID = 18, 45
ON, OFF = (90, 220, 90), (230, 70, 60)      # stomp lines: an effect switched on, switched off


def db(x):
    """A linear level in dB (-240 for silence)."""
    return 20 * np.log10(max(float(x), 1e-12))


def rms_db(x):
    x = np.asarray(x, "float64")
    return db(np.sqrt(np.mean(np.square(x)))) if len(x) else db(0.0)


def clipped(x):
    """How many samples sit at or over CLIP."""
    return int(np.count_nonzero(np.abs(np.asarray(x)) >= CLIP))


def k_weight(x, rate=RATE):
    """x through the BS.1770 K-weighting filter, worked in the frequency domain with 1 s of
    padding so the filter's tail does not wrap round to the start."""
    if rate != RATE:
        raise ValueError("K-weighting here is for 48 kHz only, not %d Hz" % rate)
    x = np.asarray(x, "float64")
    n = 1 << int(np.ceil(np.log2(len(x) + RATE)))
    spec = np.fft.rfft(x, n)
    z = np.exp(-1j * np.linspace(0, np.pi, len(spec)))          # e^-jw from 0 to pi
    for b, a in K_WEIGHT:
        spec *= (b[0] + z * (b[1] + z * b[2])) / (a[0] + z * (a[1] + z * a[2]))
    return np.fft.irfft(spec, n)[:len(x)]


def loudness(x):
    """BS.1770 integrated loudness in LUFS: 400 ms blocks every 100 ms, gated at -70 LUFS and
    then 10 LU under the mean of the blocks left. SILENT when no block passes."""
    power = _window_power(k_weight(x), int(0.4 * RATE), int(0.1 * RATE))
    block = -0.691 + 10 * np.log10(power + 1e-30)
    if not np.any(block > -70):
        return SILENT
    gate = -0.691 + 10 * np.log10(np.mean(power[block > -70])) - 10
    return float(-0.691 + 10 * np.log10(np.mean(power[block > max(-70.0, gate)])))


def vu(x):
    """The VU-style level while playing: RMS of 300 ms windows every 100 ms, over the windows
    above -60 dBFS. (median, 95th percentile) in dBFS, or (SILENT, SILENT)."""
    window = 10 * np.log10(_window_power(x, int(0.3 * RATE), int(0.1 * RATE)) + 1e-30)
    playing = window[window > -60]
    if not len(playing):
        return SILENT, SILENT
    return float(np.median(playing)), float(np.percentile(playing, 95))


def levels(x, offset_db=0.0):
    """The LmLevels numbers of a recording. offset_db moves loudness, VU and peak onto the DI's
    scale (a SILENT reading stays SILENT). peak_raw_db, crest_db and clipped read the raw samples."""
    x = np.asarray(x, "float64")
    peak = db(np.max(np.abs(x))) if len(x) else db(0.0)
    vu_db, vu_top_db = vu(x)

    def scaled(v):
        return _r2(v if v == SILENT else v + offset_db)
    return {"loudness_lufs": scaled(loudness(x)), "vu_db": scaled(vu_db), "vu_top_db": scaled(vu_top_db),
            "peak_db": _r2(peak + offset_db), "peak_raw_db": _r2(peak), "crest_db": _r2(peak - rms_db(x)),
            "clipped": clipped(x), "offset_db": _r2(offset_db)}


def align(ref, rec, max_lag_s=0.3, min_lag_s=0.0):
    """Where ref starts in rec, in samples, searched from min_lag_s to max_lag_s. A negative lag
    means rec runs ahead of ref. FFT cross-correlation in either polarity. The answer is the centre
    of the strongest peak, so a peak smeared by clock drift reads at its middle."""
    ref, rec = np.asarray(ref, "float64"), np.asarray(rec, "float64")
    n = 1 << int(np.ceil(np.log2(len(ref) + len(rec))))
    corr = np.abs(np.fft.irfft(np.fft.rfft(rec, n) * np.conj(np.fft.rfft(ref, n)), n))
    lags = np.arange(int(round(min_lag_s * RATE)), int(round(max_lag_s * RATE)) + 1)
    c = corr[lags % n]                          # negative lags read from the end of the circle
    k = int(np.argmax(c))
    if c[k] <= 0:
        return int(lags[k])
    low = np.flatnonzero(c[:k] <= c[k] / 2)
    high = np.flatnonzero(c[k + 1:] <= c[k] / 2)
    lo = low[-1] + 1 if len(low) else 0
    hi = k + 1 + high[0] if len(high) else len(c)
    return int(round(np.sum(lags[lo:hi] * c[lo:hi]) / np.sum(c[lo:hi])))


def drift(ref, rec, window_s=3.0, search_s=None):
    """How many samples rec drifts from ref over ref's whole length (positive: rec runs long), from
    the first and the last window_s of ref lined up apart. Each is searched both ways by search_s
    seconds (None: max(20 ms, 0.25 ms per second of ref)). 0.0 when ref is under 4 windows long."""
    size = int(window_s * RATE)
    if len(ref) < 4 * size:
        return 0.0
    if search_s is None:
        search_s = max(0.02, 0.00025 * len(ref) / RATE)
    first = _lag_near(ref, rec, 0, size, search_s)
    last = _lag_near(ref, rec, len(ref) - size, size, search_s)
    return (last - first) * len(ref) / (len(ref) - size)     # the window centres sit len - size apart


def fine_lag(ref, rec, at, size, guess, pad, least=0.3):
    """Where ref[at:at + size] best matches rec, as a rec index with its fraction, searched pad samples either
    way round rec index `guess`. Normalised cross-correlation in either polarity, with a parabola through the
    peak. With clock drift the answer belongs to the window's centre. None when the search runs off rec, the
    peak sits on the search's edge, or the match is under `least` (quiet, or not this signal)."""
    seg = np.asarray(ref[at:at + size], "float64")
    lo = int(np.floor(guess)) - pad
    width = 2 * pad + 1
    if lo < 0 or lo + size + width > len(rec) or not np.any(seg):
        return None
    r = np.asarray(rec[lo:lo + size + width], "float64")
    n = 1 << int(np.ceil(np.log2(len(seg) + len(r))))
    corr = np.fft.irfft(np.fft.rfft(r, n) * np.conj(np.fft.rfft(seg, n)), n)[:width]
    total = np.concatenate([[0.0], np.cumsum(np.square(r))])
    energy = total[size:size + width] - total[:width]
    match = np.abs(corr) / np.sqrt(np.maximum(energy * np.dot(seg, seg), 1e-30))
    k = int(np.argmax(match))
    if match[k] < least or k in (0, width - 1):
        return None
    y0, y1, y2 = match[k - 1], match[k], match[k + 1]
    bend = y0 - 2 * y1 + y2
    return lo + k + (0.5 * (y0 - y2) / bend if bend < 0 else 0.0)


def clock_line(ref, rec, guess, centre, window_s=1.0, max_ppm=600):
    """How ref maps onto rec when the two clocks drift apart: (a, b), with ref sample n at rec index
    a + n * (1 + b), each with its fraction. guess: a rec index that ref sample `centre` sits near (within
    2 ms). Windows of window_s every half window are matched with fine_lag, one after the other out from
    centre, each searched round where the windows found so far put it. A straight line through the
    matches, refitted without the ones far off it, gives a and b. None with under 2 matches."""
    size = min(int(window_s * RATE), len(ref))
    hop = max(size // 2, 1)
    starts = list(range(0, len(ref) - size + 1, hop))
    if not starts:
        return None
    first = min(range(len(starts)), key=lambda i: abs(starts[i] + size / 2 - centre))
    found = {}                                  # window centre in ref: its rec index

    def sweep(order):
        last = None
        for i in order:
            at = starts[i]
            if last is None:
                near, pad = guess + (at - centre), int(0.002 * RATE)
            else:
                centres = sorted(found)
                slope = (np.polyfit(centres, [found[c] - c for c in centres], 1)[0] if len(centres) > 1 else 0.0)
                near = last[1] + (at + size / 2 - last[0]) * (1 + slope) - size / 2
                pad = 32 + int(abs(at + size / 2 - last[0]) * max_ppm * 1e-6)
            pos = fine_lag(ref, rec, at, size, near, pad)
            if pos is not None:
                found[at + size / 2] = pos + size / 2
                last = (at + size / 2, pos + size / 2)
    sweep(range(first, len(starts)))
    sweep(range(first, -1, -1))
    if len(found) < 2:
        return None
    centres = np.array(sorted(found))
    lags = np.array([found[c] for c in centres]) - centres
    keep = np.ones(len(centres), bool)
    for _ in range(4):
        b, a = np.polyfit(centres[keep], lags[keep], 1)
        off = np.abs(lags - (a + b * centres))
        near = off <= max(1.0, 3 * float(np.median(off[keep])))
        if near.sum() < 2 or (near == keep).all():
            break
        keep = near
    return float(a), float(b)


def stretch(x, extra):
    """x resampled by linear interpolation onto len(x) + extra samples. stretch(take, -drift)
    takes a clock drift out."""
    x = np.asarray(x, "float64")
    return np.interp(np.linspace(0, len(x) - 1, len(x) + int(round(extra))), np.arange(len(x)), x)


def echo_db(ref, rec, after_s=0.02):
    """The strongest echo of ref in rec, in dB against its main arrival: the highest cross-correlation
    at least after_s after the strongest one. SILENT when rec ends before that."""
    ref, rec = np.asarray(ref, "float64"), np.asarray(rec, "float64")
    n = 1 << int(np.ceil(np.log2(len(ref) + len(rec))))
    corr = np.abs(np.fft.irfft(np.fft.rfft(rec, n) * np.conj(np.fft.rfft(ref, n)), n))[:len(rec)]
    main = int(np.argmax(corr))
    later = corr[main + int(after_s * RATE):]
    return _r2(db(np.max(later) / max(float(corr[main]), 1e-30))) if len(later) else SILENT


def tones(x, count=5, below=2000.0):
    """The loudest steady tones in x under `below` Hz, loudest first: [{"hz", "db"}], each in dBFS as
    the RMS of a sine at that level. Mains hum and its harmonics show up here."""
    power = _power(x) * 2 / np.sum(np.hanning(WELCH)) ** 2
    freq = np.fft.rfftfreq(WELCH, 1 / RATE)
    k = np.arange(1, len(power) - 1)
    k = k[(power[k] >= power[k - 1]) & (power[k] > power[k + 1]) & (freq[k] < below)]
    return [{"hz": _r2(freq[i]), "db": _r2(10 * np.log10(power[i] + 1e-30))} for i in k[np.argsort(-power[k])][:count]]


def sine_db(x, hz):
    """The peak level in dBFS of the steady sine at `hz` in x: a least-squares fit of a sine and a
    cosine at that frequency, so noise and other tones barely move it. -240 when x is silent."""
    x = np.asarray(x, "float64")
    if not len(x):
        return db(0.0)
    t = 2 * np.pi * hz * np.arange(len(x)) / RATE
    basis = np.stack([np.sin(t), np.cos(t)], axis=1)
    (a, b), *_ = np.linalg.lstsq(basis, x, rcond=None)
    return db(np.hypot(a, b))


def squash(sent, take, baseline=None):
    """How the patch answers soft and loud playing (an LmSquash dict): a straight line of the take's
    100 ms levels against the sent signal's, over the blocks where the sent signal plays (above
    max(-50, its 95th percentile - 30) dBFS). slope 1 means no squash, 0.5 means 2:1. vs_empty is
    the Empty patch's slope (baseline, else 1) over this slope. None under 20 playing blocks."""
    size = int(0.1 * RATE)
    n = min(len(sent), len(take)) // size
    if n < 20:
        return None
    sent_db, take_db = _block_db(sent, size, n), _block_db(take, size, n)
    playing = sent_db > max(-50.0, np.percentile(sent_db, 95) - 30)
    if np.count_nonzero(playing) < 20:
        return None
    slope, gain = np.polyfit(sent_db[playing], take_db[playing], 1)
    soft, loud = np.percentile(sent_db[playing], 20), np.percentile(sent_db[playing], 90)
    return {"slope": round(float(slope), 3), "vs_empty": _r2((baseline or 1.0) / max(float(slope), 1e-3)),
            "in_spread_db": _r2(loud - soft), "out_spread_db": _r2(slope * (loud - soft)),
            "gain_soft_db": _r2(gain + (slope - 1) * soft), "gain_loud_db": _r2(gain + (slope - 1) * loud)}


def null_db(di, take):
    """How deep the take nulls against the DI: what is left after the best scale of the DI, in dB
    against the take. It means something on the DI patch only."""
    di, take = _pair(di, take)
    scale = np.dot(take, di) / max(np.dot(di, di), 1e-30)
    return rms_db(take - scale * di) - rms_db(take)


def response(di, take):
    """The loop's response, take against DI, in third-octave bands: Welch-averaged H = Sxy / Sxx
    (8192-point Hann frames every 2048 samples) with its coherence. Bands where the DI holds no
    energy are left out. [{"hz", "db", "coherence"}]"""
    di, take = _pair(di, take)
    sxx = syy = sxy = 0
    for x, y in zip(_frames(di, RESPONSE, RESPONSE // 4), _frames(take, RESPONSE, RESPONSE // 4)):
        sxx = sxx + np.abs(x) ** 2
        syy = syy + np.abs(y) ** 2
        sxy = sxy + y * np.conj(x)
    gain = np.abs(sxy) ** 2 / np.maximum(sxx, 1e-30) ** 2
    coherence = np.abs(sxy) ** 2 / np.maximum(sxx * syy, 1e-30)
    freq = np.fft.rfftfreq(RESPONSE, 1 / RATE)
    out = []
    for hz in THIRD_OCTAVES:
        band = (freq >= hz / 2 ** (1 / 6)) & (freq < hz * 2 ** (1 / 6))
        energy = np.sum(sxx[band])
        if energy > 0:
            out.append({"hz": hz, "db": _r2(10 * np.log10(np.sum(gain[band] * sxx[band]) / energy + 1e-30)),
                        "coherence": round(float(np.mean(coherence[band])), 3)})
    return out


def eq_bands(di, take, centres=OCTAVES):
    """The take's tone against the DI's in octave bands, in dB, with the overall level difference
    taken out (shape only). [{"hz", "db"}]"""
    di, take = _pair(di, take)
    di_power, take_power = _power(di), _power(take)
    freq = np.fft.rfftfreq(WELCH, 1 / RATE)
    overall = _ratio_db(np.sum(take_power), np.sum(di_power))
    out = []
    for hz in centres:
        band = (freq >= hz / 2 ** 0.5) & (freq < hz * 2 ** 0.5)
        out.append({"hz": hz, "db": _r2(_ratio_db(np.sum(take_power[band]), np.sum(di_power[band])) - overall)})
    return out


def spectrum(x):
    """The long-term spectrum on SPECTRUM_HZ in dB: Welch power (16384-point Hann frames, 50 %
    overlap), the mean of the bins within 1/12 octave of each centre."""
    power = _power(x)
    freq = np.fft.rfftfreq(WELCH, 1 / RATE)
    return [_r2(10 * np.log10(np.mean(power[(freq >= hz / 2 ** (1 / 12)) & (freq < hz * 2 ** (1 / 12))]) + 1e-30))
            for hz in SPECTRUM_HZ]


def envelope(x, columns):
    """An LmEnvelope of x in `columns` columns: each column's min, max and RMS, with the samples
    clipped to -1..1 and the numbers rounded to 4 places."""
    x = np.clip(np.asarray(x, "float64"), -1.0, 1.0)
    if len(x) < columns:
        x = np.pad(x, (0, columns - len(x)))
    edges = np.arange(columns) * len(x) // columns
    sizes = np.diff(np.append(edges, len(x)))
    rms = np.sqrt(np.add.reduceat(np.square(x), edges) / sizes)
    return {"min": _r4(np.minimum.reduceat(x, edges)), "max": _r4(np.maximum.reduceat(x, edges)), "rms": _r4(rms)}


def write_png(path, rgb):
    """Write an 8-bit RGB picture (an array of height x width x 3) as a PNG file, making its folder."""
    rgb = np.ascontiguousarray(rgb, np.uint8)
    height, width, _ = rgb.shape
    rows = np.concatenate([np.zeros((height, 1), np.uint8), rgb.reshape(height, -1)], axis=1)   # filter 0 per row

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows.tobytes(), 6)) + chunk(b"IEND", b""))


def wave_picture(path, tracks, marks=()):
    """Waveforms one above the other on one time axis, 1600 px wide and 160 px per track, each track
    scaled to its own peak. tracks: [(samples, (r, g, b))]. marks: [(seconds, on)], drawn as 2 px
    lines over every track, green for on and red for off."""
    length = max([len(x) for x, _ in tracks] + [1])
    img = np.full((WAVE_LANE * len(tracks), WAVE_WIDTH, 3), BACKGROUND, np.uint8)
    half = WAVE_LANE // 2 - 4
    for k, (x, colour) in enumerate(tracks):
        x = np.pad(np.asarray(x, "float64"), (0, length - len(x)))
        env = envelope(x / max(float(np.max(np.abs(x))), 1e-9), WAVE_WIDTH)
        top, middle = k * WAVE_LANE, k * WAVE_LANE + WAVE_LANE // 2
        fill = np.minimum(255, np.array(colour) * 0.55 + 60)
        img[middle, :] = 50
        for col, (low, high, rms) in enumerate(zip(env["min"], env["max"], env["rms"])):
            img[middle - int(high * half):middle - int(low * half) + 1, col] = colour
            img[middle - int(rms * half):middle + int(rms * half) + 1, col] = fill
        img[top:top + WAVE_LANE, :6] = colour
        img[top + WAVE_LANE - 1, :] = 60
    for seconds, on in marks:
        col = max(0, int(seconds * RATE / length * (WAVE_WIDTH - 1)))
        img[:, col:col + 2] = ON if on else OFF
    write_png(path, img)


def eq_picture(path, curves):
    """Spectra on one chart, 1200 x 500 px: log frequency from 20 Hz over 3 decades, 60 dB tall,
    a grid line every 10 dB. curves: [(dB values on SPECTRUM_HZ, (r, g, b))]. The top of the chart
    sits at the highest value, rounded up to 10 dB."""
    img = np.full((EQ_HEIGHT, EQ_WIDTH, 3), BACKGROUND, np.uint8)
    top = 10 * np.ceil(max(max(values) for values, _ in curves) / 10)
    for d in range(0, EQ_SPAN + 1, 10):
        img[int(d / EQ_SPAN * (EQ_HEIGHT - 1)), :] = GRID
    for hz in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
        img[:, int(np.log10(hz / 20) / 3 * (EQ_WIDTH - 1))] = GRID
    xs = np.log10(np.array(SPECTRUM_HZ) / 20) / 3 * (EQ_WIDTH - 1)
    for values, colour in curves:
        ys = (top - np.asarray(values, "float64")) / EQ_SPAN * (EQ_HEIGHT - 1)
        for i in range(len(xs) - 1):
            _line(img, xs[i], ys[i], xs[i + 1], ys[i + 1], colour)
    write_png(path, img)


def _r2(v):
    return round(float(v), 2)


def _r4(values):
    return np.round(values, 4).tolist()


def _ratio_db(a, b):
    return 10 * np.log10((a + 1e-30) / (b + 1e-30))


def _pair(di, take):
    """The DI and the take as float64 arrays of the same length."""
    n = min(len(di), len(take))
    return np.asarray(di[:n], "float64"), np.asarray(take[:n], "float64")


def _window_power(x, size, hop):
    """The mean square of x over windows of `size` samples, one every `hop`, the last full one included."""
    x = np.asarray(x, "float64")
    if len(x) < size:
        return np.zeros(0)
    total = np.concatenate([[0.0], np.cumsum(np.square(x))])
    starts = np.arange(0, len(x) - size + 1, hop)
    return np.maximum(total[starts + size] - total[starts], 0.0) / size


def _block_db(x, size, n):
    """The RMS of x's first n blocks of `size` samples, in dBFS."""
    blocks = np.asarray(x[:n * size], "float64").reshape(n, size)
    return 10 * np.log10(np.mean(np.square(blocks), axis=1) + 1e-30)


def _lag_near(ref, rec, at, size, search_s):
    """The lag of ref[at:at + size] in rec around the same place, searched both ways by search_s seconds."""
    pad = int(np.ceil(search_s * RATE))
    lo = max(0, at - pad)
    found = align(ref[at:at + size], rec[lo:at + size + pad], (at - lo + pad) / RATE, (at - lo - pad) / RATE)
    return found - (at - lo)


def _frames(x, size, hop):
    """The Hann-windowed rffts of x's frames (one zero-padded frame when x is shorter than `size`)."""
    x = np.asarray(x, "float64")
    if len(x) < size:
        x = np.pad(x, (0, size - len(x)))
    window = np.hanning(size)
    for at in range(0, len(x) - size + 1, hop):
        yield np.fft.rfft(x[at:at + size] * window)


def _power(x):
    """Welch power per bin: the mean |X|^2 of WELCH-point Hann frames at 50 % overlap."""
    total, count = 0.0, 0
    for spec in _frames(x, WELCH, WELCH // 2):
        total, count = total + np.abs(spec) ** 2, count + 1
    return total / count


def _line(img, x0, y0, x1, y1, colour):
    """A 2 px line, clipped to the picture."""
    n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
    xs = np.clip(np.round(np.linspace(x0, x1, n)).astype(int), 0, img.shape[1] - 1)
    ys = np.clip(np.round(np.linspace(y0, y1, n)).astype(int), 0, img.shape[0] - 1)
    img[ys, xs] = colour
    img[np.minimum(ys + 1, img.shape[0] - 1), xs] = colour
