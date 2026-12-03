"""Level match analysis on synthetic 48 kHz signals (no pedal, no sound card)."""
import pin_mode  # noqa: F401  (G3Xn mode for these tests)
import importlib.util
import os
import struct
import tempfile
import unittest
import zlib

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
if HAVE_NUMPY:
    import numpy as np

    from g3xn import sound

RATE = 48000


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
class SoundTest(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(1)

    def noise(self, samples, db):
        """White noise of `samples` samples at an RMS level in dBFS."""
        return self.rng.standard_normal(int(samples)) * 10 ** (db / 20)

    def compressed(self):
        """600 blocks of 100 ms noise at levels from -40 to -10 dBFS, and a 2:1 compressor's take of it."""
        levels = self.rng.uniform(-40, -10, 600)
        sent = np.concatenate([self.noise(4800, level) for level in levels])
        take = sent * np.repeat(10 ** (-(levels + 50) / 2 / 20), 4800)
        return sent, take

    def folder(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return tmp.name

    def picture_size(self, path):
        with open(path, "rb") as f:
            data = f.read()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        return struct.unpack(">II", data[16:24])

    def test_sine_db_reads_one_frequency(self):
        # The test tone at 440 Hz and mains hum at 60 Hz, each read on its own under noise.
        t = np.arange(RATE) / RATE
        x = 0.1 * np.sin(2 * np.pi * 440 * t + 0.3) + 0.01 * np.sin(2 * np.pi * 60 * t + 1.0) + self.noise(RATE, -60)
        self.assertAlmostEqual(sound.sine_db(x, 440), -20.0, delta=0.05)
        self.assertAlmostEqual(sound.sine_db(x, 60), -40.0, delta=0.1)
        self.assertLess(sound.sine_db(x, 1000), -80)
        self.assertLess(sound.sine_db(np.zeros(RATE), 440), -200)

    def test_known_gain_reads_as_that_gain(self):
        x = self.noise(20 * RATE, -30)
        quiet, loud = sound.levels(x), sound.levels(x * 10 ** (6 / 20))
        for key in ("loudness_lufs", "vu_db", "peak_db"):
            self.assertAlmostEqual(loud[key] - quiet[key], 6.0, delta=0.01, msg=key)
        shifted = sound.levels(x, offset_db=3.0)
        self.assertAlmostEqual(shifted["peak_db"] - quiet["peak_db"], 3.0, delta=1e-6)
        self.assertEqual(shifted["peak_raw_db"], quiet["peak_raw_db"])
        self.assertEqual(shifted["offset_db"], 3.0)

    def test_sine_loudness_matches_bs1770(self):
        t = np.arange(10 * RATE) / RATE
        self.assertAlmostEqual(sound.loudness(0.1 * np.sin(2 * np.pi * 1000 * t)), -23.0, delta=0.1)

    def test_silence_reads_minus_99(self):
        silence = np.zeros(5 * RATE)
        self.assertEqual(sound.loudness(silence), -99.0)
        self.assertEqual(sound.vu(silence), (-99.0, -99.0))

    def test_vu_median_and_top(self):
        median, top = sound.vu(np.concatenate([self.noise(10 * RATE, -30), self.noise(10 * RATE, -20)]))
        self.assertTrue(-30 < median < -20, median)
        self.assertAlmostEqual(top, -20, delta=0.5)

    def test_two_to_one_compressor_reads_slope_half(self):
        sent, take = self.compressed()
        self.assertAlmostEqual(sound.squash(sent, take)["slope"], 0.5, delta=0.03)

    def test_squash_vs_empty_uses_baseline(self):
        sent, take = self.compressed()
        self.assertAlmostEqual(sound.squash(sent, take, baseline=1.03)["vs_empty"], 2.06, delta=0.12)
        plain = sound.squash(sent, take)
        self.assertAlmostEqual(plain["vs_empty"], 1 / plain["slope"], delta=0.01)
        few = np.concatenate([self.noise(19 * 4800, -20), np.zeros(10 * RATE)])
        self.assertIsNone(sound.squash(few, few))

    def test_clipping_counts_samples(self):
        # 50 periods of 1 kHz: 100 peaks reach 0.9995, every other sample stays under 0.992
        x = 0.9995 * np.sin(2 * np.pi * 1000 * np.arange(2400) / RATE)
        self.assertEqual(sound.levels(x)["clipped"], 100)

    def test_align_finds_known_delay_and_polarity(self):
        ref = self.noise(2 * RATE, -20)
        rec = np.concatenate([np.zeros(3793), 0.5 * ref])
        rec = rec + self.noise(len(rec), -80)
        self.assertEqual(sound.align(ref, rec), 3793)
        self.assertEqual(sound.align(ref, -rec), 3793)

    def test_drift_both_directions(self):
        ref = self.noise(60 * RATE, -20)
        self.assertAlmostEqual(sound.drift(ref, sound.stretch(ref, 480)), 480, delta=2)
        self.assertAlmostEqual(sound.drift(ref, sound.stretch(ref, -480)), -480, delta=2)

    def test_stretch_removes_drift(self):
        ref = self.noise(60 * RATE, -20)
        self.assertAlmostEqual(sound.drift(ref, sound.stretch(sound.stretch(ref, 480), -480)), 0, delta=2)

    def test_null_and_response_of_plain_gain(self):
        di = self.noise(10 * RATE, -20)
        take = 0.5 * di
        self.assertLess(sound.null_db(di, take), -60)
        bands = sound.response(di, take)
        self.assertGreater(len(bands), 20)
        for band in bands:
            self.assertAlmostEqual(band["db"], -6.02, delta=0.05, msg=band)
            self.assertGreater(band["coherence"], 0.99, msg=band)

    def test_eq_bands_shape_only(self):
        di = self.noise(10 * RATE, -20)
        bands = sound.eq_bands(di, 0.5 * di)
        self.assertEqual([b["hz"] for b in bands], [63, 125, 250, 500, 1000, 2000, 4000, 8000])
        for band in bands:
            self.assertAlmostEqual(band["db"], 0.0, delta=0.05, msg=band)

    def test_spectrum_peak_at_tone(self):
        t = np.arange(5 * RATE) / RATE
        curve = sound.spectrum(0.1 * np.sin(2 * np.pi * 1000 * t))
        self.assertEqual(len(curve), 61)
        self.assertEqual(int(np.argmax(curve)), 34)
        self.assertAlmostEqual(sound.SPECTRUM_HZ[34], 1016, delta=1)

    def test_envelope_columns_and_bounds(self):
        x = self.noise(2 * RATE, -20)
        x[100] = 1.7
        env = sound.envelope(x, 500)
        for key in ("min", "max", "rms"):
            self.assertEqual(len(env[key]), 500, key)
        for low, high, rms in zip(env["min"], env["max"], env["rms"]):
            self.assertTrue(-1 <= low <= rms <= high <= 1, (low, rms, high))

    def test_png_is_valid(self):
        path = os.path.join(self.folder(), "small.png")
        rgb = np.zeros((7, 5, 3), np.uint8)
        rgb[..., 0] = 200
        sound.write_png(path, rgb)
        self.assertEqual(self.picture_size(path), (5, 7))
        with open(path, "rb") as f:
            data = f.read()
        at = data.index(b"IDAT")
        (length,) = struct.unpack(">I", data[at - 4:at])
        self.assertEqual(len(zlib.decompress(data[at + 4:at + 4 + length])), 7 * (1 + 3 * 5))

    def test_pictures_write_files(self):
        folder = self.folder()
        di = self.noise(3 * RATE, -20)
        take = 2 * di
        wave_path, eq_path = os.path.join(folder, "wave.png"), os.path.join(folder, "eq.png")
        sound.wave_picture(wave_path, [(di, (200, 200, 200)), (take, (255, 176, 0))], marks=[(1.0, True), (2.0, False)])
        sound.eq_picture(eq_path, [(sound.spectrum(di), (200, 200, 200)), (sound.spectrum(take), (255, 176, 0))])
        self.assertEqual(self.picture_size(wave_path), (1600, 320))
        self.assertEqual(self.picture_size(eq_path), (1200, 500))

    def test_drift_search_grows_with_length(self):
        ref = self.noise(240 * RATE, -20)
        self.assertAlmostEqual(sound.drift(ref, sound.stretch(ref, 1440)), 1440, delta=2)


if __name__ == "__main__":
    unittest.main()
