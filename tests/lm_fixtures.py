"""Shared pieces for the level match tests: a backup folder, a gig, synthetic DIs, the UTB pedal,
a pedal sound for SimLoop, a started pedal worker and a fake sounddevice module. numpy and the daemon load inside the
functions that need them, so a test file that imports this module still loads, and skips,
without them."""
import os
import tempfile
import time
import types

from g3xn import Patch, Pedal, audio
from g3xn.sim import VirtualPedal

RATE = 48000
UTB = {"name": "utb", "volume": 109,
       "chain": [{"effect": "Comp"}, {"effect": "MS 1959"}, {"effect": "AnalogCho", "on": False}]}
AYGBMG = {"name": "AYGBMG", "volume": 106,
          "chain": [{"effect": "Comp", "on": False}, {"effect": "MS 1959"}, {"effect": "AnalogCho", "on": False}]}
BACKUP = {50: {"name": "DEMO", "chain": [{"effect": "TS Drive"}]},
          106: {"name": "cant stop", "chain": [{"effect": "TS Drive"}, {"effect": "MS 1959"}]},
          107: AYGBMG,
          120: {"name": "OTHER", "chain": [{"effect": "FD TWNR"}]}}
GIG = {"name": "HALOWEEN",
       "patches": [{"song": "Are You Gonna Be My Girl", "artist": "Jet", "from_slot": 107, "slot": 107},
                   {"song": "Can't Stop", "slot": 106},
                   {"song": "Ghost", "from_slot": 130}]}          # slot 130 is Empty


def temp_folder(test):
    """A temporary folder that goes away when the test (or, given a class, the class) ends."""
    tmp = tempfile.TemporaryDirectory()
    (test.addClassCleanup if isinstance(test, type) else test.addCleanup)(tmp.cleanup)
    return tmp.name


def utb():
    """UTB, the reference: its MS 1959's hidden ninth knob value is 1, which tone JSON loses."""
    p = Patch.from_dict(UTB)
    p.effect("MS 1959").slot.knobs[8] = 1
    return p


def backup_folder(test):
    """A backup of 150 NNN_NAME.zptc files: DEMO in 50, UTB in 94, cant stop in 106, AYGBMG in
    107 and OTHER in 120. Every other slot is Empty. It goes away with the test or class."""
    folder = temp_folder(test)
    for n in range(1, 151):
        p = utb() if n == 94 else Patch.from_dict(BACKUP[n]) if n in BACKUP else Patch.blank("Empty")
        p.save(os.path.join(folder, "%03d_%s.zptc" % (n, p.name)))
    return folder


def utb_pedal():
    """A virtual G3Xn with UTB in slot 1, sitting on slot 1."""
    return VirtualPedal({1: utb()}, current=1)


def synthetic_di(seconds):
    """A dry guitar stand-in: noise in 100 ms blocks at levels from -40 to -10 dBFS, scaled so
    its peak stays under -6 dBFS."""
    import numpy as np
    rng = np.random.default_rng(3)
    levels = rng.uniform(-40, -10, int(seconds * 10))
    x = np.concatenate([rng.uniform(-1, 1, RATE // 10) * np.sqrt(3) * 10 ** (level / 20) for level in levels])
    return x * min(1.0, 0.5 / np.max(np.abs(x)))


def volume_gain(x, patch):
    """The engine tests' pedal for SimLoop: patch volume sets the gain, 10 ** ((volume - 100) / 20), so
    volume 106 reads +6 dB and volume 0 is silent. With Comp on it squashes 2:1 above -50 dBFS, on
    each block SimLoop hands it. With AnalogCho on it doubles the level."""
    import numpy as np
    on = {c.name for c in patch.chain if c.enabled}
    y = np.asarray(x, "float64") * 10 ** ((patch.volume - 100) / 20)
    if "Comp" in on:
        level = 20 * np.log10(max(float(np.sqrt(np.mean(np.square(y)))), 1e-12))
        if level > -50:
            y = y * 10 ** (-(level + 50) / 2 / 20)
    return y * 2 if "AnalogCho" in on else y


def started_worker(vp):
    """A started PedalWorker on the virtual pedal `vp`, once it is connected and has read every
    slot's name. The caller stops it with worker.stop()."""
    from g3xn.daemon import PedalWorker
    worker = PedalWorker(lambda: Pedal(device=vp), lambda event: None)
    worker.start()
    deadline = time.time() + 10
    while time.time() < deadline:
        if worker.connection == "connected" and len(worker.names) == vp.patch_count and worker.doing is None:
            return worker
        time.sleep(0.02)
    worker.stop()
    raise RuntimeError("the pedal worker did not connect to the virtual pedal")


def fake_sd():
    """A stand-in for the sounddevice module with no devices."""
    class PortAudioError(Exception):
        pass
    apis = ({"name": "Windows WASAPI"},)
    return types.SimpleNamespace(PortAudioError=PortAudioError,
                                 query_hostapis=lambda index=None: apis if index is None else apis[index],
                                 query_devices=lambda device=None, kind=None: [],
                                 _terminate=lambda: None, _initialize=lambda: None)


def use_fake_sd(test):
    """Put fake_sd() in audio._sd until the test (or, given a class, the class) ends, so
    installed() reads true and no test loads PortAudio. Returns the fake."""
    fake, real = fake_sd(), audio._sd
    audio._sd = lambda: fake
    cleanup = test.addClassCleanup if isinstance(test, type) else test.addCleanup
    cleanup(setattr, audio, "_sd", real)
    return fake
