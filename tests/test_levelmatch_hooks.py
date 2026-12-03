"""Level match's hooks on the pedal side, on the virtual pedal: an effect footswitch, watchers that
run between worker jobs, write_patch and effect_in."""
import pin_mode  # noqa: F401  (G3Xn mode for these tests)
import os
import time
import unittest

import lm_fixtures
from g3xn import Patch, Pedal, PedalError, service
from g3xn.sim import VirtualPedal

try:
    from g3xn import daemon
except ImportError:                       # the app extra isn't installed
    daemon = None

FULL = ("slot 5 holds 'MINE'. Ask the user before replacing it, then call again with replace=true "
        "(or pick an Empty slot).")


def chorus_and_amp():
    """Chorus (off) into MS 1959, with the amp's hidden ninth knob value at 1, as on UTB.
    Tone JSON loses that value."""
    p = Patch.from_dict({"name": "UTB", "chain": [{"effect": "AnalogCho", "on": False}, {"effect": "MS 1959"}]})
    p.effect("MS 1959").slot.knobs[8] = 1
    return p


class HooksTest(unittest.TestCase):
    def setUp(self):
        mine = Patch.from_dict({"name": "MINE", "chain": [{"effect": "Comp"}]})
        self.vp = VirtualPedal({1: chorus_and_amp(), 5: mine}, current=1)
        self.pedal = Pedal(device=self.vp).open()
        self.addCleanup(self.pedal.close)
        self.pedal.events()

    def test_press_flips_an_effect_like_a_footswitch(self):
        self.vp.press(0)
        self.assertTrue(self.vp.buffer.slots[0].enabled)
        self.assertTrue(Patch.decode(self.vp.slots[1]).slots[0].enabled)        # autosave kept it
        self.assertEqual(self.pedal.events(), [])                                # the pedal said nothing
        self.vp.press(0)
        self.assertFalse(self.vp.buffer.slots[0].enabled)

    def test_press_with_echo_sends_the_edit_echo(self):
        self.vp.press(0, echo=True)
        self.assertEqual(self.pedal.events(), [{"type": "edit", "target": 0, "param": 0, "value": 1}])

    def test_write_patch_keeps_hidden_knobs(self):
        self.assertEqual(service.write_patch(self.pedal, chorus_and_amp(), 7), {"written": "UTB", "slot": 7})
        self.assertEqual(self.pedal.read(7).effect("MS 1959").slot.knobs[8], 1)

    def test_write_patch_refuses_a_full_slot_without_replace(self):
        with self.assertRaises(PedalError) as ctx:
            service.write_patch(self.pedal, chorus_and_amp(), 5)
        self.assertEqual(str(ctx.exception), FULL)
        self.assertEqual(self.pedal.read(5).name, "MINE")
        result = service.write_patch(self.pedal, chorus_and_amp(), 5, replace=True)
        self.assertEqual(os.path.dirname(result["kept"]), os.path.join(self.vp.backup_root, "replaced"))
        self.assertEqual(Patch.load(result["kept"]).name, "MINE")
        self.assertEqual(self.pedal.read(5).name, "UTB")

    def test_effect_in_matches_like_stomp(self):
        chain = chorus_and_amp().chain
        self.assertEqual(service.effect_in(chain, "cho").name, "AnalogCho")
        self.assertEqual(service.effect_in(chain, 2).name, "MS 1959")
        with self.assertRaises(ValueError) as ctx:
            service.effect_in(chain, "Delay")
        self.assertEqual(str(ctx.exception), "this patch has no Delay (it has AnalogCho, MS 1959)")


@unittest.skipIf(daemon is None, "pip install g3xn[app] to test the pedal worker")
class WatchTest(unittest.TestCase):
    def setUp(self):
        self.vp = VirtualPedal({1: chorus_and_amp()}, current=1)
        self.worker = lm_fixtures.started_worker(self.vp)
        self.addCleanup(self.worker.stop)

    def wait_for(self, check, seconds=3.0):
        deadline = time.time() + seconds
        while not check() and time.time() < deadline:
            time.sleep(0.01)
        self.assertTrue(check())

    def test_watchers_run_between_jobs(self):
        calls = []
        self.worker.watch(lambda pedal, events: calls.append((pedal, events)))
        time.sleep(1.0)
        self.assertGreaterEqual(len(calls), 5)
        for pedal, events in calls:
            self.assertIs(pedal, self.worker.pedal)
            self.assertIsInstance(events, list)

    def test_a_failing_watcher_is_dropped(self):
        calls = []

        def broken(pedal, events):
            calls.append(events)
            raise RuntimeError("broken")
        self.worker.watch(broken)
        self.wait_for(lambda: calls)
        time.sleep(0.5)
        self.assertEqual(len(calls), 1)
        self.assertNotIn(broken, self.worker.watchers)
        self.assertEqual(self.worker.submit("reading the patch", lambda p: p.current()).result(timeout=5), 1)

    def test_unwatch_stops_calls(self):
        calls = []

        def fn(pedal, events):
            calls.append(events)
        self.worker.watch(fn)
        self.wait_for(lambda: calls)
        self.worker.unwatch(fn)
        time.sleep(0.2)                       # a pass that already started ends
        seen = len(calls)
        time.sleep(0.5)
        self.assertEqual(len(calls), seen)
        self.worker.unwatch(fn)               # a second unwatch is harmless

    def test_a_stomp_job_never_lands_off_the_scratch_slot(self):
        before = self.vp.slots[1]
        with self.assertRaises(PedalError):
            self.worker.submit("stomping", lambda p: p.set_enabled(0, True)).result(timeout=5)
        self.assertEqual(self.vp.slots[1], before)
        self.assertFalse(self.vp.buffer.slots[0].enabled)


if __name__ == "__main__":
    unittest.main()
