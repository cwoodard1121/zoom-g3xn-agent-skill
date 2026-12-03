"""Sound in and out for level match: 24-bit WAV files, WASAPI devices by name, playing a DI
through the pedal while recording what comes back, and the gate that cuts a take.

    SoundCard("BenQ", "Rocksmith")   the real loop: the left channel of one WASAPI device out,
                                     the first channel of another in, 48 kHz, 50 ms blocks
    SimLoop(virtual_pedal)           the same four methods with no sound card, for tests and --sim

    loop.playrec(signal, lead=0.3, tail=1.0, stop=None)   the recording, as long as the padded signal
    loop.record(on_block, stop=None)  on_block(block, time.perf_counter()) per block, until it returns false
    loop.position()                   seconds into the playback or the recording, None when idle
    loop.close()                      stops it within one block

Devices are found by part of their name on the "Windows WASAPI" host API, never by number,
because the numbers change when a device is replugged. numpy and sounddevice come with the
`levelmatch` extra. This module imports neither until a function needs it, so the daemon loads
without them. Tests replace `_sd` with a fake module, so no test opens a device.
"""
import collections
import contextlib
import os
import threading
import time
import wave

RATE, BLOCK = 48000, 2400
WASAPI = "Windows WASAPI"
NEEDS = "it needs numpy and sounddevice: pip install g3xn[levelmatch]"
FULL_SCALE = 8388607    # a 24-bit sample at 1.0
CLIP = 0.999            # a recorded sample at or over this is clipped
HOT = 0.99              # the highest playback peak
TOO_HOT = "the playback peaks at %.1f dBFS and clips: lower the playback gain"
TRAIL_SECONDS = 1.0     # quiet kept after the last loud block of a take
COMPRESSORS = ("Comp", "OptComp", "RackComp", "GrayComp", "LMT-76")

_lock = threading.Lock()
_streams = 0            # streams open now: PortAudio cannot reload its device list under them


def _sd():
    """The sounddevice module. ImportError when it is not installed, OSError when its PortAudio
    library does not load."""
    import sounddevice
    return sounddevice


def _np():
    import numpy
    return numpy


def installed():
    """True when numpy and sounddevice both load."""
    try:
        _np()
        _sd()
    except (ImportError, OSError):
        return False
    return True


def write_wav(path, x):
    """Write mono samples as a 48 kHz 24-bit WAV, clipped to full scale, making the folder."""
    np = _np()
    pcm = np.round(np.clip(np.asarray(x, "float64"), -1.0, 1.0) * FULL_SCALE).astype("<i4")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(3)
        w.setframerate(RATE)
        w.writeframes(pcm.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())


def read_wav(path):
    """The samples of a mono 48 kHz 24-bit WAV, as float32."""
    np = _np()
    try:
        with wave.open(path, "rb") as w:
            shape = (w.getnchannels(), w.getframerate(), w.getsampwidth())
            raw = w.readframes(w.getnframes())
    except wave.Error:                          # not a WAV the wave module reads
        shape = None
    if shape != (1, RATE, 3):
        raise ValueError("%s is not a mono 48 kHz 24-bit WAV" % os.path.basename(path))
    wide = np.zeros((len(raw) // 3, 4), np.uint8)
    wide[:, 1:] = np.frombuffer(raw, np.uint8).reshape(-1, 3)   # the top three bytes of an int32 keep the sign
    return (wide.view("<i4")[:, 0] / (256.0 * FULL_SCALE)).astype("float32")


def devices():
    """The WASAPI device names: {"outputs", "inputs", "problem"}."""
    try:
        sd = _sd()
    except (ImportError, OSError):
        return {"outputs": [], "inputs": [], "problem": NEEDS}
    with _lock:
        found = [d for _, d in _wasapi(sd)]
    return {"outputs": sorted({d["name"] for d in found if d["max_output_channels"] > 0}),
            "inputs": sorted({d["name"] for d in found if d["max_input_channels"] > 0}), "problem": ""}


def find_device(name, kind):
    """The index of the first WASAPI device whose name holds `name` (any case) and that has
    `kind` channels ("output" or "input"). When none does and no stream is open, PortAudio reloads
    its device list once, because a replugged device shows up only then."""
    return _find((name, kind))[0][0]


def left_only(sig):
    """Two float32 columns: sig on the left, silence on the right. A stereo plug in the mono pedal
    jack shorts the right channel, so a silent right channel is harmless."""
    np = _np()
    both = np.zeros((len(sig), 2), "float32")
    both[:, 0] = sig
    return both


def patch_sound(block, patch):
    """What SimLoop's pedal does to a block: patch volume sets the gain, 10 ** ((volume - 100) / 40),
    and patch volume 0 is silent. An enabled compressor squashes 2:1 above -30 dBFS."""
    np = _np()
    gain = 10 ** ((patch.volume - 100) / 40) if patch.volume else 0.0
    if any(c.enabled and c.name in COMPRESSORS for c in patch.chain):
        level = 20 * np.log10(max(float(np.sqrt(np.mean(np.square(block)))), 1e-12))
        if level > -30:
            gain *= 10 ** (-(level + 30) / 2 / 20)
    return np.asarray(block, "float64") * gain


def strum(seconds=6.0, every=0.5):
    """SimLoop's guitar: decaying noise bursts every `every` seconds for `seconds`."""
    np = _np()
    rng = np.random.default_rng(2)
    n = int(every * RATE)
    decay = np.exp(-np.arange(n) / (0.15 * RATE))
    return np.concatenate([rng.standard_normal(n) * decay * rng.uniform(0.05, 0.15)
                           for _ in range(int(seconds / every))])


class TakeGate:
    """Cuts one take out of a stream of 50 ms blocks. It waits for a block whose RMS passes
    gate_db, keeps preroll_s before that block, and stops after quiet_seconds of quiet once
    min_seconds are kept, or at max_seconds. It gives up after give_up_s of waiting.

    started: where the take starts in the stream, in samples (None until playing starts).
    seconds: kept so far. clipped: samples of the take at or over 0.999."""

    def __init__(self, gate_db=-60.0, preroll_s=1.0, min_seconds=20, quiet_seconds=10, max_seconds=240,
                 give_up_s=900):
        self.gate = 10 ** (gate_db / 20)
        self.min, self.quiet, self.max, self.give_up = (int(s * RATE) for s in
                                                        (min_seconds, quiet_seconds, max_seconds, give_up_s))
        self.state = "waiting"
        self.started = None
        self.fed = 0                            # samples fed so far
        self._before = collections.deque(maxlen=round(preroll_s * RATE / BLOCK))
        self._kept, self._clips = [], []        # blocks kept, and the clipped samples in each
        self._kept_n = 0
        self._loud_end = 0                      # blocks kept up to the last loud one
        self._quiet_n = 0                       # samples of quiet since the last loud block

    @property
    def seconds(self):
        return self._kept_n / RATE

    @property
    def clipped(self):
        return sum(self._clips[:self._end()])

    def feed(self, block):
        """Take the stream's next block. The state after it: "waiting", "recording" or "done"."""
        if self.state == "done":
            return self.state
        np = _np()
        block = np.asarray(block, "float32")
        at, self.fed = self.fed, self.fed + len(block)
        loud = np.sqrt(np.mean(np.square(block, dtype="float64"))) > self.gate
        if self.state == "waiting":
            if not loud:
                self._before.append(block)
                if self.fed >= self.give_up:
                    self.state = "done"
                return self.state
            self.state = "recording"
            self.started = at - sum(len(b) for b in self._before)
            for before in self._before:
                self._keep(before)
        self._keep(block)
        if loud:
            self._loud_end, self._quiet_n = len(self._kept), 0
        else:
            self._quiet_n += len(block)
        if self._kept_n >= self.max or (self._kept_n >= self.min and self._quiet_n >= self.quiet):
            self.state = "done"
        return self.state

    def take(self):
        """The kept samples, with the trailing quiet cut to 1 s. Empty when playing never started."""
        np = _np()
        return np.concatenate(self._kept[:self._end()]) if self._kept else np.zeros(0, "float32")

    def _keep(self, block):
        np = _np()
        self._kept.append(block)
        self._clips.append(int(np.count_nonzero(np.abs(block) >= CLIP)))
        self._kept_n += len(block)

    def _end(self):
        """How many kept blocks the take holds: up to the last loud one, then TRAIL_SECONDS more."""
        return self._loud_end + round(TRAIL_SECONDS * RATE / BLOCK)


class _Loop:
    """What SoundCard and SimLoop share: the position and close()."""

    def __init__(self):
        self._at = None                         # samples sent (playrec) or recorded (record), None when idle
        self._closed = threading.Event()
        self.dropped = 0                        # blocks the last playrec lost to an overflow or an underflow

    def position(self):
        """Seconds of the padded signal sent so far during playrec, lead included. Seconds since
        the stream started during record. None when idle."""
        at = self._at
        return None if at is None else at / RATE

    def close(self):
        """Stop any playback or recording within one block. The loop stays stopped."""
        self._closed.set()

    def _stopped(self, stop):
        return self._closed.is_set() or (stop is not None and stop.is_set())


class SoundCard(_Loop):
    """The real loop through the pedal: the left channel of the `output` WASAPI device out, the
    first channel of the `input` one in. Both are found when it is made, so a missing device is
    a ValueError before a job starts."""

    def __init__(self, output, input):
        super().__init__()
        self.names = (output, input)
        (self.output, _), (self.input, found) = _find((output, "output"), (input, "input"))
        self.channels = found["max_input_channels"]

    def playrec(self, signal, lead=0.3, tail=1.0, stop=None):
        """Play signal with lead and tail seconds of silence round it, and record what comes back.
        ValueError when the signal peaks over 0.99. dropped then counts the blocks the stream lost."""
        np = _np()
        out = left_only(_padded(signal, lead, tail))
        rec, self.dropped = [], 0
        with self._open("Stream", device=(self.input, self.output), channels=(self.channels, 2)) as stream:
            for at in range(0, len(out), BLOCK):
                if self._stopped(stop):
                    break
                self._at = at
                block = out[at:at + BLOCK]
                underflow = stream.write(np.pad(block, ((0, BLOCK - len(block)), (0, 0))))
                data, overflow = stream.read(BLOCK)
                self.dropped += bool(underflow) + bool(overflow)    # the two cards' clocks ran out of slack
                rec.append(data[:, 0].copy())
        return np.concatenate(rec)[:len(out)] if rec else np.zeros(0, "float32")

    def record(self, on_block, stop=None):
        """Record the input: on_block(block, time.perf_counter()) for each block, until it returns
        a false value or stop is set."""
        with self._open("InputStream", device=self.input, channels=self.channels) as stream:
            self._at = 0
            while not self._stopped(stop):
                data, _ = stream.read(BLOCK)
                self._at += BLOCK
                if not on_block(data[:, 0].copy(), time.perf_counter()):
                    break

    @contextlib.contextmanager
    def _open(self, kind, **kw):
        """A started stream of sounddevice's `kind`. A PortAudio failure becomes a ValueError in plain words."""
        global _streams
        sd = _portaudio()
        with _lock:
            _streams += 1
        try:
            with getattr(sd, kind)(samplerate=RATE, blocksize=BLOCK, dtype="float32", **kw) as stream:
                yield stream
        except sd.PortAudioError as err:
            raise ValueError("the sound devices stopped (%s): check that %s and %s are plugged in and no other "
                             "app holds them" % ((err,) + self.names)) from None
        finally:
            self._at = None
            with _lock:
                _streams -= 1


class SimLoop(_Loop):
    """A loop through the virtual pedal with no sound card, for tests and --sim. It is for screens
    and tests, not for numbers.

    Each block goes through process(block, patch), where patch is the virtual pedal's edit buffer
    at that moment (default: patch_sound). It comes back delay_ms later with noise at noise_db,
    and position() moves at `speed` times real time.

    hiz None is the swap rig: record() plays `guitar` (default: strum()) through the pedal. A hiz
    function (x -> x) is the split rig: record() hands back hiz(guitar), because the guitar sits in
    the Hi-Z channel. playrec() then goes through the pedal while aux is "pedal", and through hiz
    alone while aux is "hiz" (the aux moved into the Hi-Z channel). aux is a plain attribute."""

    def __init__(self, device, process=None, guitar=None, speed=1.0, delay_ms=79.0, noise_db=-82.0, hiz=None,
                 aux="pedal"):
        super().__init__()
        np = _np()
        self.device = device
        self.process = process or patch_sound
        self.guitar = strum() if guitar is None else np.asarray(guitar, "float64")
        self.speed = speed
        self.delay = int(round(delay_ms * RATE / 1000))
        self.noise = 10 ** (noise_db / 20)
        self.hiz, self.aux = hiz, aux
        self._rng = np.random.default_rng(1)

    def playrec(self, signal, lead=0.3, tail=1.0, stop=None):
        """As SoundCard.playrec, through the virtual pedal (or the Hi-Z channel)."""
        np = _np()
        sent = _padded(signal, lead, tail)
        line, back = np.zeros(self.delay), []
        began = time.perf_counter()
        try:
            for at in range(0, len(sent), BLOCK):
                if self._stopped(stop):
                    break
                self._at = at
                block = sent[at:at + BLOCK]
                line = np.concatenate([line, self.hiz(block) if self.hiz and self.aux == "hiz"
                                       else self.process(block, self._patch())])
                back.append(line[:len(block)])
                line = line[len(block):]
                self._pace(at + BLOCK, began)
        finally:
            self._at = None
        return self._noisy(np.concatenate(back) if back else np.zeros(0))

    def record(self, on_block, stop=None):
        """As SoundCard.record: the guitar through the pedal (swap) or the Hi-Z channel (split),
        then silence."""
        np = _np()
        began, at = time.perf_counter(), 0
        try:
            while not self._stopped(stop):
                dry = self.guitar[at:at + BLOCK]
                dry = np.pad(dry, (0, BLOCK - len(dry)))
                at += BLOCK
                block = self._noisy(self.hiz(dry) if self.hiz else self.process(dry, self._patch()))
                self._pace(at, began)
                self._at = at
                if not on_block(block, time.perf_counter()):
                    break
        finally:
            self._at = None

    def _patch(self):
        return self.device.buffer.copy()

    def _noisy(self, x):
        return (x + self._rng.standard_normal(len(x)) * self.noise).astype("float32")

    def _pace(self, at, began):
        """Wait until `at` samples are due at `speed` times real time."""
        wait = at / RATE / self.speed - (time.perf_counter() - began)
        if wait > 0:
            time.sleep(wait)


def _portaudio():
    """sounddevice, or a ValueError in plain words when it does not load."""
    try:
        return _sd()
    except (ImportError, OSError):
        raise ValueError("level match has no sound here: " + NEEDS) from None


def _wasapi(sd):
    """[(index, device)] on the WASAPI host API."""
    apis = sd.query_hostapis()
    return [(i, d) for i, d in enumerate(sd.query_devices()) if apis[d["hostapi"]]["name"] == WASAPI]


def _find(*wanted):
    """[(index, device)] for each (name, kind) wanted, all from one device list: a reload for one
    device numbers every device again (see find_device)."""
    sd = _portaudio()
    with _lock:
        found = [_first(sd, name, kind) for name, kind in wanted]
        if None in found and not _streams:
            sd._terminate()
            sd._initialize()
            found = [_first(sd, name, kind) for name, kind in wanted]
    for (name, kind), hit in zip(wanted, found):
        if hit is None:
            raise ValueError("there's no WASAPI %s called %r: plug it in or pick another" % (kind, name))
    return found


def _first(sd, name, kind):
    for i, d in _wasapi(sd):
        if name.lower() in d["name"].lower() and d["max_%s_channels" % kind] > 0:
            return i, d
    return None


def _padded(signal, lead, tail):
    """signal with lead and tail seconds of silence, as float32. ValueError when it peaks over HOT."""
    np = _np()
    signal = np.asarray(signal, "float64")
    peak = float(np.max(np.abs(signal))) if len(signal) else 0.0
    if peak > HOT:
        raise ValueError(TOO_HOT % (20 * np.log10(peak)))
    return np.concatenate([np.zeros(int(lead * RATE)), signal, np.zeros(int(tail * RATE))]).astype("float32")
