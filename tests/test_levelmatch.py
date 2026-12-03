"""The level match engine on the virtual pedal: the walk-through session (queue, plan steps, notes,
decisions, slots and the rig). No test opens a sound device: every class puts a fake sounddevice
module in audio._sd."""
import pin_mode  # noqa: F401  (G3Xn mode for these tests)
import copy
import glob
import importlib.util
import json
import os
import threading
import unittest

import lm_fixtures
from lm_fixtures import GIG
from g3xn import Patch, PedalError, audio
from g3xn.pedal import same_patch_bytes

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
try:
    from g3xn import daemon
except ImportError:                       # the app extra isn't installed
    daemon = None
if HAVE_NUMPY:
    from g3xn.levelmatch import LevelMatch

FRESH_RIG = {"setup": "swap", "output": "BenQ", "input": "Rocksmith", "playback_gain_db": 0.0, "offset_db": 0.0,
             "delay_ms": None, "baseline_slope": None, "calibrated_at": None, "probed_at": None, "hiz_gain_db": None,
             "hiz_at": None, "loop_db": None, "dial_at": None, "checks": []}
ORDER = "save or remove p107 first: slots follow the set order (or send slot)"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def stub_measure(clip, loudness):
    """A stored measure, cut down to what the plan steps and the reference read."""
    metrics = {"loudness_lufs": loudness, "vu_db": loudness - 3, "vu_top_db": loudness + 2, "peak_db": loudness + 12,
               "peak_raw_db": -6.0, "crest_db": 15.0, "clipped": 0, "offset_db": 0.0,
               "vs_di": {"level_db": 0.0, "loudness_lu": 0.0}, "squash": None, "delay_ms": 79.0, "drift_ms": 0.0,
               "null_db": -20.0, "eq_vs_di": []}
    return {"clip": clip, "start_s": 0.0, "seconds": 0.0, "measured_at": 1.0, "take": "", "metrics": metrics,
            "deltas": {"vs_previous": None}, "stomps": [], "spectrum": [], "plots": {"wave": "", "eq": ""},
            "problems": []}


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(daemon is None, "pip install g3xn[app] to test the pedal worker")
class StoreTest(unittest.TestCase):
    def setUp(self):
        lm_fixtures.use_fake_sd(self)
        self.vp = lm_fixtures.utb_pedal()
        self.worker = lm_fixtures.started_worker(self.vp)
        self.addCleanup(self.worker.stop)
        self.folder = lm_fixtures.temp_folder(self)
        self.backup = lm_fixtures.backup_folder(self)
        self.events = []
        self.lm = self.make()

    def make(self, model="g3xn", sound=None, names=None):
        return LevelMatch(self.folder, model, self.worker.submit, self.events.append, sound=sound,
                          names=names or (lambda: dict(self.worker.names)))

    def build(self, gig=GIG, **options):
        return self.lm.build_queue(self.backup, gig, **options)

    def ids(self, state=None):
        return [p["id"] for p in (state or self.lm.state())["queue"]]

    def steps(self, summary):
        return {s["key"]: s["status"] for s in summary["steps"]}

    def stored(self, pid):
        return next(p for p in self.lm.session["queue"] if p["id"] == pid)

    def clip(self, name, marks=(), setup="swap", seconds=1.0):
        """A DI clip in di/ with its .json, as a recording leaves it."""
        audio.write_wav(os.path.join(self.folder, "di", name + ".wav"), lm_fixtures.synthetic_di(seconds))
        info = {"song": "", "marks": list(marks), "recorded_at": 1.0, "seconds": seconds, "peak_db": -6.0,
                "loudness_lufs": -20.0, "offset_db": 0.0, "clipped": 0, "problems": [], "setup": setup,
                "noise_db": -70.0}
        with open(os.path.join(self.folder, "di", name + ".json"), "w") as f:
            json.dump(info, f)

    # --- the queue ---

    def test_queue_order_ref_gig_then_rest(self):
        state = self.build()
        self.assertEqual(self.ids(state), ["ref", "p107", "p106", "p120"])
        ref = state["queue"][0]
        self.assertEqual((ref["origin"], ref["from_slot"], ref["name"]), ("pedal", 1, "utb"))
        p107 = state["queue"][1]
        self.assertEqual((p107["origin"], p107["from_slot"], p107["name"], p107["song"], p107["artist"]),
                         ("backup", 107, "AYGBMG", "Are You Gonna Be My Girl", "Jet"))
        self.assertEqual(state["queue"][3]["song"], "")
        self.assertEqual(state["current"], "ref")
        self.assertEqual(state["source"]["backup"], self.backup)
        for pid in self.ids(state):
            self.assertTrue(os.path.isfile(os.path.join(self.folder, "versions", pid, "v1.zptc")))
        with open(os.path.join(self.folder, "versions", "ref", "v1.zptc"), "rb") as f:
            self.assertTrue(same_patch_bytes(f.read(), self.vp.slots[1]))
        self.assertIn({"type": "levelmatch", "kind": "changed", "patch": None}, self.events)

    def test_queue_skips_reference_source_and_demos(self):
        ids = self.ids(self.build(gig=None))
        self.assertEqual(ids, ["ref", "p106", "p107", "p120"])
        self.assertNotIn("p094", ids)
        self.assertNotIn("p050", ids)
        self.assertEqual(self.lm.state()["source"]["gig"], None)

    def test_queue_reports_skipped_gig_songs(self):
        source = self.build()["source"]
        self.assertEqual(source["skipped"], ["Ghost"])
        self.assertEqual(source["gig_name"], "HALOWEEN")

    def test_queue_refuses_to_drop_work_without_replace(self):
        self.build()
        self.clip("a")
        for part in (("takes", "001"), ("takes", "p107"), ("takes", "calibrate")):
            os.makedirs(os.path.join(self.folder, *part))
        self.build()                                         # no work yet: a rebuild needs no replace
        self.lm.decide("p107", "note", None, "too dark", "app")
        with self.assertRaises(PedalError) as ctx:
            self.build()
        self.assertIn("already has work in it", str(ctx.exception))
        self.build(replace=True)
        olds = glob.glob(os.path.join(self.folder, "old", "*"))
        self.assertEqual(len(olds), 2)
        worked = [old for old in olds if "too dark" in read(os.path.join(old, "session.json"))]
        self.assertEqual(len(worked), 1)
        self.assertTrue(os.path.isdir(os.path.join(worked[0], "versions", "p107")))
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "di", "a.wav")))
        self.assertTrue(os.path.isdir(os.path.join(self.folder, "takes", "001")))
        self.assertFalse(os.path.exists(os.path.join(self.folder, "takes", "p107")))
        self.assertFalse(os.path.exists(os.path.join(self.folder, "takes", "calibrate")))
        self.assertEqual(self.lm.patch("p107")["decisions"], [])

    def test_queue_reads_from_slot_and_joins_a_shared_patch(self):
        gig = copy.deepcopy(GIG)
        gig["patches"].insert(0, {"song": "X", "from_slot": 120, "slot": 140})
        gig["patches"].append({"song": "Seven Nation Army", "from_slot": 107})
        state = self.build(gig)
        self.assertEqual(self.ids(state), ["ref", "p120", "p107", "p106"])
        self.assertEqual(state["queue"][1]["from_slot"], 120)
        self.assertEqual(state["queue"][2]["song"], "Are You Gonna Be My Girl / Seven Nation Army")

    # --- the plan steps ---

    def test_steps_and_status_follow_the_data(self):
        self.build()
        p = copy.deepcopy(self.stored("p107"))
        self.assertEqual(set(self.steps(self.lm._summary(p)).values()), {"todo"})
        self.assertEqual(self.lm._summary(p)["status"], "todo")
        rig = self.lm.session["rig"]
        rig["calibrated_at"] = 1.0
        rig["checks"] = [{"kind": "calibrate", "name": "level", "passed": True, "text": ""},
                         {"kind": "probe", "name": "echo", "passed": False, "text": "an echo"}]
        self.assertEqual(self.steps(self.lm._summary(p))["calibrate"], "done")
        self.clip("a")
        p["clip"] = "a"
        self.assertEqual(self.steps(self.lm._summary(p))["di"], "done")
        self.assertEqual(self.lm._summary(p)["status"], "working")
        p["versions"][0]["measure"] = stub_measure("a", -20.0)
        p["notes"].append({"at": 1.0, "kind": "proposal", "text": "a cranked AC30", "version": None,
                           "source": "claude"})
        p["versions"].append(dict(p["versions"][0], n=2, label="v2", measure=stub_measure("a", -18.0)))
        steps = self.steps(self.lm._summary(p))
        self.assertEqual([steps[k] for k in ("baseline", "propose", "versions", "approve", "save")],
                         ["done", "done", "done", "todo", "todo"])
        p["approved"] = 2
        self.assertEqual(self.steps(self.lm._summary(p))["approve"], "done")
        self.assertEqual(self.lm._summary(p)["status"], "approved")
        p["saved_slot"], p["saved_version"] = 2, 2
        self.assertEqual(self.steps(self.lm._summary(p))["save"], "done")
        self.assertEqual(self.lm._summary(p)["status"], "saved")
        rig["checks"][0]["passed"] = False
        self.assertEqual(self.steps(self.lm._summary(p))["calibrate"], "todo")

        fresh = copy.deepcopy(self.stored("p106"))
        fresh["decisions"].append({"at": 1.0, "decision": "remove", "version": None, "text": "", "source": "app"})
        summary = self.lm._summary(fresh)
        self.assertEqual(summary["status"], "removed")
        self.assertEqual(self.steps(summary), {"di": "skipped", "calibrate": "todo", "baseline": "skipped",
                                               "propose": "skipped", "versions": "skipped", "approve": "done",
                                               "save": "skipped"})
        unsaved = copy.deepcopy(self.stored("p120"))
        self.assertEqual((unsaved["approved"], unsaved["saved_version"]), (None, None))
        self.assertEqual(self.steps(self.lm._summary(unsaved))["save"], "todo")

        self.assertIsNone(self.lm._summary(p)["loudness_gap_lu"])          # no reference yet
        self.stored("ref")["versions"][0]["measure"] = stub_measure("a", -21.5)
        self.assertEqual(self.lm.state()["reference"]["loudness_lufs"], -21.5)
        self.assertEqual(self.lm._summary(p)["loudness_gap_lu"], 3.5)       # v2, the newest measured

    def test_ref_starts_approved_and_saved(self):
        self.build()
        ref = self.lm.patch("ref")
        self.assertEqual((ref["approved"], ref["saved_slot"], ref["saved_version"]), (1, 1, 1))
        self.assertEqual(ref["status"], "saved")
        steps = self.steps(ref)
        self.assertEqual((steps["propose"], steps["versions"], steps["approve"], steps["save"]),
                         ("skipped", "skipped", "done", "done"))
        decision = ref["decisions"][0]
        self.assertEqual({k: decision[k] for k in ("decision", "version", "text", "source")},
                         {"decision": "approve", "version": 1, "text": "approved in the trial on 2026-12-02",
                          "source": "app"})

    # --- notes and decisions ---

    def test_notes_and_decisions_record_their_source(self):
        self.build()
        note = self.lm.add_note("p107", "Jet's rhythm tone is a cranked AC30", "proposal", None, "claude")
        self.assertEqual({k: note[k] for k in ("kind", "text", "version", "source")},
                         {"kind": "proposal", "text": "Jet's rhythm tone is a cranked AC30", "version": None,
                          "source": "claude"})
        patch = self.lm.decide("p107", "approve", 1, "sounds right", "app")
        self.assertEqual(patch["decisions"][-1]["source"], "app")
        self.assertEqual(patch["notes"][-1]["source"], "claude")
        self.assertEqual(self.steps(patch)["propose"], "done")
        with self.assertRaises(ValueError):
            self.lm.add_note("p107", "  ", "note", None, "app")
        with self.assertRaises(ValueError):
            self.lm.add_note("p107", "hi", "rant", None, "app")
        with self.assertRaises(ValueError) as ctx:
            self.lm.decide("p107", "approve", 9, "", "app")
        self.assertEqual(str(ctx.exception), "p107 has no version 9")
        with self.assertRaises(ValueError) as ctx:
            self.lm.patch("p999")
        self.assertEqual(str(ctx.exception), "no patch 'p999' in the walk-through")

    def test_decisions_since(self):
        self.build()
        now = self.lm.decisions()["now"]
        self.lm.decide("p107", "deny", 1, "too dark", "app")
        self.lm.decide("p106", "note", None, "fine as is", "claude")
        found = self.lm.decisions(since=now)
        self.assertEqual([(d["patch"], d["decision"]) for d in found["decisions"]],
                         [("p107", "deny"), ("p106", "note")])
        self.assertEqual((found["decisions"][0]["name"], found["decisions"][0]["song"]),
                         ("AYGBMG", "Are You Gonna Be My Girl"))
        self.assertEqual(self.lm.decisions(since=found["now"])["decisions"], [])
        self.assertEqual([d["patch"] for d in self.lm.decisions(since=now, pid="p106")["decisions"]], ["p106"])
        self.assertEqual(len(self.lm.decisions()["decisions"]), 3)              # ref's approve too

    def test_deny_clears_approved(self):
        self.build()
        self.assertEqual(self.lm.decide("p107", "approve", 1, "", "app")["approved"], 1)
        patch = self.lm.decide("p107", "deny", 1, "too dark", "app")
        self.assertIsNone(patch["approved"])
        self.assertEqual(self.steps(patch)["approve"], "todo")
        with self.assertRaises(PedalError) as ctx:
            self.lm.save("p107")
        self.assertEqual(str(ctx.exception), "approve a version of p107 first")

    def test_remove_refused_while_saved(self):
        self.build()
        self.stored("p107")["saved_slot"] = 2
        with self.assertRaises(PedalError) as ctx:
            self.lm.decide("p107", "remove", None, "", "app")
        self.assertEqual(str(ctx.exception), "p107 is saved in slot 2")
        self.assertEqual(self.lm.decide("p106", "remove", None, "", "app")["status"], "removed")
        self.assertEqual(self.lm.decide("p106", "approve", 1, "", "app")["status"], "approved")

    def test_claude_approve_needs_words(self):
        self.build()
        for decision in ("approve", "remove"):
            with self.assertRaises(ValueError) as ctx:
                self.lm.decide("p107", decision, None, "", "claude")
            self.assertEqual(str(ctx.exception), "quote what Cameron said in text")
        self.assertEqual(self.lm.decide("p107", "approve", None, "approve v1, sounds right", "claude")["approved"], 1)
        self.assertEqual(self.lm.decide("p106", "remove", None, "skip it", "claude")["status"], "removed")
        self.assertEqual(self.lm.decide("p120", "deny", None, "", "claude")["decisions"][-1]["version"], 1)

    def test_session_lock_keeps_every_note(self):
        self.build()

        def write(n):
            for i in range(50):
                self.lm.add_note("p107", "note %d.%d" % (n, i), "note", None, "app")
        threads = [threading.Thread(target=write, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(self.make().patch("p107")["notes"]), 400)

    # --- the patch's own settings ---

    def test_set_patch_builds_stomps_from_marks(self):
        self.build()
        self.clip("swap-take", [{"at_s": 1.5, "on": True}, {"at_s": 3.0, "on": False}])
        patch = self.lm.set_patch("p107", clip="swap-take", stomp_effects=["cho"])
        self.assertEqual(patch["stomp_effects"], ["AnalogCho"])
        self.assertEqual(patch["stomps"], [{"at_s": 1.5, "effect": "AnalogCho", "on": True},
                                           {"at_s": 3.0, "effect": "AnalogCho", "on": False}])
        self.clip("split-take", [{"at_s": 0.0, "on": True, "effect": "AnalogCho"},
                                 {"at_s": 2.0, "on": True, "effect": "Comp"}], setup="split")
        split = [{"at_s": 0.0, "effect": "AnalogCho", "on": True}, {"at_s": 2.0, "effect": "Comp", "on": True}]
        self.assertEqual(self.lm.set_patch("p107", clip="split-take")["stomps"], split)
        patch = self.lm.set_patch("p107", stomp_effects=["MS 1959"])
        self.assertEqual(patch["stomps"], split)
        self.assertEqual(patch["stomp_effects"], ["MS 1959"])

    def test_set_patch_refuses_unknown_effect_and_bad_slots(self):
        self.build()
        refusals = [({"stomp_effects": ["Delay"]}, "this patch has no Delay (it has Comp, MS 1959, AnalogCho)"),
                    ({"stomps": [{"at_s": 1.0, "effect": "Delay", "on": True}]},
                     "this patch has no Delay (it has Comp, MS 1959, AnalogCho)"),
                    ({"target_slot": 150}, "slot 150 is the scratch slot: pick another"),
                    ({"target_slot": 151}, "a slot is 1 to 150"),
                    ({"song": "Renamed", "target_slot": 1}, "slot 1 is for the reference (UTB)")]
        for body, text in refusals:
            with self.assertRaises(ValueError) as ctx:
                self.lm.set_patch("p107", **body)
            self.assertEqual(str(ctx.exception), text)
        self.assertEqual(self.lm.patch("p107")["song"], "Are You Gonna Be My Girl")    # a refused body changes nothing
        self.assertEqual(self.lm.set_patch("p106", target_slot=3)["target_slot"], 3)
        with self.assertRaises(ValueError) as ctx:
            self.lm.set_patch("p107", target_slot=3)
        self.assertEqual(str(ctx.exception), "slot 3 is already p106's")
        with self.assertRaises(ValueError) as ctx:
            self.lm.set_patch("p107", clip="nope")
        self.assertEqual(str(ctx.exception), "there's no DI called 'nope'")
        self.assertEqual(self.lm.set_patch("ref", target_slot=1)["target_slot"], 1)

    def test_set_patch_applies_fields_in_order(self):
        self.build()
        self.clip("a", [{"at_s": 1.0, "on": True}])
        self.clip("b", [{"at_s": 2.0, "on": True}])
        patch = self.lm.set_patch("p107", clip="a", start_s=5.0, seconds=15.0, current=True)
        self.assertEqual((patch["clip"], patch["start_s"], patch["seconds"]), ("a", 5.0, 15.0))
        self.assertEqual(self.lm.state()["current"], "p107")
        patch = self.lm.set_patch("p107", clip="b")
        self.assertEqual((patch["start_s"], patch["seconds"]), (0.0, 0.0))
        patch = self.lm.set_patch("p107", clip="a", seconds=10.0)
        self.assertEqual((patch["start_s"], patch["seconds"]), (0.0, 10.0))
        self.lm.set_patch("p107", stomp_effects=["AnalogCho"])
        patch = self.lm.set_patch("p107", clip="b")
        self.assertEqual(patch["stomps"], [{"at_s": 2.0, "effect": "AnalogCho", "on": True}])
        typed = [{"at_s": 61.7, "effect": "cho", "on": True}]
        patch = self.lm.set_patch("p107", stomp_effects=["AnalogCho"], stomps=typed)
        self.assertEqual(patch["stomps"], [{"at_s": 61.7, "effect": "AnalogCho", "on": True}])

    # --- the rig ---

    def test_cable_and_rig_rules(self):
        self.assertEqual(self.lm.state()["rig"], FRESH_RIG)
        rig = self.lm.session["rig"]
        rig.update(calibrated_at=1.0, probed_at=1.0)
        self.lm.set_rig(playback_gain_db=1.5)
        self.assertEqual((rig["playback_gain_db"], rig["calibrated_at"], rig["probed_at"]), (1.5, None, 1.0))
        rig.update(calibrated_at=1.0)
        self.lm.set_rig(output="BenQ")                                  # the same name changes nothing
        self.assertEqual((rig["calibrated_at"], rig["probed_at"]), (1.0, 1.0))
        self.lm.set_rig(input="Line (Rocksmith")
        self.assertEqual((rig["input"], rig["calibrated_at"], rig["probed_at"]), ("Line (Rocksmith", None, None))
        refusals = [({"cable": "x"}, "app", "the cable is guitar or aux"),
                    ({"cable": "aux"}, "claude", "Cameron sets the cable with Guitar in or Aux in"),
                    ({"playback_gain_db": 25}, "app", "playback gain is -20 to +20 dB")]
        for body, source, text in refusals:
            with self.assertRaises(ValueError) as ctx:
                self.lm.set_rig(source=source, **body)
            self.assertEqual(str(ctx.exception), text)
        self.assertEqual(self.lm.set_rig(cable="aux")["cable"], "aux")
        self.assertIsNone(self.make().state()["cable"])

    def test_setup_rules(self):
        state = self.lm.state()
        self.assertEqual((state["rig"]["setup"], state["cable"]), ("swap", None))
        self.assertEqual([state["rig"][k] for k in ("hiz_gain_db", "hiz_at", "loop_db", "dial_at")], [None] * 4)
        rig = self.lm.session["rig"]
        rig.update(calibrated_at=1.0, probed_at=1.0, offset_db=3.27)
        self.lm.set_rig(cable="guitar")
        state = self.lm.set_rig(setup="split")
        self.assertEqual(state["cable"], "split")
        self.assertEqual([state["rig"][k] for k in ("calibrated_at", "probed_at", "offset_db", "playback_gain_db")],
                         [None, None, 0.0, 0.0])
        refusals = [({"cable": "aux"}, "app", "the split rig has no cable to move"),
                    ({"playback_gain_db": 3.0}, "app",
                     "the split rig takes its playback gain from the Hi-Z channel: measure the Hi-Z gain again"),
                    ({"setup": "swap"}, "claude", "Cameron sets the rig setup on the Levels screen"),
                    ({"setup": "x"}, "app", "the rig setup is swap or split")]
        for body, source, text in refusals:
            with self.assertRaises(ValueError) as ctx:
                self.lm.set_rig(source=source, **body)
            self.assertEqual(str(ctx.exception), text)
        self.assertEqual(self.make().state()["rig"]["setup"], "split")

        self.lm.set_rig(setup="swap")
        rig.update(hiz_at=1.0, hiz_gain_db=6.0)
        self.assertEqual(self.lm.set_rig(setup="split")["rig"]["playback_gain_db"], -6.0)
        rig["calibrated_at"] = 1.0
        state = self.lm.set_rig(setup="swap")
        self.assertEqual((state["cable"], state["rig"]["calibrated_at"], state["rig"]["playback_gain_db"]),
                         (None, None, -6.0))
        with self.assertRaises(ValueError) as ctx:
            self.lm.set_rig(setup="split", playback_gain_db=3.0)
        self.assertIn("the split rig takes its playback gain", str(ctx.exception))
        self.assertEqual(self.lm.state()["rig"]["setup"], "swap")

        self.build()
        rig.update(hiz_at=None)
        self.lm.set_rig(setup="split")
        rig.update(calibrated_at=1.0, checks=[{"kind": "calibrate", "name": "level", "passed": True, "text": ""}])
        self.assertEqual(self.steps(self.lm.patch("p107"))["calibrate"], "todo")
        rig["hiz_at"] = 1.0
        self.assertEqual(self.steps(self.lm.patch("p107"))["calibrate"], "done")

    # --- slots ---

    def test_next_slot_is_lowest_empty_from_two(self):
        names = {1: "utb", 2: "Empty", 3: "X", 150: "Empty"}
        lm = self.make(names=lambda: names)
        self.assertEqual(lm.next_slot(), 2)
        names[2] = "Y"
        self.assertIsNone(lm.next_slot())
        names[4] = "Empty"
        self.assertEqual(lm.next_slot(), 4)

    def test_save_keeps_set_order(self):
        self.build()
        self.lm.decide("p106", "approve", 1, "", "app")
        for target in (None, 4):                            # a target_slot does not skip the set order
            self.lm.set_patch("p106", target_slot=target)
            with self.assertRaises(PedalError) as ctx:
                self.lm.save("p106")
            self.assertEqual(str(ctx.exception), ORDER)
        saved = self.lm.save("p106", slot=3)
        self.assertEqual((saved["saved"], saved["slot"], saved["patch"]["status"]), ("cant stop", 3, "saved"))
        self.assertNotIn("kept", saved)
        with open(os.path.join(self.folder, "versions", "p106", "v1.zptc"), "rb") as f:
            self.assertTrue(same_patch_bytes(self.vp.slots[3], f.read()))
        self.assertEqual(self.vp.current, 3)
        self.assertEqual(self.worker.names[3], "cant stop")
        self.lm.decide("p107", "approve", 1, "", "app")
        with self.assertRaises(ValueError) as ctx:
            self.lm.save("p107", replace=True)
        self.assertEqual(str(ctx.exception), "send the slot to replace")
        with self.assertRaises(PedalError):
            self.lm.save("p107", slot=3)                                     # slot 3 holds cant stop
        self.assertEqual(self.vp.current, 3)                                 # a refused save never moves the pedal
        saved = self.lm.save("p107", slot=3, replace=True)                  # the pedal sits on slot 3
        self.assertEqual(Patch.load(saved["kept"]).name, "cant stop")
        self.assertEqual(self.vp.current, 3)
        self.assertEqual(Patch.decode(self.vp.slots[3]).name, "AYGBMG")
        p106 = self.lm.patch("p106")
        self.assertEqual((p106["saved_slot"], p106["saved_version"], p106["status"]), (None, None, "approved"))

    # --- the session ---

    def test_session_survives_a_restart(self):
        self.build()
        self.clip("a")
        self.lm.set_rig(cable="aux", playback_gain_db=1.5)
        self.lm.set_patch("p107", clip="a", stomp_effects=["AnalogCho"], target_slot=2, current=True)
        self.lm.add_note("p107", "a cranked AC30", "proposal", None, "claude")
        self.lm.decide("p107", "approve", 1, "", "app")
        before = self.lm.state()
        after = self.make().state()
        self.assertEqual(before.pop("cable"), "aux")
        self.assertIsNone(after.pop("cable"))
        self.assertEqual(after, before)
        self.assertEqual(self.make().patch("p107"), self.lm.patch("p107"))

    def test_lists_existing_clips_and_writes_their_json(self):
        audio.write_wav(os.path.join(self.folder, "di", "under-the-bridge.wav"), lm_fixtures.synthetic_di(4.0))
        audio.write_wav(os.path.join(self.folder, "di", "Not A Clip.wav"), lm_fixtures.synthetic_di(1.0))
        clips = self.lm.state()["clips"]
        self.assertEqual([c["name"] for c in clips], ["under-the-bridge"])
        clip = clips[0]
        self.assertEqual(clip["seconds"], 4.0)
        self.assertTrue(-40 < clip["loudness_lufs"] < -10, clip["loudness_lufs"])
        self.assertTrue(clip["peak_db"] < -6, clip["peak_db"])
        self.assertTrue(clip["noise_db"] < clip["loudness_lufs"], clip)
        self.assertEqual((clip["offset_db"], clip["clipped"], clip["setup"], clip["problems"], clip["song"],
                          clip["marks"]), (0.0, 0, "swap", [], "", []))
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "di", "under-the-bridge.json")))
        self.assertEqual(self.make().state()["clips"], clips)
        with open(os.path.join(self.folder, "di", "under-the-bridge.json"), "w") as f:
            f.write("{not json")                                             # a damaged .json is worked out again
        self.assertEqual(self.make().state()["clips"], clips)

    def test_unavailable_without_sound_or_on_bass(self):
        state = self.lm.state()
        self.assertFalse(state["available"])
        self.assertEqual(state["problem"], "level match has no sound here: this virtual pedal has no sound")
        state = self.make(model="b1xfour").state()
        self.assertEqual((state["available"], state["problem"]), (False, "level match is for the G3Xn for now"))
        state = self.make(sound=lambda output, input: None).state()
        self.assertEqual((state["available"], state["problem"]), (True, ""))

    def test_installed_is_only_the_imports(self):
        fake = audio._sd
        self.assertTrue(self.lm.state()["installed"])
        self.assertTrue(self.make(model="b1xfour").state()["installed"])
        before = self.lm.state()
        self.assertFalse(before["available"])

        def missing():
            raise ImportError("no sounddevice")
        audio._sd = missing
        after = self.lm.state()
        self.assertFalse(after.pop("installed"))
        before.pop("installed")
        self.assertEqual(after, before)
        audio._sd = fake
        self.assertTrue(self.lm.state()["installed"])


if __name__ == "__main__":
    unittest.main()
