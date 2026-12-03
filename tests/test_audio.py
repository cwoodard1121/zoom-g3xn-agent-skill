"""Level match audio: WAV files, devices by name, the take gate, SoundCard on a fake sounddevice
module and SimLoop on the virtual pedal. No test opens a sound device: every test replaces
`audio._sd` with the fake below, so a call that slips past it fails instead of reaching PortAudio."""
import pin_mode  # noqa: F401  (G3Xn mode for these tests)
import importlib.util
import os
import tempfile
import threading
import time
import unittest
import wave

from g3xn import audio
from g3xn.sim import VirtualPedal

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
if HAVE_NUMPY:
    import numpy as np

    from g3xn import sound

RATE, BLOCK = 48000, 2400
LOOP_DELAY = 3792           # samples, 79 ms
LEAD = int(0.3 * RATE)
BENQ = "BenQ GW2475H (Intel(R) Display Audio)"
ROCKSMITH = "Line (Rocksmith USB Guitar Adapter)"
NEEDS = "it needs numpy and sounddevice: pip install g3xn[levelmatch]"


def device(name, hostapi, inputs, outputs):
    return {"name": name, "hostapi": hostapi, "max_input_channels": inputs, "max_output_channels": outputs}


class FakeStream:
    """A blocking stream on the fake module. Output column 0 comes back on input channel 0,
    LOOP_DELAY samples later. It takes only (BLOCK, 2) float32 writes and BLOCK-frame reads."""

    def __init__(self, sd, samplerate=None, blocksize=None, device=None, channels=None, dtype=None, **_):
        if sd.fail:
            raise sd.PortAudioError(sd.fail)
        assert (samplerate, blocksize, dtype) == (RATE, BLOCK, "float32"), (samplerate, blocksize, dtype)
        self.sd, self.device = sd, device
        self.inputs = channels[0] if isinstance(channels, (tuple, list)) else channels
        self.line = np.zeros(LOOP_DELAY, "float32")
        self.written = []
        self.active = False
        sd.streams.append(self)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.stop()
        self.close()

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        self.active = False

    def write(self, data):
        assert self.active and data.shape == (BLOCK, 2) and data.dtype == np.float32, (data.shape, data.dtype)
        self.written.append(data.copy())
        self.line = np.concatenate([self.line, data[:, 0]])
        if self.sd.on_write:
            self.sd.on_write(len(self.written))
        return len(self.written) in self.sd.underflows

    def read(self, frames):
        assert self.active and frames == BLOCK, frames
        out = np.zeros((frames, self.inputs), "float32")
        got, self.line = self.line[:frames], self.line[frames:]
        out[:len(got), 0] = got
        self.reads = getattr(self, "reads", 0) + 1
        return out, self.reads in self.sd.overflows


class FakeSd:
    """A stand-in for the sounddevice module: the BenQ on MME and on WASAPI, the Rocksmith on both.
    `hidden` devices show up only after a PortAudio reload (_terminate then _initialize). The
    reload numbers every device again, as PortAudio does, so a number found before it goes stale."""

    class PortAudioError(Exception):
        pass

    def __init__(self, hidden=()):
        self.every = [device("Microsoft Sound Mapper - Output", 0, 0, 2), device(BENQ, 0, 0, 2),
                      device(ROCKSMITH, 0, 1, 0), device(BENQ, 1, 0, 2), device(ROCKSMITH, 1, 1, 0)]
        self.shown = [d for d in self.every if d["name"] not in hidden]
        self.reloads = 0
        self.streams = []
        self.on_write = None
        self.fail = ""
        self.overflows, self.underflows = set(), set()     # the reads and writes (1-based) that lose audio

    def query_hostapis(self, index=None):
        apis = ({"name": "MME"}, {"name": "Windows WASAPI"})
        return apis if index is None else apis[index]

    def query_devices(self, device=None, kind=None):
        return list(self.shown) if device is None else self.shown[device]

    def _terminate(self):
        self.reloads += 1

    def _initialize(self):
        self.shown = list(self.every)

    def Stream(self, **kw):
        return FakeStream(self, **kw)

    def InputStream(self, **kw):
        return FakeStream(self, **kw)


def failing(error):
    def _sd():
        raise error
    return _sd


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
class AudioTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, audio, "_sd", audio._sd)
        self.use(FakeSd())
        self.rng = np.random.default_rng(1)

    def use(self, fake):
        self.sd = fake
        audio._sd = lambda: fake

    def noise(self, samples, db):
        return self.rng.standard_normal(int(samples)) * 10 ** (db / 20)

    def folder(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return tmp.name

    def gain_db(self, sent, rec, lead=LEAD):
        """(delay after the lead in samples, level of the return against `sent` in dB)."""
        delay = sound.align(sent, rec, max_lag_s=1.0)
        back = rec[delay:delay + len(sent)]
        return delay - lead, sound.rms_db(back) - sound.rms_db(sent)

    def feed(self, gate, blocks):
        """Feed blocks until the gate says done. The states it went through, in order, without repeats."""
        states = []
        for block in blocks:
            state = gate.feed(block)
            if not states or states[-1] != state:
                states.append(state)
            if state == "done":
                break
        return states

    # --- WAV files ---

    def test_wav_round_trip_24_bit(self):
        path = os.path.join(self.folder(), "di", "sine.wav")
        x = 0.5 * np.sin(2 * np.pi * 440 * np.arange(RATE) / RATE)
        audio.write_wav(path, x)
        with wave.open(path, "rb") as w:
            self.assertEqual((w.getnchannels(), w.getframerate(), w.getsampwidth()), (1, RATE, 3))
        back = audio.read_wav(path)
        self.assertEqual(len(back), RATE)
        self.assertLessEqual(float(np.max(np.abs(back - x))), 1 / 8388607)

    def test_wav_clips_at_full_scale(self):
        path = os.path.join(self.folder(), "hot.wav")
        audio.write_wav(path, np.array([1.5, -1.5, 0.25]))
        back = audio.read_wav(path)
        self.assertAlmostEqual(float(back[0]), 1.0, places=6)
        self.assertAlmostEqual(float(back[1]), -1.0, places=6)
        self.assertAlmostEqual(float(back[2]), 0.25, places=6)

    def test_read_wav_refuses_other_formats(self):
        path = os.path.join(self.folder(), "cd.wav")
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(bytes(200))
        with self.assertRaises(ValueError) as cm:
            audio.read_wav(path)
        self.assertTrue(str(cm.exception).endswith("is not a mono 48 kHz 24-bit WAV"), str(cm.exception))

    # --- the take gate ---

    def test_gate_waits_records_and_stops_on_quiet(self):
        gate = audio.TakeGate(min_seconds=1, quiet_seconds=0.5)
        blocks = [self.noise(BLOCK, -80) for _ in range(30)] + [self.noise(BLOCK, -20) for _ in range(40)]
        blocks += [self.noise(BLOCK, -80) for _ in range(40)]
        self.assertEqual(self.feed(gate, blocks), ["waiting", "recording", "done"])

    def test_gate_keeps_one_second_before(self):
        gate = audio.TakeGate(min_seconds=1, quiet_seconds=2)
        quiet, loud, after = ([self.noise(BLOCK, -80) for _ in range(40)], [self.noise(BLOCK, -20) for _ in range(40)],
                              [self.noise(BLOCK, -80) for _ in range(60)])
        loud[3][10] = loud[3][11] = loud[20][5] = 1.0
        loud[30][7] = -0.9995
        stream = np.concatenate(quiet + loud + after)
        self.assertEqual(self.feed(gate, quiet + loud + after)[-1], "done")
        take = gate.take()
        self.assertEqual(gate.started, 20 * BLOCK)
        self.assertEqual(len(take), (20 + 40 + 20) * BLOCK)
        self.assertTrue(np.allclose(take, stream[gate.started:gate.started + len(take)]))
        self.assertEqual(gate.clipped, 4)

    def test_gate_stops_at_max(self):
        gate = audio.TakeGate(min_seconds=1, quiet_seconds=0.5, max_seconds=2)
        self.assertEqual(self.feed(gate, (self.noise(BLOCK, -20) for _ in range(200))), ["recording", "done"])
        self.assertEqual(len(gate.take()), 2 * RATE)

    # --- devices ---

    def test_soundcard_finds_devices_by_name_on_wasapi(self):
        self.assertEqual(audio.find_device("BenQ", "output"), 3)
        self.assertEqual(audio.find_device("Rocksmith", "input"), 4)
        self.assertEqual(audio.devices(), {"outputs": [BENQ], "inputs": [ROCKSMITH], "problem": ""})

    def test_soundcard_plays_left_channel_only(self):
        sig = self.noise(5000, -20)
        both = audio.left_only(sig)
        self.assertEqual(both.shape, (5000, 2))
        self.assertTrue(np.allclose(both[:, 0], sig, atol=1e-7))
        self.assertFalse(np.any(both[:, 1]))

    def test_soundcard_unknown_device_is_a_value_error(self):
        with self.assertRaises(ValueError) as cm:
            audio.find_device("Nope", "input")
        self.assertEqual(str(cm.exception), "there's no WASAPI input called 'Nope': plug it in or pick another")

    def test_find_device_reloads_the_list_once(self):
        self.use(FakeSd(hidden=[BENQ]))
        self.assertEqual([d["name"] for d in self.sd.query_devices()], ["Microsoft Sound Mapper - Output", ROCKSMITH,
                                                                         ROCKSMITH])
        self.assertEqual(audio.find_device("BenQ", "output"), 3)
        self.assertEqual(self.sd.reloads, 1)
        # the Rocksmith replugged: the reload for it moves the BenQ's number too
        self.use(FakeSd(hidden=[ROCKSMITH]))
        audio.SoundCard("BenQ", "Rocksmith").playrec(self.noise(RATE, -20))
        self.assertEqual(self.sd.reloads, 1)
        self.assertEqual(self.sd.streams[0].device, (4, 3))

    def test_devices_without_portaudio_names_the_extra(self):
        audio._sd = failing(OSError("PortAudio library not found"))
        self.assertEqual(audio.devices(), {"outputs": [], "inputs": [], "problem": NEEDS})

    def test_installed_needs_numpy_and_sounddevice(self):
        self.assertTrue(audio.installed())
        audio._sd = failing(ImportError("No module named 'sounddevice'"))
        self.assertFalse(audio.installed())
        audio._sd = failing(OSError("PortAudio library not found"))
        self.assertFalse(audio.installed())

    # --- SimLoop: a loop through the virtual pedal ---

    def test_simloop_applies_process_and_delay(self):
        loop = audio.SimLoop(VirtualPedal(), process=lambda x, patch: x * 2, speed=50, delay_ms=79)
        sig = self.noise(RATE, -20)
        delay, gain = self.gain_db(sig, loop.playrec(sig))
        self.assertAlmostEqual(delay, LOOP_DELAY, delta=1)
        self.assertAlmostEqual(gain, 6.02, delta=0.05)

    def test_simloop_refuses_hot_playback(self):
        loop = audio.SimLoop(VirtualPedal(), speed=50)
        sig = self.noise(RATE, -20)
        sig[100] = 1.0
        with self.assertRaises(ValueError) as cm:
            loop.playrec(sig)
        self.assertTrue(str(cm.exception).startswith("the playback peaks at"), str(cm.exception))

    def test_simloop_position_and_stop(self):
        speed = 5
        loop = audio.SimLoop(VirtualPedal(), speed=speed)
        self.assertIsNone(loop.position())
        stop, out = threading.Event(), {}
        sig = self.noise(20 * RATE, -20)
        worker = threading.Thread(target=lambda: out.update(rec=loop.playrec(sig, stop=stop)))
        worker.start()
        seen, deadline = [], time.monotonic() + 20
        while len(seen) < 2 and time.monotonic() < deadline:
            at = loop.position()
            if at is not None and (not seen or at >= seen[0][1] + 0.5):
                seen.append((time.monotonic(), at))
            time.sleep(0.005)
        stop.set()
        worker.join(20)
        self.assertEqual(len(seen), 2, seen)
        (t0, p0), (t1, p1) = seen
        self.assertTrue(speed / 4 < (p1 - p0) / (t1 - t0) < speed * 3, seen)   # loose: this PC can be busy
        self.assertLess(len(out["rec"]), len(sig))
        self.assertIsNone(loop.position())

    def test_simloop_record_plays_the_guitar_through_the_patch(self):
        vp = VirtualPedal()
        vp.buffer.volume = 50
        guitar = self.noise(RATE, -20)
        loop = audio.SimLoop(vp, process=lambda x, patch: x * patch.volume / 100, guitar=guitar, speed=50)
        got = []

        def on_block(block, stamp):
            got.append((block, stamp))
            return len(got) < 30
        loop.record(on_block)
        self.assertEqual(len(got), 30)
        self.assertTrue(all(len(block) == BLOCK for block, _ in got))
        self.assertTrue(all(a[1] <= b[1] for a, b in zip(got, got[1:])))
        rec = np.concatenate([block for block, _ in got])
        self.assertTrue(np.allclose(rec[:len(guitar)], guitar * 0.5, atol=1e-3))
        self.assertLess(sound.rms_db(rec[len(guitar):]), -70)

    def test_simloop_split_rig_uses_the_hiz_channel(self):
        vp = VirtualPedal()
        vp.buffer.volume = 0
        guitar = self.noise(RATE, -20)
        loop = audio.SimLoop(vp, guitar=guitar, hiz=lambda x: x * 2, speed=50)
        got = []
        loop.record(lambda block, stamp: got.append(block) or len(got) < 20)
        self.assertAlmostEqual(sound.rms_db(np.concatenate(got)) - sound.rms_db(guitar), 6.02, delta=0.05)
        sig = self.noise(RATE, -20)
        self.assertEqual(loop.aux, "pedal")
        self.assertLess(sound.rms_db(loop.playrec(sig)), -70)          # the pedal at patch volume 0
        loop.aux = "hiz"
        self.assertAlmostEqual(self.gain_db(sig, loop.playrec(sig))[1], 6.02, delta=0.05)

    # --- SoundCard on the fake module ---

    def test_soundcard_playrec_returns_the_delayed_signal(self):
        card = audio.SoundCard("BenQ", "Rocksmith")
        sig = self.noise(RATE, -20)
        delay, gain = self.gain_db(sig, card.playrec(sig))
        self.assertAlmostEqual(delay, LOOP_DELAY, delta=1)
        self.assertAlmostEqual(gain, 0.0, delta=0.05)
        self.assertEqual(self.sd.streams[0].device, (4, 3))

    def test_soundcard_counts_lost_blocks(self):
        # The duplex stream spans two sound cards with their own clocks. A lost block leaves a step in the take.
        card = audio.SoundCard("BenQ", "Rocksmith")
        self.assertEqual(card.dropped, 0)
        card.playrec(self.noise(RATE, -20))
        self.assertEqual(card.dropped, 0)
        self.sd.overflows, self.sd.underflows = {3, 9}, {5}
        card.playrec(self.noise(RATE, -20))
        self.assertEqual(card.dropped, 3)
        self.sd.overflows, self.sd.underflows = set(), set()
        card.playrec(self.noise(RATE, -20))
        self.assertEqual(card.dropped, 0)                       # each playrec counts its own

    def test_soundcard_writes_nothing_on_the_right(self):
        audio.SoundCard("BenQ", "Rocksmith").playrec(self.noise(RATE, -20))
        written = self.sd.streams[0].written
        self.assertEqual(len(written), -(-(LEAD + RATE + RATE) // BLOCK))
        self.assertFalse(any(np.any(block[:, 1]) for block in written))

    def test_soundcard_position_counts_blocks(self):
        card = audio.SoundCard("BenQ", "Rocksmith")
        self.assertIsNone(card.position())
        seen = []
        self.sd.on_write = lambda n: seen.append(card.position())
        card.playrec(self.noise(RATE, -20))
        self.assertGreater(len(seen), 20)
        self.assertTrue(np.allclose(np.diff(seen), BLOCK / RATE), seen[:5])
        self.assertIsNone(card.position())
        during = []

        def on_block(block, stamp):
            during.append(card.position())
            return len(during) < 10
        card.record(on_block)
        self.assertTrue(np.allclose(during, np.arange(1, 11) * BLOCK / RATE), during)
        self.assertIsNone(card.position())

    def test_soundcard_stop_ends_within_one_block(self):
        card = audio.SoundCard("BenQ", "Rocksmith")
        stop = threading.Event()
        self.sd.on_write = lambda n: n == 5 and stop.set()
        rec = card.playrec(self.noise(4 * RATE, -20), stop=stop)
        self.assertLessEqual(len(self.sd.streams[0].written), 6)
        self.assertLessEqual(len(rec), 6 * BLOCK)

    def test_soundcard_portaudio_error_is_plain_words(self):
        card = audio.SoundCard("BenQ", "Rocksmith")
        self.sd.fail = "Error opening Stream: Device unavailable [PaErrorCode -9985]"
        with self.assertRaises(ValueError) as cm:
            card.playrec(self.noise(RATE, -20))
        text = str(cm.exception)
        for words in ("Device unavailable", "BenQ", "Rocksmith"):
            self.assertIn(words, text)


if __name__ == "__main__":
    unittest.main()
