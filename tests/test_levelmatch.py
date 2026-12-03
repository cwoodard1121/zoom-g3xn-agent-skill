"""The level match engine on the virtual pedal: the walk-through session (queue, plan steps, notes,
decisions, slots and the rig), and the jobs that play sound through SimLoop (record, probe, Hi-Z
gain, calibrate, measure, listen). No test opens a sound device: every class puts a fake
sounddevice module in audio._sd."""
import pin_mode  # noqa: F401  (G3Xn mode for these tests)
import copy
import glob
import importlib.util
import json
import os
import threading
import time
import unittest
from unittest import mock

import lm_fixtures
from lm_fixtures import GIG, RATE
from g3xn import Patch, PedalError, audio
from g3xn.pedal import same_patch_bytes, same_sound

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
try:
    from g3xn import daemon
except ImportError:                       # the app extra isn't installed
    daemon = None
if HAVE_NUMPY:
    import numpy as np
    from g3xn import levelmatch
    from g3xn.levelmatch import LevelMatch

FRESH_RIG = {"setup": "swap", "output": "BenQ", "input": "Rocksmith", "playback_gain_db": 0.0, "offset_db": 0.0,
             "delay_ms": None, "baseline_slope": None, "calibrated_at": None, "probed_at": None, "hiz_gain_db": None,
             "hiz_at": None, "gain_at": None, "loop_db": None, "dial_at": None, "checks": []}
ORDER = "save or remove p107 first: slots follow the set order (or send slot)"
UNKNOWN_DIAL = "recorded at an unknown monitor dial: record it again"
NOTHING_BACK = "nothing came back from the pedal: check the aux cable, the pedal's output and the monitor dial"
OTHER_RIG = "a was recorded on the swap rig: record it again, or switch the rig back"
SCRATCH_TAKEN = ("scratch slot 150 holds 'UTB v2': press Clear the scratch slot (a copy is kept) or pick another "
                 "scratch slot")
DIAL_MOVED = ("the monitor dial moved by %+.1f dB since the playback level was set: put it back, or set it again "
              "(Hi-Z gain, or calibrate with Gain) and record the DIs again")
METRICS = {"loudness_lufs", "vu_db", "vu_top_db", "peak_db", "peak_raw_db", "crest_db", "clipped", "offset_db",
           "vs_di", "vs_reference_lu", "squash", "delay_ms", "drift_ms", "null_db", "eq_vs_di"}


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

    def test_a_stalled_pedal_job_is_cancelled(self):
        import concurrent.futures
        from g3xn import levelmatch
        stuck = concurrent.futures.Future()
        self.lm.submit = lambda label, fn, touches=(): stuck
        self.addCleanup(setattr, levelmatch, "PEDAL_SECONDS", levelmatch.PEDAL_SECONDS)
        levelmatch.PEDAL_SECONDS = 0.1
        with self.assertRaises(PedalError) as ctx:
            self.lm._pedal("reading slot 1", lambda pedal: None)
        self.assertEqual(str(ctx.exception), "the pedal did not finish reading slot 1 within 0.1 s")
        self.assertTrue(stuck.cancelled())                  # a queued job never runs late and moves the pedal

    def test_a_timed_out_job_never_runs_on_the_real_worker(self):
        from g3xn import levelmatch
        self.addCleanup(setattr, levelmatch, "PEDAL_SECONDS", levelmatch.PEDAL_SECONDS)
        levelmatch.PEDAL_SECONDS = 0.2
        hold, ran = threading.Event(), []
        self.addCleanup(hold.set)
        self.worker.submit("holding the worker", lambda pedal: hold.wait(10))
        with self.assertRaises(PedalError):
            self.lm._pedal("selecting slot 2", lambda pedal: ran.append(pedal.select(2)))
        hold.set()
        answer = self.worker.submit("reading the slot", lambda pedal: pedal.current()).result(timeout=5)
        self.assertEqual((ran, answer), ([], 1))            # skipped, and the worker still answers

    def test_a_damaged_session_starts_fresh_and_keeps_the_file(self):
        for damage in ("{not json", '{"rig": [1, 2], "queue": {}}'):
            with self.subTest(damage=damage):
                with open(os.path.join(self.folder, "session.json"), "w") as f:
                    f.write(damage)
                state = self.make().state()                 # the daemon still starts
                self.assertEqual((state["queue"], state["rig"]), ([], FRESH_RIG))
                kept = glob.glob(os.path.join(self.folder, "session.json.bad-*"))
                self.assertTrue(kept)
                with open(sorted(kept)[-1]) as f:
                    self.assertEqual(f.read(), damage)
                for path in kept:
                    os.remove(path)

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

    def test_a_label_or_a_pick_is_work_a_rebuild_keeps(self):
        for fields in ({"label": "Your patch"}, {"picked": True}):
            with self.subTest(fields=fields):
                self.build(replace=True)
                self.lm.label_version("p107", 1, **fields)
                with self.assertRaises(PedalError) as ctx:
                    self.build()
                self.assertIn("already has work in it", str(ctx.exception))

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

    # --- Cameron's labels and his pick ---

    def two_versions(self):
        """p107 with v1 and a stored v2, as a measure leaves them."""
        self.build()
        p = self.stored("p107")
        p["versions"].append(dict(copy.deepcopy(p["versions"][0]), n=2, label="v2"))

    def tags(self, patch):
        return [(v["n"], v["tag"]) for v in patch["versions"]]

    def test_a_new_walk_through_has_no_labels_and_no_pick(self):
        self.build()
        patch = self.lm.patch("p107")
        self.assertEqual((self.tags(patch), patch["picked"]), ([(1, None)], None))
        self.assertEqual(patch["versions"][0]["label"], "v1 as backed up")      # the version's own name stays

    def test_label_sets_moves_and_clears(self):
        self.two_versions()
        self.events.clear()
        patch = self.lm.label_version("p107", 1, label="  Softer ")
        self.assertEqual(self.tags(patch), [(1, "Softer"), (2, None)])
        self.assertEqual(self.events, [{"type": "levelmatch", "kind": "changed", "patch": "p107"}])
        self.assertEqual(self.tags(self.lm.label_version("p107", 2, label="Bolder")), [(1, "Softer"), (2, "Bolder")])
        # One Softer per patch: the label moves, and case does not make a second one.
        self.assertEqual(self.tags(self.lm.label_version("p107", 2, label="softer")), [(1, None), (2, "softer")])
        self.assertEqual(self.tags(self.lm.label_version("p107", 2, label="Softer")), [(1, None), (2, "Softer")])
        self.assertEqual(self.tags(self.lm.label_version("p107", 2, label=None)), [(1, None), (2, None)])
        self.assertEqual(self.tags(self.lm.label_version("p106", 1, label="Softer")), [(1, "Softer")])  # per patch
        self.assertEqual(self.tags(self.lm.patch("p107")), [(1, None), (2, None)])

    def test_a_label_or_pick_that_changes_nothing_sends_no_event(self):
        self.two_versions()
        self.lm.label_version("p107", 2, label="Bolder", picked=True)
        self.events.clear()
        for n, fields in ((2, {}), (2, {"label": "Bolder"}), (2, {"picked": True}),
                          (1, {"label": None, "picked": False})):      # v1 has no label and is not the pick
            with self.subTest(n=n, fields=fields):
                patch = self.lm.label_version("p107", n, **fields)
                self.assertEqual((self.tags(patch), patch["picked"]), ([(1, None), (2, "Bolder")], 2))
        self.assertEqual(self.events, [])

    def test_label_refused_changes_nothing(self):
        self.two_versions()
        self.lm.label_version("p107", 1, label="Softer")
        for bad in ("", "   ", "x" * 25):
            with self.subTest(label=bad):
                with self.assertRaises(ValueError) as ctx:
                    self.lm.label_version("p107", 2, label=bad, picked=True)
                self.assertEqual(str(ctx.exception), "a label is 1 to 24 characters")
        patch = self.lm.patch("p107")
        self.assertEqual((self.tags(patch), patch["picked"]), ([(1, "Softer"), (2, None)], None))
        self.assertEqual(self.tags(self.lm.label_version("p107", 2, label="x" * 24))[1], (2, "x" * 24))

    def test_label_of_an_unknown_patch_or_version_is_not_found(self):
        self.two_versions()
        for pid, n, text in (("p999", 1, "no patch 'p999' in the walk-through"), ("p107", 9, "p107 has no version 9")):
            with self.subTest(pid=pid, n=n):
                with self.assertRaises(levelmatch.NotFound) as ctx:
                    self.lm.label_version(pid, n, label="Softer")
                self.assertEqual(str(ctx.exception), text)

    def test_pick_sets_and_clears(self):
        self.two_versions()
        self.assertEqual(self.lm.label_version("p107", 2, picked=True)["picked"], 2)
        self.assertEqual(self.lm.label_version("p107", 1, picked=False)["picked"], 2)   # v1 was not the pick
        self.assertEqual(self.lm.label_version("p107", 1, picked=True)["picked"], 1)
        patch = self.lm.label_version("p107", 1, picked=False)
        self.assertEqual(patch["picked"], None)
        self.assertEqual(patch["approved"], None)                                        # a pick is not an approve
        both = self.lm.label_version("p107", 2, label="Bolder", picked=True)
        self.assertEqual((self.tags(both), both["picked"]), ([(1, None), (2, "Bolder")], 2))

    def test_labels_and_pick_survive_a_restart(self):
        self.two_versions()
        self.lm.label_version("p107", 1, label="Your patch")
        self.lm.label_version("p107", 2, label="Bolder", picked=True)
        patch = self.make().patch("p107")
        self.assertEqual((self.tags(patch), patch["picked"]), ([(1, "Your patch"), (2, "Bolder")], 2))

    def test_an_old_session_loads_labels_and_pick_as_null(self):
        self.build()
        path = os.path.join(self.folder, "session.json")
        with open(path, encoding="utf-8") as f:
            session = json.load(f)
        for p in session["queue"]:
            del p["picked"]
            for v in p["versions"]:
                del v["tag"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(session, f)
        old = self.make()
        patch = old.patch("p107")
        self.assertEqual((self.tags(patch), patch["picked"]), ([(1, None)], None))
        self.assertEqual(self.tags(old.label_version("p107", 1, label="Softer")), [(1, "Softer")])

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
        hiz = {"kind": "hiz", "name": "gain", "passed": True, "text": ""}
        rig.update(calibrated_at=1.0, probed_at=1.0, offset_db=3.27,
                   checks=[{"kind": "probe", "name": "marker", "passed": True, "text": ""},
                           {"kind": "calibrate", "name": "marker", "passed": True, "text": ""}, hiz])
        self.lm.set_rig(cable="guitar")
        state = self.lm.set_rig(setup="split")
        self.assertEqual(state["cable"], "split")
        self.assertEqual([state["rig"][k] for k in ("calibrated_at", "probed_at", "offset_db", "playback_gain_db")],
                         [None, None, 0.0, 0.0])
        self.assertEqual(state["rig"]["checks"], [hiz])        # the other rig's probe and calibrate checks go
        refusals = [({"cable": "aux"}, "app", "the split rig has no cable to move"),
                    ({"playback_gain_db": 3.0}, "app",
                     "the split rig sets its playback gain itself: measure the Hi-Z gain, or calibrate with solve gain"),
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
        self.assertIn("the split rig sets its playback gain itself", str(ctx.exception))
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

    def test_audio_files_come_from_the_records_and_stay_in_the_folder(self):
        """The players' files: found through the patch, its version or listen and its clip, never from a
        path given by the caller, and only inside takes/ and di/."""
        self.build()
        take, heard, di = (os.path.join(self.folder, *parts) for parts in
                           (("takes", "p107", "v1.wav"), ("takes", "p107", "listen-1.wav"), ("di", "a.wav")))
        for path in (take, heard, di):
            audio.write_wav(path, lm_fixtures.synthetic_di(0.1))
        p = self.lm._find("p107")
        p["versions"][0]["measure"] = dict(stub_measure("a", -20.0), take=take)
        p["listens"].append({"n": 1, "version": 1, "seconds": 0.1, "measured_at": 1.0, "take": heard})
        p["clip"] = "a"
        same = lambda a, b: self.assertEqual(os.path.normcase(os.path.realpath(a)), os.path.normcase(b))
        same(take, self.lm.take_file("p107", version=1))
        same(heard, self.lm.take_file("p107", listen=1))
        same(di, self.lm.di_file("p107"))

        def missing(call, text):
            with self.assertRaises(levelmatch.NoAudio) as caught:
                call()
            self.assertEqual(str(caught.exception), text)

        outside = os.path.join(lm_fixtures.temp_folder(self), "v1.wav")
        audio.write_wav(outside, lm_fixtures.synthetic_di(0.1))
        p["versions"][0]["measure"]["take"] = outside
        missing(lambda: self.lm.take_file("p107", version=1), "the take of p107 v1 is not in the level match folder")
        p["versions"][0]["measure"]["take"] = di                   # in the folder, but a DI is not a take
        missing(lambda: self.lm.take_file("p107", version=1), "the take of p107 v1 is not in the level match folder")
        p["clip"] = "../../a"
        missing(lambda: self.lm.di_file("p107"), "there's no DI called '../../a'")
        missing(lambda: self.lm.take_file("nope", version=1), "no patch 'nope' in the walk-through")
        missing(lambda: self.lm.take_file("p107", version=7), "p107 has no version 7")
        missing(lambda: self.lm.take_file("p107", listen=2), "p107 has no listen 2")
        missing(lambda: self.lm.take_file("p106", version=1), "p106 v1 has no take yet: play it through first")
        missing(lambda: self.lm.di_file("p106"), "p106 has no DI yet: record one with the guitar in")
        p["clip"] = "gone"
        missing(lambda: self.lm.di_file("p107"), "there's no DI called 'gone'")
        os.remove(heard)
        missing(lambda: self.lm.take_file("p107", listen=1), "the take of p107 listen 1 is gone from the disk")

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


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
class LineUpTest(unittest.TestCase):
    """_line_up on a loop whose recorder clock drifts, as the BenQ and the Rocksmith do (about 120 ppm on the
    real rig). Calibrate's null check needs the take within a fraction of a sample of the DI."""

    def check(self, seconds, ppm, null_under):
        from g3xn import levelmatch, sound
        sent, rec = lm_fixtures.drifted_loop(seconds, ppm)
        take, lag, drift = levelmatch._line_up(sent, rec)
        self.assertEqual(len(take), len(sent))
        self.assertAlmostEqual(lag, 79 * 48 + 0.3 * RATE * ppm * 1e-6, delta=0.5)   # sample 0, not the head's middle
        self.assertAlmostEqual(drift, len(sent) * ppm * 1e-6, delta=1.0)
        self.assertLess(sound.null_db(sent, take), null_under)

    def test_no_drift_lines_up_exactly(self):
        self.check(15, 0, -45)

    def test_a_drifting_recorder_still_nulls(self):
        for ppm in (120, -120, 60):
            with self.subTest(ppm=ppm):
                self.check(15, ppm, -25)

    def test_a_short_excerpt_drifts_too(self):
        self.check(4, 120, -20)

    def test_clipping_counts_on_the_recording_not_the_drift_corrected_take(self):
        import numpy as np
        from g3xn import levelmatch, sound
        sent, rec = lm_fixtures.drifted_loop(15, 120)
        rec = np.clip(rec * 8, -1.0, 1.0)
        take, lag, drift = levelmatch._line_up(sent * 8, rec)
        raw = levelmatch._raw_clipping(rec, lag, len(sent), drift)
        self.assertEqual(raw["clipped"], sound.clipped(rec))
        self.assertGreater(raw["clipped"], sound.clipped(take))
        self.assertEqual(raw["peak_raw_db"], 0.0)

    def test_nothing_back_is_refused(self):
        import numpy as np
        from g3xn import levelmatch
        sent, _ = lm_fixtures.drifted_loop(4, 0)
        with self.assertRaises(ValueError) as ctx:
            levelmatch._line_up(sent, np.random.default_rng(2).standard_normal(len(sent) + RATE) * 1e-4)
        self.assertEqual(str(ctx.exception), NOTHING_BACK)


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(daemon is None, "pip install g3xn[app] to test the pedal worker")
class EngineTest(unittest.TestCase):
    """The jobs on a started pedal worker, with sound from SimLoop through the virtual pedal. Each job
    makes its own loop with make_loop, so a test changes the sound by setting self.process,
    self.guitar, self.speed, self.noise_db, self.hiz, self.aux or self.dial before it starts a job."""

    def setUp(self):
        lm_fixtures.use_fake_sd(self)
        self.folder = lm_fixtures.temp_folder(self)
        self.backup = lm_fixtures.backup_folder(self)
        self.vp = lm_fixtures.utb_pedal()
        self.worker = lm_fixtures.started_worker(self.vp)
        self.addCleanup(self.worker.stop)
        self.events = []
        self.dial = 1.0                          # the monitor dial: both mixer channels go through it
        self.process = self.gain(0.0)
        self.guitar = lm_fixtures.synthetic_di(10)
        self.speed, self.noise_db, self.hiz, self.aux = 8, -82.0, None, "pedal"
        self.loop = None
        self.lm = LevelMatch(self.folder, "g3xn", self.worker.submit, self.events.append, self.worker.watch,
                             self.worker.unwatch, sound=self.make_loop, names=lambda: dict(self.worker.names))
        self.addCleanup(self.lm.close)           # runs first: no job outlives the worker or the folder
        self.lm.build_queue(self.backup, GIG)

    def make_loop(self, output, input):
        self.loop = audio.SimLoop(self.vp, process=self.process, guitar=self.guitar, speed=self.speed,
                                  noise_db=self.noise_db, hiz=self.hiz, aux=self.aux)
        return self.loop

    def gain(self, db):
        """The fixture pedal, then the monitor dial, then `db` more."""
        return lambda x, patch: lm_fixtures.volume_gain(x, patch) * self.dial * 10 ** (db / 20)

    # --- helpers ---

    def finish(self, job, seconds=60):
        """How the job ended (LmDone). It and every event so far must turn into JSON, as the daemon sends them."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            last = self.lm.job()["last"]
            if last and last["job"]["id"] == job["id"]:
                json.dumps([last, list(self.events)])
                return last
            time.sleep(0.02)
        self.fail("the %s job did not end: %s" % (job["kind"], self.lm.job()))

    def result(self, job):
        done = self.finish(job)
        self.assertIsNone(done["error"], done["error"])
        return done["result"]

    def wait_until(self, check, seconds=30):
        deadline = time.time() + seconds
        while not check():
            if time.time() > deadline:
                self.fail("waited %d s in vain: %s" % (seconds, self.lm.job()))
            time.sleep(0.005)

    def wait_doing(self, text):
        """Wait until the running job's doing starts with text."""
        self.wait_until(lambda: (self.lm.job()["job"] or {}).get("doing", "").startswith(text))

    def played(self, seconds):
        """Wait until the playback has sent `seconds` of the excerpt, after the 0.3 s lead."""
        self.wait_until(lambda: (self.loop.position() or 0) >= 0.3 + seconds)

    def on(self, effect):
        """The effect is in the virtual pedal's edit buffer, switched on."""
        return any(c.name == effect and c.enabled for c in self.vp.buffer.chain)

    def steps(self, pid):
        return {s["key"]: s["status"] for s in self.lm.patch(pid)["steps"]}

    def rig(self):
        return self.lm.state()["rig"]

    def clips(self):
        return {c["name"]: c for c in self.lm.state()["clips"]}

    def version_bytes(self, pid, n):
        with open(os.path.join(self.folder, "versions", pid, "v%d.zptc" % n), "rb") as f:
            return f.read()

    def probe_first(self):
        """Aux in, a passing probe, then guitar in: what a swap recording needs."""
        self.lm.set_rig(cable="aux")
        probe = self.result(self.lm.probe())
        self.assertTrue(probe["passed"], probe["checks"])
        self.lm.set_rig(cable="guitar")

    def record(self, clip, pid="p107", **options):
        return self.result(self.lm.record(clip, pid=pid, **dict({"min_seconds": 1, "quiet_seconds": 0.5}, **options)))

    def ready(self, clip="a", pid="p107"):
        """Probe, record the clip for pid, then aux in and solve the gain on the whole clip."""
        self.probe_first()
        self.record(clip, pid)
        self.lm.set_rig(cable="aux")
        calibration = self.result(self.lm.calibrate(clip=clip, start_s=0.0, seconds=0.0))
        self.assertTrue(calibration["passed"], calibration["checks"])

    def measure(self, pid="p107", **options):
        return self.result(self.lm.measure(pid, **options))

    def test_a_passed_hiz_gain_asks_for_a_new_probe(self):
        # Rig event D: Probe pressed before the Hi-Z gain. The aux moves after it, so that probe no longer counts.
        self.hiz = lambda x: x * 2 * self.dial
        self.guitar = self.guitar / 2
        self.lm.set_rig(setup="split")
        self.assertTrue(self.result(self.lm.probe())["passed"])
        self.aux = "hiz"
        self.assertTrue(self.result(self.lm.hiz())["passed"])
        self.assertIsNone(self.rig()["probed_at"])
        with self.assertRaises(PedalError) as ctx:
            self.lm.record("x", pid="p107")
        self.assertEqual(str(ctx.exception), "probe the loop first: the mute is not checked yet")

    def split_first(self):
        """The split rig, with the Hi-Z channel at +6 dB: a passing Hi-Z gain, then a passing probe. The guitar
        plays 6 dB softer, so the +6 dB channel does not clip its -6 dBFS peak."""
        self.hiz = lambda x: x * 2 * self.dial
        self.guitar = self.guitar / 2
        self.lm.set_rig(setup="split")
        self.aux = "hiz"
        hiz = self.result(self.lm.hiz())
        self.assertTrue(hiz["passed"], hiz["checks"])
        self.aux = "pedal"
        probe = self.result(self.lm.probe())
        self.assertTrue(probe["passed"], probe["checks"])

    # --- recording a DI ---

    def test_record_di_logs_a_stomp_mark(self):
        self.probe_first()
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(2.5)
        job = self.lm.record("aygbmg", pid="p107", min_seconds=1, quiet_seconds=0.5)
        self.wait_doing("recording")
        self.assertEqual(self.steps("p107")["di"], "doing")
        time.sleep(0.5)
        at = self.loop.position() - self.lm.gate.started / RATE
        self.vp.press(0)                                            # the marker, at chain position 1
        clip = self.result(job)
        self.assertEqual(len(clip["marks"]), 1, clip["marks"])
        mark = clip["marks"][0]
        self.assertTrue(mark["on"])
        self.assertNotIn("effect", mark)
        self.assertAlmostEqual(mark["at_s"], at, delta=0.5)
        self.assertEqual((clip["name"], clip["setup"], clip["offset_db"]), ("aygbmg", "swap", 0.0))
        for ext in (".wav", ".json"):
            self.assertTrue(os.path.isfile(os.path.join(self.folder, "di", "aygbmg" + ext)))
        self.assertEqual(self.lm.patch("p107")["clip"], "aygbmg")
        self.assertEqual(self.steps("p107")["di"], "done")
        levels = [e for e in self.events if e["kind"] == "level"]
        self.assertTrue(levels)
        for event in levels:
            self.assertTrue({"db", "peak_db", "recording", "seconds", "marks"} <= set(event), event)

    def test_record_refuses_aux_and_measure_refuses_guitar(self):
        refusals = [(None, self.lm.probe, "say which cable is in first: Guitar in or Aux in"),
                    ("aux", lambda: self.lm.record("x", pid="p107"),
                     "the aux cable is plugged in: plug the guitar into the pedal, then press Guitar in"),
                    ("guitar", lambda: self.lm.measure("p107"),
                     "the guitar is plugged in: put the aux cable in the pedal input, then press Aux in")]
        for cable, call, text in refusals:
            if cable:
                self.lm.set_rig(cable=cable)
            with self.assertRaises(PedalError) as ctx:
                call()
            self.assertEqual(str(ctx.exception), text)
        self.assertIsNone(self.lm.job()["job"])

    def test_record_needs_a_passed_probe(self):
        self.lm.set_rig(cable="guitar")
        with self.assertRaises(PedalError) as ctx:
            self.lm.record("x", pid="p107")
        self.assertEqual(str(ctx.exception), "probe the loop first: the marker is not checked yet")
        self.probe_first()
        self.record("a")
        refusals = [("Not A Name", "a DI name is lowercase letters, digits and dashes, up to 60"),
                    ("a", "there's already a DI called 'a': pick another name, or send replace=true")]
        for name, text in refusals:
            with self.assertRaises(ValueError) as ctx:
                self.lm.record(name, pid="p107")
            self.assertEqual(str(ctx.exception), text)
        self.assertEqual(self.record("a", replace=True)["name"], "a")

    def test_record_ends_when_the_scratch_slot_changes(self):
        self.probe_first()
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(6)
        for name, change, problem in (("left", lambda: self.vp.stomp(1), "the pedal left the scratch slot at"),
                                      ("changed", lambda: self.vp.turn_knob(0, 0, 30), "the scratch slot changed at")):
            job = self.lm.record(name, pid="p107", min_seconds=5)
            self.wait_doing("recording")
            time.sleep(1.0)
            at = self.loop.position() - self.lm.gate.started / RATE
            change()
            clip = self.result(job)
            self.assertTrue(at - 0.55 <= clip["seconds"] <= at, (at, clip["seconds"]))
            ends = [p for p in clip["problems"] if p.startswith(problem) and p.endswith(": the clip ends there")]
            self.assertTrue(ends, clip["problems"])

    def test_clipped_di_is_flagged_and_refused(self):
        self.ready()
        self.lm.set_rig(cable="guitar")
        self.guitar = self.guitar * 100                             # +40 dB
        clip = self.record("hot")
        self.assertGreater(clip["clipped"], 0)
        self.assertIn("the DI clipped %d samples: turn the monitor dial down, calibrate (offset), and record it again"
                      % clip["clipped"], clip["problems"])
        self.lm.set_rig(cable="aux")
        for call in (lambda: self.lm.calibrate(clip="hot"), lambda: self.lm.measure("p107")):
            with self.assertRaises(PedalError) as ctx:
                call()
            self.assertEqual(str(ctx.exception), "hot clipped while it was recorded: record it again")

    def test_noise_under_the_playing_is_a_problem(self):
        self.guitar = lm_fixtures.synthetic_di(4)
        self.probe_first()
        self.noise_db = -50.0
        clip = self.record("noisy", max_seconds=8)
        self.assertAlmostEqual(clip["noise_db"], -50, delta=3)
        self.assertIn("the DI has %.0f dBFS of noise under the playing: check the pedal's mixer channel is silent and "
                      "no Windows sound plays" % clip["noise_db"], clip["problems"])
        self.noise_db = -82.0
        clip = self.record("quiet")
        self.assertLess(clip["noise_db"], -60)
        self.assertFalse([p for p in clip["problems"] if p.startswith("the DI has")], clip["problems"])

    # --- record all ---

    def job_now(self):
        return self.lm.job()["job"] or {}

    def wait_phase(self, pid, phase):
        """Wait until Record all works on pid in phase "lead" or "recording"."""
        self.wait_until(lambda: (self.job_now().get("pid"), self.job_now().get("phase")) == (pid, phase))

    def test_record_all_walks_the_queue_in_order(self):
        self.probe_first()
        self.record("cant-stop", pid="p106")                       # p106 has a DI already
        audio.write_wav(os.path.join(self.folder, "di", "are-you-gonna-be-my-girl.wav"), self.guitar[:RATE])
        self.events.clear()
        notices = []
        self.lm.notice = notices.append
        job = self.lm.record_all(seconds=1, lead_seconds=0)
        self.assertEqual((job["kind"], job["total"], job["index"], job["pid"]), ("record_all", 2, 0, "p107"))
        done = self.result(job)
        songs = done["songs"]
        self.assertEqual([s["pid"] for s in songs], ["p107", "p120"])  # ref and p106 are left out
        self.assertEqual([s["clip"] for s in songs], ["are-you-gonna-be-my-girl-2", "other"])
        self.assertEqual([s["song"] for s in songs], ["Are You Gonna Be My Girl", "OTHER"])
        for s in songs:
            self.assertTrue({"pid", "song", "artist", "clip", "peak_db", "too_hot", "skipped", "seconds",
                             "problems"} <= set(s), s)
            self.assertFalse(s["too_hot"])
            self.assertFalse(s["skipped"])
            self.assertAlmostEqual(s["seconds"], 1.0, delta=0.1)
            self.assertEqual(self.lm.patch(s["pid"])["clip"], s["clip"])
            self.assertEqual(self.clips()[s["clip"]]["song"], s["song"])
        self.assertEqual((done["total"], done["recorded"], done["skipped"], done["too_hot"], done["stopped"]),
                         (2, 2, 0, 0, False))
        self.assertEqual(self.lm.patch("p106")["clip"], "cant-stop")
        jobs = [e["job"] for e in self.events if e["kind"] == "job" and e["job"]]
        fields = {"index", "total", "pid", "song", "artist", "phase", "seconds_left", "peak_db", "too_hot", "next",
                  "takes"}
        for j in jobs:
            self.assertTrue(fields <= set(j), j)
        seen = [(j["pid"], j["phase"]) for j in jobs]
        for step in (("p107", "lead"), ("p107", "recording"), ("p120", "lead"), ("p120", "recording")):
            self.assertIn(step, seen)
        lead = next(j for j in jobs if j["pid"] == "p107" and j["phase"] == "lead")
        self.assertEqual((lead["song"], lead["artist"], lead["next"]["pid"]), ("Are You Gonna Be My Girl", "Jet", "p120"))
        self.assertTrue(lead["doing"].startswith("next: Are You Gonna Be My Girl by Jet, get ready"), lead["doing"])
        second = next(j for j in jobs if j["pid"] == "p120")
        self.assertAlmostEqual(second["peak_db"], songs[0]["peak_db"], delta=0.01)    # the take before
        self.assertIsNone(second["next"])
        done_event = [e for e in self.events if e["kind"] == "done"][-1]
        self.assertEqual(done_event["notice"], "Record all done: 2 songs, 0 too hot")
        self.assertEqual(notices, ["Record all done: 2 songs, 0 too hot"])

        again = self.result(self.lm.record_all(seconds=1, lead_seconds=0, only_missing=False,
                                                patches=["p120", "ref", "p106"]))
        self.assertEqual([(s["pid"], s["clip"]) for s in again["songs"]], [("p120", "other-2"), ("p106", "can-t-stop")])

    def test_record_all_flags_a_hot_take(self):
        self.probe_first()
        di = lm_fixtures.synthetic_di(1)
        self.guitar = di / abs(di).max() * 0.95                     # peaks at -0.4 dBFS
        song = self.result(self.lm.record_all(seconds=1, lead_seconds=0, patches=["p107"]))["songs"][0]
        self.assertGreater(song["peak_db"], -1.0)
        self.assertTrue(song["too_hot"])

    def test_record_all_skip(self):
        self.probe_first()
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(30)
        job = self.lm.record_all(seconds=30, lead_seconds=30)
        self.wait_phase("p107", "lead")
        self.lm.record_all_skip()                                  # ends the lead: no take for p107
        self.wait_phase("p106", "lead")
        self.assertEqual(len(self.job_now()["takes"]), 1)
        self.lm.stop()
        done = self.result(job)
        self.assertEqual([(s["pid"], s["clip"], s["skipped"]) for s in done["songs"]], [("p107", None, True)])
        self.assertTrue(done["stopped"])

        job = self.lm.record_all(seconds=30, lead_seconds=0, patches=["p107", "p106"])
        self.wait_phase("p107", "recording")
        self.lm.record_all_skip()                                  # ends the take: nothing kept
        self.wait_phase("p106", "recording")
        self.lm.record_all_skip()
        done = self.result(job)
        self.assertEqual([(s["pid"], s["clip"], s["skipped"]) for s in done["songs"]],
                         [("p107", None, True), ("p106", None, True)])
        self.assertEqual(self.clips(), {})
        self.assertIsNone(self.lm.patch("p107")["clip"])

    def test_record_all_redo(self):
        self.probe_first()
        job = self.lm.record_all(seconds=1, lead_seconds=1.5, patches=["p107", "p106"])
        self.wait_phase("p107", "lead")
        with self.assertRaises(PedalError) as ctx:                 # no take to record again yet
            self.lm.record_all_redo()
        self.assertEqual(str(ctx.exception), "there's no take to record again yet")
        self.wait_phase("p106", "lead")
        first = self.lm.patch("p107")["clip"]
        self.assertEqual(first, "are-you-gonna-be-my-girl")
        self.lm.record_all_redo()                                  # in p106's lead: p107 again
        self.wait_phase("p107", "lead")
        self.assertIsNone(self.lm.patch("p107")["clip"])
        self.assertFalse(os.path.exists(os.path.join(self.folder, "di", first + ".wav")))
        done = self.result(job)
        self.assertEqual([(s["pid"], s["clip"]) for s in done["songs"]],
                         [("p107", "are-you-gonna-be-my-girl"), ("p106", "can-t-stop")])

        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(30)
        job = self.lm.record_all(seconds=30, lead_seconds=0, only_missing=False, patches=["p120"])
        self.wait_phase("p120", "recording")
        self.wait_until(lambda: self.lm.gate.seconds > 0.5)
        old = self.lm.gate
        self.events.clear()
        self.lm.record_all_redo()                                  # mid take: the same song again
        self.wait_until(lambda: self.lm.gate is not old and self.job_now().get("phase") == "recording")
        self.lm.stop()
        done = self.result(job)
        self.assertEqual(done["songs"], [])
        self.assertTrue(done["stopped"])
        leads = [e for e in self.events if e["kind"] == "job" and e["job"] and e["job"]["phase"] == "lead"]
        self.assertEqual([e["job"]["pid"] for e in leads], ["p120"])
        self.assertIsNone(self.lm.patch("p120")["clip"])
        self.assertEqual(self.clips(), {"are-you-gonna-be-my-girl": self.clips()["are-you-gonna-be-my-girl"],
                                        "can-t-stop": self.clips()["can-t-stop"]})

    def test_record_all_stop_keeps_the_songs_done(self):
        self.probe_first()
        job = self.lm.record_all(seconds=1, lead_seconds=2)
        self.wait_phase("p106", "lead")
        self.assertIsNone(self.lm.stop()["job"])
        done = self.finish(job)
        self.assertIsNone(done["error"])
        self.assertEqual([(s["pid"], s["clip"]) for s in done["result"]["songs"]],
                         [("p107", "are-you-gonna-be-my-girl")])
        self.assertTrue(done["result"]["stopped"])
        self.assertEqual(done["notice"], "Record all stopped: 1 song, 0 too hot")
        self.assertEqual(self.lm.patch("p107")["clip"], "are-you-gonna-be-my-girl")
        self.assertIn("are-you-gonna-be-my-girl", self.clips())

    def test_record_all_redo_puts_the_old_di_back(self):
        self.probe_first()
        self.record("cant-stop", pid="p106")
        before = {k: self.lm.patch("p106")[k] for k in ("clip", "start_s", "seconds", "stomps")}
        job = self.lm.record_all(seconds=1, lead_seconds=1.5, only_missing=False, patches=["p106", "p120"])
        self.wait_phase("p120", "lead")
        self.assertEqual(self.lm.patch("p106")["clip"], "can-t-stop")
        self.lm.record_all_redo()                                  # in p120's lead: p106 again
        self.wait_phase("p106", "lead")
        self.assertEqual({k: self.lm.patch("p106")[k] for k in before}, before)
        self.assertNotIn("can-t-stop", self.clips())
        self.assertIn("cant-stop", self.clips())
        self.lm.stop()
        self.assertTrue(self.result(job)["stopped"])

    def test_record_all_redo_while_a_phone_plays_the_di(self):
        self.probe_first()
        job = self.lm.record_all(seconds=1, lead_seconds=1.5, patches=["p107", "p106"])
        self.wait_phase("p106", "lead")
        first = self.lm.patch("p107")["clip"]
        wav = os.path.join(self.folder, "di", first + ".wav")
        real_remove = os.remove

        def held(path, *args, **kwargs):                           # Windows: a reader holds the DI open
            if os.path.abspath(path) == os.path.abspath(wav):
                raise PermissionError(32, "The process cannot access the file", path)
            return real_remove(path, *args, **kwargs)

        with open(wav, "rb"), mock.patch("g3xn.levelmatch.os.remove", side_effect=held):
            self.lm.record_all_redo()                              # in p106's lead: p107 again
            self.wait_phase("p107", "lead")
            self.assertIsNone(self.lm.patch("p107")["clip"])
            done = self.result(job)
        self.assertEqual([(s["pid"], s["clip"]) for s in done["songs"]],
                         [("p107", "are-you-gonna-be-my-girl-2"), ("p106", "can-t-stop")])
        self.assertEqual(self.clips()[first]["song"], "Are You Gonna Be My Girl")   # left whole, with its .json

    def test_record_all_logs_the_marker(self):
        self.probe_first()
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(3)
        job = self.lm.record_all(seconds=2, lead_seconds=0, patches=["p107"])
        self.wait_until(lambda: self.job_now().get("phase") == "recording" and self.lm.gate.seconds > 0.5)
        self.vp.press(0)                                            # the marker, at chain position 1
        song = self.result(job)["songs"][0]
        self.assertEqual(len(self.clips()[song["clip"]]["marks"]), 1, self.clips()[song["clip"]])

    def test_record_all_on_the_split_rig(self):
        self.split_first()
        self.speed = 1
        job = self.lm.record_all(seconds=1, lead_seconds=0, patches=["p107"])
        self.wait_phase("p107", "recording")
        self.assertEqual(([c.name for c in self.vp.buffer.chain], self.vp.buffer.volume),
                         (["Comp", "MS 1959", "AnalogCho"], 0))
        song = self.result(job)["songs"][0]
        clip = self.clips()[song["clip"]]
        self.assertEqual((clip["setup"], clip["offset_db"], clip["song"]), ("split", 0.0, "Are You Gonna Be My Girl"))
        self.assertEqual(self.lm.patch("p107")["clip"], song["clip"])

    def test_record_all_logs_a_stomp_pressed_in_the_lead_in(self):
        self.split_first()
        self.speed = 1
        job = self.lm.record_all(seconds=1, lead_seconds=1.5, patches=["p107"])
        self.wait_phase("p107", "lead")
        self.wait_until(lambda: [c.name for c in self.vp.buffer.chain] == ["Comp", "MS 1959", "AnalogCho"])
        time.sleep(0.2)                                             # the push and its read-back are done
        self.vp.press(3)                                            # AnalogCho on, during the count-in
        song = self.result(job)["songs"][0]
        marks = self.clips()[song["clip"]]["marks"]
        self.assertEqual([(m["effect"], m["on"]) for m in marks][:1], [("AnalogCho", True)], marks)
        self.assertAlmostEqual(marks[0]["at_s"], 0.0, delta=0.3)
        self.assertIn({"at_s": marks[0]["at_s"], "effect": "AnalogCho", "on": True}, self.lm.patch("p107")["stomps"])

    def test_record_all_refusals(self):
        for call in (self.lm.record_all_skip, self.lm.record_all_redo):
            with self.assertRaises(PedalError) as ctx:
                call()
            self.assertEqual(str(ctx.exception), "Record all is not running")
        self.lm.set_rig(cable="aux")
        with self.assertRaises(PedalError) as ctx:
            self.lm.record_all()
        self.assertEqual(str(ctx.exception),
                         "the aux cable is plugged in: plug the guitar into the pedal, then press Guitar in")
        self.lm.set_rig(cable="guitar")
        with self.assertRaises(PedalError) as ctx:
            self.lm.record_all()
        self.assertEqual(str(ctx.exception), "probe the loop first: the marker is not checked yet")
        self.probe_first()
        for options, text in (({"seconds": 0}, "seconds is 1 to 240"), ({"lead_seconds": -1}, "lead_seconds is 0 to 60"),
                              ({"patches": ["p999"]}, "no patch 'p999' in the walk-through")):
            with self.assertRaises(ValueError) as ctx:
                self.lm.record_all(**options)
            self.assertEqual(str(ctx.exception), text)
        with self.assertRaises(PedalError) as ctx:
            self.lm.record_all(patches=["ref"])
        self.assertEqual(str(ctx.exception), "nothing to record: every song picked has a DI already "
                                             "(send only_missing=false to record them again)")
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(30)
        job = self.lm.record_all(seconds=30, lead_seconds=0)
        with self.assertRaises(PedalError) as ctx:
            self.lm.record_all()
        self.assertEqual(str(ctx.exception), "level match is busy (record_all): wait, or stop it first")
        self.lm.stop()
        self.finish(job)

    # --- probe and calibrate ---

    def test_probe_passes_on_a_clean_loop(self):
        self.lm.set_rig(cable="aux")
        job = self.lm.probe()
        self.assertEqual((job["kind"], job["patch"]), ("probe", None))
        self.wait_doing("playing")
        self.assertEqual(self.steps("p106")["calibrate"], "doing")
        probe = self.result(job)
        self.assertTrue(probe["passed"], probe["checks"])
        self.assertAlmostEqual(probe["delay_ms"], 79, delta=1)
        self.assertAlmostEqual(probe["marker_db"], 0, delta=0.2)
        self.assertIsNone(probe["mute_db"])
        self.assertEqual([c["name"] for c in probe["checks"]], ["delay", "gain", "echo", "clipping", "marker"])
        self.assertEqual({c["kind"] for c in probe["checks"]}, {"probe"})
        self.assertLess(probe["noise_db"], -70)
        self.assertLessEqual(len(probe["hum"]), 5)
        self.assertTrue(probe["levels"])
        for level in probe["levels"]:
            self.assertEqual(set(level), {"sent_db", "back_db", "gain_db", "snr_db", "echo_db", "clipped"})
            self.assertAlmostEqual(level["gain_db"], 0, delta=0.5)
        rig = self.rig()
        self.assertIsNotNone(rig["probed_at"])
        self.assertEqual(rig["checks"], probe["checks"])
        self.assertEqual(self.vp.buffer.chain[0].name, "Gt GEQ 7")
        self.assertFalse(self.vp.buffer.chain[0].enabled)          # the marker is off again

    def test_a_broken_loop_clears_the_last_probe(self):
        # Rig event E: the monitor knob at 0, then too high. The rig bar must not keep the old pass.
        import numpy as np
        self.lm.set_rig(cable="aux")
        self.assertTrue(self.result(self.lm.probe())["passed"])
        self.process = lambda x, patch: lm_fixtures.volume_gain(x, patch) * 0.0
        done = self.finish(self.lm.probe())
        self.assertEqual(done["error"], NOTHING_BACK)
        rig = self.rig()
        self.assertIsNone(rig["probed_at"])
        self.assertEqual([(c["kind"], c["name"], c["passed"], c["text"]) for c in rig["checks"]],
                         [("probe", "delay", False, NOTHING_BACK)])
        self.process = lambda x, patch: np.clip(lm_fixtures.volume_gain(x, patch) * 1000, -1.0, 1.0)
        probe = self.result(self.lm.probe())
        self.assertFalse(probe["passed"])
        self.assertIsNone(self.rig()["probed_at"])                 # Record waits for a probe that passes

    # --- the test tone ---

    def tone(self):
        """A test tone that ends without an error: its result (LmTone)."""
        tone = self.result(self.lm.tone())
        self.assertEqual(set(tone), {"sent_db", "back_db", "gain_db", "noise_db", "hum_db", "clipped", "verdict",
                                     "passed"})
        return tone

    def test_a_leftover_on_the_scratch_slot_stops_the_job_until_cleared(self):
        # Finding A: a patch g3xn did not put on the scratch slot (Cameron saved UTB v2 there by hand).
        self.vp.slots[150] = Patch.blank("UTB v2").encode()
        self.lm.set_rig(cable="aux")
        done = self.finish(self.lm.probe())
        self.assertEqual(done["error"], SCRATCH_TAKEN)
        self.assertIn(SCRATCH_TAKEN, [c["text"] for c in self.rig()["checks"]])
        cleared = self.lm.clear_scratch()
        self.assertEqual(cleared["cleared"], 150)
        self.assertEqual(Patch.load(cleared["kept"]).name, "UTB v2")          # write_patch kept the old patch
        self.assertTrue(cleared["kept"].startswith(self.vp.backup_root))      # the virtual pedal's own folder
        self.assertEqual(Patch.decode(self.vp.slots[150]).name, "Empty")
        state = self.lm.state()
        self.assertIsNone(state["last"])                                      # the error goes with the leftover
        self.assertNotIn(SCRATCH_TAKEN, [c["text"] for c in state["rig"]["checks"]])
        self.assertEqual(self.worker.names[150], "Empty")
        self.assertTrue(self.result(self.lm.probe())["passed"])

    def test_clear_the_scratch_slot_while_the_pedal_sits_on_it(self):
        self.vp.slots[150] = Patch.blank("UTB v2").encode()
        self.worker.submit("to 150", lambda pedal: pedal.select(150)).result(10)
        cleared = self.lm.clear_scratch()
        self.assertEqual(Patch.load(cleared["kept"]).name, "UTB v2")
        self.assertEqual(Patch.decode(self.vp.slots[150]).name, "Empty")
        self.assertEqual(self.worker.submit("where", lambda pedal: pedal.current()).result(10), 150)

    def test_clear_the_scratch_slot_is_refused_while_busy_or_locked(self):
        self.speed = 1                                            # the tone plays in real time: 2 s
        job = self.lm.tone()
        self.wait_doing("playing the test tone")
        with self.assertRaises(PedalError) as ctx:
            self.lm.clear_scratch()
        self.assertEqual(str(ctx.exception), "level match is busy (tone): wait, or stop it first")
        self.lm.stop(keep=False)
        self.finish(job)

        def locked(slot):
            raise PedalError("slot %d holds UTB (Ghost) in HALOWEEN, which is locked for the show" % slot)
        self.vp.slots[150] = Patch.blank("UTB v2").encode()
        with self.assertRaises(PedalError) as ctx:
            self.lm.clear_scratch(check=locked)
        self.assertTrue(str(ctx.exception).startswith("slot 150 holds UTB"))
        self.assertEqual(Patch.decode(self.vp.slots[150]).name, "UTB v2")     # nothing written
        self.assertIsNone(self.lm.busy())

    def test_tone_says_the_loop_works(self):
        # Rig event E: a check of the loop that needs no cable, no probe and no queue.
        before = copy.deepcopy(self.rig())
        self.assertIsNone(self.lm.state()["cable"])
        job = self.lm.tone()
        self.assertEqual((job["kind"], job["patch"]), ("tone", None))
        self.wait_doing("playing the test tone")
        self.assertNotIn("doing", self.steps("p107").values())     # the tone works on no plan step
        tone = self.result(job)
        self.assertEqual(tone["sent_db"], -20.0)
        self.assertAlmostEqual(tone["gain_db"], 0.0, delta=0.1)
        self.assertAlmostEqual(tone["back_db"], -20.0, delta=0.1)
        self.assertEqual((tone["verdict"], tone["passed"]), ("the tone came back at %+.1f dB: the loop works"
                                                             % tone["gain_db"], True))
        self.assertLess(tone["noise_db"], -70)
        self.assertLess(tone["hum_db"], -80)
        self.assertEqual(self.vp.buffer.chain[0].name, "Gt GEQ 7")  # the DI patch, as the probe plays
        self.assertEqual(self.rig(), before)                        # no probe, calibrate or check changes

    def test_tone_says_nothing_came_back(self):
        self.process = self.gain(-200.0)                            # the monitor knob at 0
        tone = self.tone()
        self.assertEqual((tone["verdict"], tone["passed"]), ("nothing came back: check the aux cable, the pedal "
                                                             "output, and that channel's monitor knob", False))
        self.assertLess(tone["noise_db"], -70)                      # the numbers stay, unlike a failed probe
        self.assertLess(tone["back_db"], -100)
        self.assertEqual(self.rig()["checks"], [])

    def test_tone_says_the_loop_is_too_loud(self):
        import numpy as np
        self.process = self.gain(19.0)                              # the monitor knob too high
        tone = self.tone()
        self.assertAlmostEqual(tone["gain_db"], 19.0, delta=0.1)
        self.assertEqual((tone["verdict"], tone["passed"]),
                         ("it came back %+.1f dB louder than sent: turn that channel's monitor knob down to where the "
                          "loop is near 0 dB" % tone["gain_db"], False))
        self.process = lambda x, patch: np.clip(lm_fixtures.volume_gain(x, patch) * 100, -1.0, 1.0)
        tone = self.tone()
        self.assertGreater(tone["clipped"], 0)
        self.assertTrue(tone["verdict"].startswith("it came back +"), tone["verdict"])

    def test_tone_says_turn_the_guitar_down(self):
        self.noise_db = -50.0                                       # the guitar's volume up on the split rig
        self.lm.set_rig(setup="split")
        tone = self.tone()
        self.assertAlmostEqual(tone["noise_db"], -50, delta=1)
        self.assertEqual((tone["verdict"], tone["passed"]),
                         ("noise at %.0f dBFS: turn the guitar volume to 0" % tone["noise_db"], False))
        self.assertEqual((self.vp.buffer.chain, self.vp.buffer.volume), ([], 100))   # the Empty patch at volume 100

    def test_a_gain_past_20_db_is_refused_in_plain_words(self):
        self.probe_first()
        self.record("a")
        self.lm.set_rig(cable="aux")
        self.process = self.gain(-30.0)                            # a monitor send almost at 0
        done = self.finish(self.lm.calibrate(clip="a", start_s=0.0, seconds=0.0))
        self.assertEqual(done["error"], "the return comes back -30 dB from the DI, past the 20 dB the playback "
                                        "gain makes up: turn that mixer channel up, then try again")
        rig = self.rig()
        self.assertEqual((rig["playback_gain_db"], rig["calibrated_at"]), (0.0, None))
        self.assertEqual([(c["name"], c["passed"]) for c in rig["checks"] if c["kind"] == "calibrate"],
                         [("level", False)])

    def test_calibrate_solves_gain_and_checks_marker(self):
        self.process = self.gain(-1.0)
        self.probe_first()
        self.record("a")
        self.lm.set_rig(cable="aux")
        calibration = self.result(self.lm.calibrate())             # the newest clip, from 5 s for 15 s
        self.assertEqual((calibration["clip"], calibration["solve"]), ("a", "gain"))
        self.assertAlmostEqual(calibration["playback_gain_db"], 1.0, delta=0.1)
        self.assertEqual(calibration["offset_db"], 0.0)
        self.assertAlmostEqual(calibration["marker_db"], 0, delta=0.2)
        self.assertAlmostEqual(calibration["baseline_slope"], 1.0, delta=0.03)
        self.assertAlmostEqual(calibration["delay_ms"], 79, delta=1)
        self.assertLess(calibration["null_db"], -10)
        self.assertTrue(calibration["passed"], calibration["checks"])
        self.assertEqual([c["name"] for c in calibration["checks"]],
                         ["level", "clipping", "response", "null", "marker"])
        self.assertEqual({(c["kind"], c["passed"]) for c in calibration["checks"]}, {("calibrate", True)})
        for path in (calibration["take"], calibration["plots"]["eq"]):
            self.assertTrue(os.path.isfile(path), path)
        rig = self.rig()
        self.assertEqual((rig["playback_gain_db"], rig["offset_db"], rig["baseline_slope"]),
                         (calibration["playback_gain_db"], 0.0, calibration["baseline_slope"]))
        self.assertIsNotNone(rig["calibrated_at"])
        self.assertEqual(self.steps("p107")["calibrate"], "done")
        self.assertFalse(self.vp.buffer.chain[0].enabled)          # the marker is off again

    def test_calibrate_offset_keeps_gain(self):
        self.process = self.gain(-1.0)
        self.ready()
        self.process = self.gain(-4.0)
        calibration = self.result(self.lm.calibrate())
        self.assertEqual(calibration["solve"], "offset")
        self.assertAlmostEqual(calibration["playback_gain_db"], 1.0, delta=0.1)
        self.assertAlmostEqual(calibration["offset_db"], 3.0, delta=0.1)
        rig = self.rig()
        self.assertAlmostEqual(rig["playback_gain_db"], 1.0, delta=0.1)
        self.assertAlmostEqual(rig["offset_db"], 3.0, delta=0.1)

    def test_a_failed_gain_solve_keeps_nothing(self):
        # Rig event E: a monitor send set too high clips the return. The failed solve must not stick.
        import numpy as np
        self.probe_first()
        self.record("a")
        self.lm.set_rig(cable="aux")
        self.process = lambda x, patch: np.clip(lm_fixtures.volume_gain(x, patch) * 10 ** (12 / 20), -1.0, 1.0)
        failed = self.result(self.lm.calibrate(clip="a", start_s=0.0, seconds=0.0))
        self.assertFalse(failed["passed"])
        self.assertEqual(failed["solve"], "gain")
        rig = self.rig()
        self.assertEqual((rig["playback_gain_db"], rig["offset_db"], rig["calibrated_at"]), (0.0, 0.0, None))
        self.assertTrue([c for c in rig["checks"] if c["kind"] == "calibrate" and not c["passed"]], rig["checks"])
        self.assertEqual(self.steps("p107")["calibrate"], "todo")
        self.process = self.gain(-1.0)
        again = self.result(self.lm.calibrate(clip="a", start_s=0.0, seconds=0.0))   # no solve named: gain again
        self.assertEqual(again["solve"], "gain")
        self.assertTrue(again["passed"], again["checks"])
        self.assertAlmostEqual(self.rig()["playback_gain_db"], 1.0, delta=0.1)

    def test_a_failed_offset_solve_keeps_the_last_good_numbers(self):
        self.process = self.gain(-1.0)
        self.ready()
        good = self.rig()
        self.process = lambda x, patch: lm_fixtures.volume_gain(x, patch) * 0.0     # nothing comes back
        done = self.finish(self.lm.calibrate(clip="a", start_s=0.0, seconds=0.0))
        self.assertEqual(done["error"], NOTHING_BACK)
        rig = self.rig()
        self.assertEqual([rig[k] for k in ("playback_gain_db", "offset_db", "calibrated_at")],
                         [good[k] for k in ("playback_gain_db", "offset_db", "calibrated_at")])
        self.assertEqual([(c["name"], c["passed"]) for c in rig["checks"] if c["kind"] == "calibrate"],
                         [("level", False)])
        self.assertEqual(self.steps("p107")["calibrate"], "todo")       # Play through waits for a passed calibrate

    def test_a_gain_solve_on_an_offset_clip_keeps_the_scale(self):
        self.ready()
        first = self.measure()["measure"]
        self.dial = 10 ** (-4 / 20)
        self.result(self.lm.calibrate(clip="a", start_s=0.0, seconds=0.0))      # offset +4
        self.lm.set_rig(cable="guitar")
        self.record("b")                                                      # recorded at offset +4
        self.lm.set_rig(cable="aux")
        calibration = self.result(self.lm.calibrate(clip="b", start_s=0.0, seconds=0.0, solve="gain"))
        self.assertTrue(calibration["passed"], calibration["checks"])
        clips = self.clips()
        self.assertAlmostEqual(clips["a"]["offset_db"], 0.0, delta=0.01)
        self.assertAlmostEqual(clips["b"]["offset_db"], 4.0, delta=0.1)
        self.assertAlmostEqual(self.rig()["offset_db"], 4.0, delta=0.1)
        self.assertAlmostEqual(self.rig()["playback_gain_db"], 0.0, delta=0.1)
        second = self.measure()["measure"]
        self.assertEqual(second["clip"], "b")
        self.assertAlmostEqual(second["metrics"]["loudness_lufs"], first["metrics"]["loudness_lufs"], delta=0.2)

    def test_clip_offset_keeps_levels_across_the_dial(self):
        self.ready()
        first = self.measure()["measure"]
        self.dial = 10 ** (-4 / 20)
        calibration = self.result(self.lm.calibrate(clip="a", start_s=0.0, seconds=0.0))
        self.assertEqual(calibration["solve"], "offset")
        self.assertAlmostEqual(calibration["offset_db"], 4.0, delta=0.1)
        self.lm.set_rig(cable="guitar")
        self.assertAlmostEqual(self.record("b")["offset_db"], 4.0, delta=0.1)
        self.lm.set_rig(cable="aux")
        second = self.measure()["measure"]
        self.assertEqual(second["clip"], "b")
        self.assertAlmostEqual(second["metrics"]["vs_di"]["level_db"], 6.0, delta=0.2)
        self.assertAlmostEqual(second["metrics"]["loudness_lufs"], first["metrics"]["loudness_lufs"], delta=0.2)
        self.dial = 10 ** (-8 / 20)
        self.lm.set_rig(cable="guitar")
        self.record("c", pid="p106")
        self.lm.set_rig(cable="aux")
        self.result(self.lm.calibrate(start_s=0.0, seconds=0.0))   # the newest clip: c
        clips = self.clips()
        self.assertIn(UNKNOWN_DIAL, clips["c"]["problems"])
        self.assertNotIn(UNKNOWN_DIAL, clips["a"]["problems"])

    # --- measuring versions ---

    def test_measure_v1_reads_patch_gain(self):
        self.ready()
        version = self.measure()
        self.assertEqual((version["n"], version["label"]), (1, "v1 as backed up"))
        measure = version["measure"]
        self.assertEqual(set(measure["metrics"]), METRICS)
        self.assertAlmostEqual(measure["metrics"]["vs_di"]["level_db"], 6.0, delta=0.2)
        self.assertAlmostEqual(measure["metrics"]["delay_ms"], 79, delta=1)
        self.assertEqual(measure["metrics"]["drift_ms"], 0.0)               # a clip under 12 s
        self.assertEqual([b["hz"] for b in measure["metrics"]["eq_vs_di"]], [63, 125, 250, 500, 1000, 2000, 4000, 8000])
        self.assertEqual(len(measure["spectrum"]), 61)
        self.assertEqual((measure["clip"], measure["start_s"]), ("a", 0.0))
        self.assertIsNone(measure["deltas"]["vs_previous"])
        self.assertTrue(os.path.isfile(measure["take"]))
        self.assertEqual(self.steps("p107")["baseline"], "done")
        self.assertEqual(self.lm.patch("p107")["versions"][0]["measure"], measure)

    def test_new_version_from_changes_keeps_hidden_knobs(self):
        self.ready()
        self.measure()
        v2 = self.measure(from_version=1, volume=100, why="as loud as UTB")
        self.assertEqual((v2["n"], v2["label"], v2["changed"], v2["why"], v2["source"]),
                         (2, "v2", ["Patch volume 106 → 100"], "as loud as UTB", "app"))
        self.assertAlmostEqual(v2["measure"]["deltas"]["vs_previous"]["loudness_lu"], -6.0, delta=0.2)
        expected = Patch.decode(self.version_bytes("p107", 1))
        expected.volume = 100
        self.assertEqual(self.version_bytes("p107", 2), expected.encode())
        v3 = self.measure(from_version=2, changes=[{"effect": "Comp", "knob": "Sense", "value": 9},
                                                   {"effect": "cho", "on": True}], source="claude")
        self.assertEqual((v3["changed"], v3["source"]), (["Comp Sense 6 → 9", "AnalogCho off → on"], "claude"))
        refusals = [({"version": 1, "from_version": 1}, "give one of version, from_version or tone"),
                    ({"from_version": 1, "changes": [{"effect": "Delay", "on": True}]},
                     "this patch has no Delay (it has Comp, MS 1959, AnalogCho)"),
                    ({"version": 9}, "p107 has no version 9")]
        for body, text in refusals:
            with self.assertRaises(ValueError) as ctx:
                self.lm.measure("p107", **body)
            self.assertEqual(str(ctx.exception), text)
        self.assertEqual(len(self.lm.patch("p107")["versions"]), 3)

    def test_measure_with_a_label(self):
        self.ready()
        with self.assertRaises(ValueError) as ctx:
            self.lm.measure("p107", from_version=1, volume=100, label="  ")
        self.assertEqual(str(ctx.exception), "a label is 1 to 24 characters")
        self.assertIsNone(self.lm.job()["job"])                             # refused before anything plays
        v1 = self.measure(label="Your patch")                                 # a measure again labels that version
        self.assertEqual((v1["n"], v1["label"], v1["tag"]), (1, "v1 as backed up", "Your patch"))
        v2 = self.measure(from_version=1, volume=100, label="Softer")
        self.assertEqual((v2["n"], v2["label"], v2["tag"]), (2, "v2", "Softer"))
        v3 = self.measure(from_version=1, volume=110, label="softer")         # the label moves to the new one
        self.assertEqual(v3["tag"], "softer")
        self.assertEqual([(v["n"], v["tag"]) for v in self.lm.patch("p107")["versions"]],
                         [(1, "Your patch"), (2, None), (3, "softer")])
        self.assertIsNone(self.measure(from_version=1, volume=90)["tag"])  # no label: none

    def test_a_label_changed_while_a_measure_runs_stays(self):
        self.ready()
        submit, changes = self.lm.submit, [{"label": "Bolder"}, {"label": None}]

        def relabel(label, fn, touches=()):          # Cameron moves the label on his phone mid-measure
            if changes:
                self.lm.label_version("p107", 1, **changes[0])
            return submit(label, fn, touches)
        self.lm.submit = relabel
        for change in list(changes):
            with self.subTest(change=change):
                self.assertEqual(self.measure(version=1, label="Your patch")["tag"], change["label"])
                changes.pop(0)
        self.assertEqual(self.measure(version=1, label="Your patch")["tag"], "Your patch")   # nobody moved it

    def test_compressor_reads_as_squash(self):
        self.ready()
        version = self.measure(from_version=1, changes=[{"effect": "Comp", "on": True}])
        self.assertEqual(version["changed"], ["Comp off → on"])
        squash = version["measure"]["metrics"]["squash"]
        self.assertAlmostEqual(squash["slope"], 0.5, delta=0.05)
        self.assertAlmostEqual(squash["vs_empty"], 2.0, delta=0.2)

    def test_stomps_replay_on_time_and_reset(self):
        self.guitar = lm_fixtures.synthetic_di(3)
        self.ready()
        self.lm.set_patch("p107", stomps=[{"at_s": 1.0, "effect": "AnalogCho", "on": True}])
        self.speed = 1
        stomps = self.measure()["measure"]["stomps"]
        self.assertEqual([(s["at_s"], s["effect"], s["on"]) for s in stomps], [(1.0, "AnalogCho", True)])
        self.assertAlmostEqual(stomps[0]["landed_s"], 1.0, delta=0.3)
        self.assertFalse(self.on("AnalogCho"))                     # back as v1 stores it

    def test_clipping_is_a_problem(self):
        self.ready()
        self.process = self.gain(40.0)
        measure = self.measure()["measure"]
        clipped = measure["metrics"]["clipped"]
        self.assertGreater(clipped, 0)
        self.assertIsNone(measure["metrics"]["squash"])
        self.assertIn("the recording side clipped %d samples: turn the monitor dial down, then calibrate again "
                      "(recorder offset)" % clipped, measure["problems"])

    def test_reference_and_gap(self):
        self.ready(clip="strum", pid="ref")
        self.measure("ref")
        reference = self.lm.state()["reference"]
        self.assertEqual((reference["patch"], reference["version"], reference["clip"]), ("ref", 1, "strum"))
        self.measure("ref", from_version=1, volume=100)                    # ref v2: nobody approved it
        self.assertEqual(self.lm.state()["reference"], reference)
        self.lm.set_patch("p107", clip="strum")
        measure = self.measure()["measure"]
        gap = measure["metrics"]["vs_reference_lu"]
        self.assertAlmostEqual(gap, measure["metrics"]["loudness_lufs"] - reference["loudness_lufs"], delta=0.01)
        self.assertEqual(measure["deltas"]["vs_reference"]["loudness_lu"], gap)
        self.assertEqual(self.lm.patch("p107")["loudness_gap_lu"], gap)
        self.lm.decide("ref", "approve", 2, "", "app")
        after = self.lm.state()["reference"]
        self.assertEqual(after["version"], 2)
        p107 = self.lm.patch("p107")
        moved = p107["versions"][0]["measure"]["metrics"]["vs_reference_lu"]
        self.assertAlmostEqual(moved, measure["metrics"]["loudness_lufs"] - after["loudness_lufs"], delta=0.01)
        self.assertNotAlmostEqual(moved, gap, delta=0.5)
        self.assertEqual(p107["loudness_gap_lu"], moved)
        session = read(os.path.join(self.folder, "session.json"))
        self.assertNotIn("vs_reference_lu", session)
        self.assertNotIn("loudness_gap_lu", session)

    def test_lost_audio_is_a_problem_and_fails_a_calibrate(self):
        self.ready()

        def lossy(output, input):
            loop = self.make_loop(output, input)
            playrec = loop.playrec

            def losing(*args, **kw):
                rec = playrec(*args, **kw)
                loop.dropped = 2
                return rec
            loop.playrec = losing
            return loop
        self.lm.sound = lossy
        measure = self.measure()["measure"]
        self.assertIn("the sound devices lost 2 blocks of audio during the take: measure again", measure["problems"])
        done = self.finish(self.lm.calibrate(clip="a", start_s=0.0, seconds=0.0))
        self.assertEqual(done["error"], "the sound devices lost 2 blocks of audio during the take: calibrate again")
        self.assertEqual(self.steps("p107")["calibrate"], "todo")

    def test_a_stomp_that_never_lands_is_a_problem(self):
        import concurrent.futures
        self.guitar = lm_fixtures.synthetic_di(3)
        self.ready()
        self.lm.set_patch("p107", stomps=[{"at_s": 1.0, "effect": "AnalogCho", "on": True},
                                          {"at_s": 2.0, "effect": "AnalogCho", "on": False}])
        submit = self.lm.submit

        def refusing(label, fn, touches=()):
            if label != "level match: a stomp":
                return submit(label, fn, touches)
            future = concurrent.futures.Future()
            future.set_exception(RuntimeError("the pedal did not answer"))    # not a PedalError
            return future
        self.lm.submit = refusing
        self.speed = 1
        measure = self.measure()["measure"]
        self.assertEqual([s["landed_s"] for s in measure["stomps"]], [None, None])
        self.assertIn("AnalogCho on at 1.0 s did not land: measure again", measure["problems"])
        self.assertIn("AnalogCho off at 2.0 s did not land: measure again", measure["problems"])
        self.assertFalse([p for p in measure["problems"] if p.startswith("the pedal left")], measure["problems"])

    def test_switching_patch_mid_measure_skips_stomps(self):
        self.guitar = lm_fixtures.synthetic_di(3)
        self.ready()
        self.lm.set_patch("p107", stomps=[{"at_s": 2.0, "effect": "AnalogCho", "on": True}])
        before = self.vp.slots[1]
        self.speed = 1
        job = self.lm.measure("p107")
        self.played(1.0)
        self.vp.stomp(1)                                            # a footswitch patch change
        measure = self.result(job)["measure"]
        self.assertIsNone(measure["stomps"][0]["landed_s"])
        self.assertTrue([p for p in measure["problems"] if p.startswith("the pedal left the scratch slot at")],
                        measure["problems"])
        self.assertEqual(self.vp.slots[1], before)
        self.assertEqual(self.vp.current, 1)

    def test_push_is_read_back(self):
        self.ready()
        self.measure()
        self.vp.live_edits_work = False
        seen, process = [], self.process
        self.process = lambda x, patch: (seen.append(patch), process(x, patch))[1]
        self.measure(from_version=1, changes=[{"effect": "Comp", "knob": "Sense", "value": 9}])
        self.assertTrue(same_sound(seen[0], Patch.decode(self.version_bytes("p107", 2))))

    def test_scratch_change_mid_take_is_problem_7(self):
        self.guitar = lm_fixtures.synthetic_di(3)
        self.ready()
        self.speed = 1
        job = self.lm.measure("p107")
        self.played(1.0)
        self.vp.press(3)                                            # AnalogCho, at raw chain position 3
        measure = self.result(job)["measure"]
        self.assertIn("the scratch slot changed during the take: measure again", measure["problems"])
        self.assertFalse(self.on("AnalogCho"))                     # the reset put it back

    def test_plots_and_wave_and_spectrum(self):
        self.ready(pid="ref")
        self.measure("ref")
        self.lm.set_patch("p107", clip="a", start_s=1.0, seconds=4.0)
        measure = self.measure()["measure"]
        self.assertEqual(measure["plots"]["wave"], os.path.join(self.folder, "plots", "p107-v1-wave.png"))
        for path in (measure["plots"]["wave"], measure["plots"]["eq"], measure["take"]):
            self.assertTrue(os.path.isfile(path), path)
        self.assertEqual((measure["start_s"], measure["seconds"]), (1.0, 4.0))
        wave = self.lm.wave("p107", version=1, columns=500)
        self.assertEqual((wave["start_s"], wave["seconds"], wave["columns"]), (1.0, 4.0, 500))
        for track in ("di", "take"):
            self.assertEqual([len(wave[track][k]) for k in ("min", "max", "rms")], [500] * 3)
        only_di = self.lm.wave("p107")
        self.assertIsNone(only_di["take"])
        self.assertEqual(len(only_di["di"]["max"]), 1000)
        spectrum = self.lm.spectrum("p107")
        self.assertEqual(len(spectrum["hz"]), 61)
        self.assertEqual([(c["label"], c["version"]) for c in spectrum["curves"]],
                         [("DI", None), ("v1", 1), ("Reference", 1)])
        for curve in spectrum["curves"]:
            self.assertEqual(len(curve["db"]), 61)
        refusals = [(lambda: self.lm.spectrum("p106", versions=[1]), "p106 v1 has no measure yet"),
                    (lambda: self.lm.wave("p107", columns=50), "columns is 100 to 4000")]
        for call, text in refusals:
            with self.assertRaises(ValueError) as ctx:
                call()
            self.assertEqual(str(ctx.exception), text)

    # --- listen, save, stop, busy ---

    def test_listen_measures_live_playing(self):
        self.ready(clip="strum", pid="ref")
        self.measure("ref")
        self.lm.set_rig(cable="guitar")
        self.guitar = lm_fixtures.synthetic_di(3)
        before = len(self.events)
        listen = self.result(self.lm.listen("p107", seconds=5, quiet_seconds=0.5))
        self.assertEqual((listen["n"], listen["version"]), (1, 1))
        self.assertEqual(set(listen["levels"]), {"loudness_lufs", "vu_db", "vu_top_db", "peak_db", "peak_raw_db",
                                                 "crest_db", "clipped", "offset_db"})
        reference = self.lm.state()["reference"]
        self.assertAlmostEqual(listen["vs_reference_lu"],
                               listen["levels"]["loudness_lufs"] - reference["loudness_lufs"], delta=0.01)
        self.assertEqual(len(listen["spectrum"]), 61)
        self.assertTrue(os.path.isfile(listen["take"]))
        self.assertTrue(0 < listen["seconds"] <= 5, listen["seconds"])
        self.assertEqual(self.lm.patch("p107")["listens"], [listen])
        levels = [e for e in self.events[before:] if e["kind"] == "level"]
        self.assertTrue(levels)
        self.assertEqual([e["marks"] for e in levels], [[]] * len(levels))

    def test_save_writes_version_bytes_and_keeps_old(self):
        self.ready()
        self.measure(from_version=1, volume=100)
        self.lm.decide("p107", "approve", 2, "", "app")
        saved = self.lm.save("p107", slot=2)
        self.assertEqual((saved["saved"], saved["slot"]), ("AYGBMG", 2))
        stored = self.worker.submit("reading slot 2", lambda pedal: pedal.read_raw(2)).result(timeout=5)
        self.assertTrue(same_patch_bytes(stored, self.version_bytes("p107", 2)))
        self.assertEqual(self.vp.current, 2)
        with self.assertRaises(PedalError) as ctx:
            self.lm.save("p107", slot=2)
        self.assertEqual(str(ctx.exception), "slot 2 holds 'AYGBMG'. Ask the user before replacing it, then call "
                                             "again with replace=true (or pick an Empty slot).")
        saved = self.lm.save("p107", slot=2, replace=True)
        self.assertEqual(Patch.load(saved["kept"]).name, "AYGBMG")
        self.assertEqual(self.lm.patch("p107")["status"], "saved")

    def test_a_job_waits_while_a_save_writes(self):
        self.ready()
        self.lm.decide("p107", "approve", 1, "", "app")
        submit, writing, go = self.lm.submit, threading.Event(), threading.Event()

        def slow(label, fn, touches=()):
            if label.startswith("saving"):
                writing.set()
                go.wait(10)
            return submit(label, fn, touches)
        self.lm.submit = slow
        saving = threading.Thread(target=lambda: self.lm.save("p107", slot=2))
        saving.start()
        self.addCleanup(saving.join)
        self.addCleanup(go.set)
        writing.wait(10)
        self.assertEqual(self.lm.busy(), "save")
        with self.assertRaises(PedalError) as ctx:
            self.lm.probe()
        self.assertEqual(str(ctx.exception), "level match is busy (save): wait, or stop it first")
        go.set()
        saving.join(10)
        self.assertIsNone(self.lm.busy())

    def test_stop_ends_a_job(self):
        self.ready()
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(30)
        self.lm.set_rig(cable="guitar")
        job = self.lm.listen("p107", seconds=60)
        self.wait_doing("recording")
        self.lm.stop(keep=False)
        self.assertEqual(self.finish(job)["error"], "stopped")
        self.assertEqual(self.lm.patch("p107")["listens"], [])

        job = self.lm.record("kept", pid="p106", min_seconds=20)
        self.wait_doing("recording")
        time.sleep(0.5)
        self.assertIsNone(self.lm.stop()["job"])                   # keep is the default
        clip = self.result(job)
        self.assertEqual(clip["name"], "kept")
        self.assertGreater(clip["seconds"], 0.3)
        self.assertEqual(self.lm.patch("p106")["clip"], "kept")

        self.lm.set_patch("p107", stomps=[{"at_s": 0.5, "effect": "AnalogCho", "on": True}])
        self.lm.set_rig(cable="aux")
        job = self.lm.measure("p107")
        self.wait_until(lambda: self.on("AnalogCho"))
        self.lm.stop()
        self.assertEqual(self.finish(job)["error"], "stopped")
        self.assertFalse(self.on("AnalogCho"))                     # the reset runs in finally
        self.assertIsNone(self.lm.patch("p107")["versions"][0]["measure"])

    def test_busy_refuses_a_second_job(self):
        self.ready()
        self.lm.decide("p107", "approve", 1, "", "app")
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(30)
        self.lm.set_rig(cable="guitar")
        job = self.lm.listen("p107", seconds=60)
        self.assertEqual(self.lm.busy(), "listen")
        calls = [lambda: self.lm.listen("p107"), self.lm.probe, lambda: self.lm.save("p107", slot=2),
                 lambda: self.lm.set_rig(cable="aux"), lambda: self.lm.set_patch("p107", song="x"),
                 lambda: self.lm.build_queue(self.backup, GIG, replace=True)]
        for call in calls:
            with self.assertRaises(PedalError) as ctx:
                call()
            self.assertEqual(str(ctx.exception), "level match is busy (listen): wait, or stop it first")
        self.assertEqual(self.lm.set_patch("p106", song="Can't Stop (live)")["song"], "Can't Stop (live)")
        self.assertNotIn("doing", self.steps("p107").values())     # a listen works on no plan step
        self.lm.stop(keep=False)
        self.finish(job)
        self.assertIsNone(self.lm.busy())

    # --- the split rig ---

    def test_split_gates(self):
        self.lm.set_rig(setup="split")
        with self.assertRaises(ValueError) as ctx:
            self.lm.record("x")
        self.assertEqual(str(ctx.exception), "the split rig records a DI for one patch: send patch")
        with self.assertRaises(PedalError) as ctx:
            self.lm.record("x", pid="p107")
        self.assertEqual(str(ctx.exception), "probe the loop first: the mute is not checked yet")
        probe = self.result(self.lm.probe())                        # the split rig has no cable to say
        self.assertTrue(probe["passed"], probe["checks"])
        # Rig event C: no Hi-Z gain yet. An offset solve waits for the playback level, and a calibrate by gain
        # waits only for a take: Record needs no Hi-Z gain, because the take comes first.
        with self.assertRaises(PedalError) as ctx:
            self.lm.calibrate(solve="offset")
        self.assertEqual(str(ctx.exception), "set the playback level first: measure the Hi-Z gain, or calibrate "
                                             "with solve gain")
        for call in (self.lm.calibrate, lambda: self.lm.calibrate(solve="gain")):
            with self.assertRaises(PedalError) as ctx:
                call()
            self.assertEqual(str(ctx.exception), "record a DI on the split rig first: calibrate plays one")
        with self.assertRaises(PedalError) as ctx:
            self.lm.listen("p107")
        self.assertEqual(str(ctx.exception), "Listen needs the guitar in the pedal: switch the rig to one cable")
        self.lm.set_rig(setup="swap")
        with self.assertRaises(PedalError) as ctx:
            self.lm.hiz()
        self.assertEqual(str(ctx.exception), "the Hi-Z gain is for the split rig: switch the rig to two channels")

    def test_split_probe_checks_the_mute(self):
        self.lm.set_rig(setup="split")
        self.process = lambda x, patch: x * self.dial                # a pedal that ignores patch volume
        probe = self.result(self.lm.probe())
        self.assertAlmostEqual(probe["mute_db"], 0, delta=0.2)
        self.assertEqual([(c["name"], c["passed"]) for c in probe["checks"] if c["name"] == "mute"], [("mute", False)])
        self.assertFalse(probe["passed"])
        self.assertIsNone(self.rig()["probed_at"])
        self.process = self.gain(0.0)
        probe = self.result(self.lm.probe())
        self.assertTrue(probe["passed"], probe["checks"])
        self.assertEqual([c["name"] for c in probe["checks"]], ["delay", "gain", "echo", "clipping", "mute"])
        self.assertIsNone(probe["marker_db"])
        self.assertLess(probe["mute_db"], -40)
        self.assertIsNotNone(self.rig()["probed_at"])
        self.assertEqual((self.vp.buffer.chain, self.vp.buffer.volume), ([], 100))   # the Empty patch at volume 100

    def test_hiz_gain_sets_the_playback_gain(self):
        self.hiz = lambda x: x * 2 * self.dial
        self.lm.set_rig(setup="split")
        self.lm.session["rig"].update(calibrated_at=1.0, loop_db=0.0, dial_at=1.0)
        self.aux = "hiz"
        job = self.lm.hiz()
        self.wait_doing("playing")
        self.assertEqual(self.vp.buffer.volume, 0)                  # the pedal channel stays silent
        hiz = self.result(job)
        self.assertTrue(hiz["passed"], hiz["checks"])
        self.assertAlmostEqual(hiz["gain_db"], 6.02, delta=0.1)
        self.assertAlmostEqual(hiz["delay_ms"], 79, delta=1)
        self.assertEqual([c["name"] for c in hiz["checks"]], ["gain", "clipping", "snr"])
        self.assertEqual({(c["kind"], c["passed"]) for c in hiz["checks"]}, {("hiz", True)})
        rig = self.rig()
        self.assertAlmostEqual(rig["hiz_gain_db"], 6.02, delta=0.1)
        self.assertAlmostEqual(rig["playback_gain_db"], -6.02, delta=0.1)
        self.assertIsNotNone(rig["hiz_at"])
        self.assertEqual([rig[k] for k in ("calibrated_at", "loop_db", "dial_at")], [None] * 3)
        self.assertEqual([c for c in rig["checks"] if c["kind"] == "hiz"], hiz["checks"])
        self.assertEqual(self.vp.buffer.volume, 100)                # the Empty patch is back at volume 100

    def test_hiz_with_the_aux_in_the_pedal_fails(self):
        self.hiz = lambda x: x * 2 * self.dial
        self.lm.set_rig(setup="split")
        done = self.finish(self.lm.hiz())                           # self.aux is "pedal"
        self.assertEqual(done["error"], "nothing came back through the Hi-Z channel: plug the aux into the Hi-Z "
                                        "channel, not the pedal")
        self.assertIsNone(done["result"])
        self.assertIsNone(self.rig()["hiz_at"])
        self.assertEqual(self.vp.buffer.volume, 100)

    def test_hiz_gain_differs_by_level_fails(self):
        import numpy as np
        self.split_first()
        before = {k: self.rig()[k] for k in ("hiz_at", "hiz_gain_db", "playback_gain_db")}

        def squashing(x):
            """+6 dB, squashed 2:1 above -30 dBFS."""
            y = np.asarray(x, "float64") * 2
            level = 20 * np.log10(max(float(np.sqrt(np.mean(np.square(y)))), 1e-12))
            return y * 10 ** (-(level + 30) / 2 / 20) if level > -30 else y
        self.hiz, self.aux = squashing, "hiz"
        hiz = self.result(self.lm.hiz())
        self.assertFalse(hiz["passed"])
        self.assertEqual([c["name"] for c in hiz["checks"] if not c["passed"]], ["gain"])
        self.assertEqual({k: self.rig()[k] for k in before}, before)

    def test_split_record_mutes_the_patch_and_logs_real_stomps(self):
        import numpy as np
        self.split_first()
        self.speed = 1
        self.guitar = np.concatenate([np.zeros(3 * RATE), lm_fixtures.synthetic_di(2.5) / 2])
        job = self.lm.record("aygbmg-split", pid="p107", min_seconds=1, quiet_seconds=0.5)
        self.wait_doing("waiting")
        self.assertEqual(([c.name for c in self.vp.buffer.chain], self.vp.buffer.volume),
                         (["Comp", "MS 1959", "AnalogCho"], 0))
        self.wait_until(lambda: (self.loop.position() or 0) >= 0.5)
        self.vp.press(3)                                            # AnalogCho on, before the kept audio starts
        self.wait_doing("recording")
        time.sleep(1.0)
        at = self.loop.position() - self.lm.gate.started / RATE
        self.vp.press(0)                                            # Comp on, mid-take
        clip = self.result(job)
        self.assertEqual((clip["setup"], clip["offset_db"]), ("split", 0.0))
        self.assertEqual([(m["effect"], m["on"]) for m in clip["marks"]], [("AnalogCho", True), ("Comp", True)])
        self.assertEqual(clip["marks"][0]["at_s"], 0.0)
        self.assertAlmostEqual(clip["marks"][1]["at_s"], at, delta=0.5)
        self.assertFalse([p for p in clip["problems"] if "scratch slot" in p], clip["problems"])
        self.assertEqual(self.lm.patch("p107")["stomps"],
                         [{"at_s": m["at_s"], "effect": m["effect"], "on": m["on"]} for m in clip["marks"]])
        levels = [e for e in self.events if e["kind"] == "level"]
        self.assertEqual([m["effect"] for m in levels[-1]["marks"]], ["AnalogCho", "Comp"])
        self.assertEqual(self.vp.buffer.volume, 106)                # AYGBMG at its own volume again

    def test_clip_from_the_other_rig_is_refused(self):
        self.ready(pid="ref")
        self.measure("ref")
        self.assertIsNotNone(self.lm.state()["reference"])
        self.split_first()
        self.assertIsNone(self.lm.state()["reference"])
        with self.assertRaises(PedalError) as ctx:
            self.lm.calibrate(clip="a")
        self.assertEqual(str(ctx.exception), OTHER_RIG)
        self.record("b", pid="ref")
        self.result(self.lm.calibrate())
        self.assertIsNotNone(self.rig()["calibrated_at"])
        self.lm.set_patch("p107", clip="a")
        with self.assertRaises(PedalError) as ctx:
            self.lm.measure("p107")
        self.assertEqual(str(ctx.exception), OTHER_RIG)
        self.lm.set_rig(setup="swap")
        self.lm.set_rig(cable="aux")
        self.assertAlmostEqual(self.rig()["playback_gain_db"], -6.02, delta=0.1)
        with self.assertRaises(ValueError) as ctx:
            self.lm.calibrate(clip="a", solve="offset")
        self.assertEqual(str(ctx.exception),
                         "calibrate with solve gain first: the playback gain is not solved on this rig")
        self.assertEqual(self.result(self.lm.calibrate(clip="a"))["solve"], "gain")
        self.assertAlmostEqual(self.rig()["playback_gain_db"], 0, delta=0.1)
        self.assertIsNotNone(self.lm.state()["reference"])

    def test_split_calibrate_solves_offset_and_stores_loop_db(self):
        self.split_first()
        with self.assertRaises(PedalError) as ctx:
            self.lm.calibrate()
        self.assertEqual(str(ctx.exception), "record a DI on the split rig first: calibrate plays one")
        self.record("b")
        self.process = self.gain(40.0)
        failed = self.result(self.lm.calibrate())
        self.assertIn("clipping", [c["name"] for c in failed["checks"] if not c["passed"]])
        self.assertIsNone(self.rig()["loop_db"])
        self.process = self.gain(0.0)
        calibration = self.result(self.lm.calibrate())
        self.assertTrue(calibration["passed"], calibration["checks"])
        self.assertEqual((calibration["solve"], calibration["marker_db"]), ("offset", None))
        self.assertEqual([c["name"] for c in calibration["checks"]], ["level", "clipping", "response", "null"])
        self.assertAlmostEqual(calibration["playback_gain_db"], -6.02, delta=0.1)
        self.assertAlmostEqual(calibration["offset_db"], 6.02, delta=0.1)
        rig = self.rig()
        self.assertAlmostEqual(rig["loop_db"], 0, delta=0.1)
        self.assertIsNotNone(rig["dial_at"])
        self.assertEqual(self.steps("p107")["calibrate"], "done")
        measure = self.measure()["measure"]
        self.assertAlmostEqual(measure["metrics"]["vs_di"]["level_db"], 6.0, delta=0.2)

    def split_by_gain(self):
        """Cameron's split rig (rig event C), with no Hi-Z gain step: the Hi-Z channel and the pedal channel both
        at +6 dB. A passing probe, a take for p107, then a passing calibrate that solves the gain. Returns it. The
        guitar plays 12 dB softer, so the first gain pass at 0 dB does not clip on the +6 dB pedal channel."""
        self.hiz = lambda x: x * 2 * self.dial
        self.guitar = self.guitar / 4
        self.process = self.gain(6.0)
        self.lm.set_rig(setup="split")
        probe = self.result(self.lm.probe())
        self.assertTrue(probe["passed"], probe["checks"])
        self.record("b")
        calibration = self.result(self.lm.calibrate())
        self.assertTrue(calibration["passed"], calibration["checks"])
        return calibration

    def test_split_calibrate_by_gain_stands_in_for_the_hiz_gain(self):
        calibration = self.split_by_gain()
        self.assertEqual((calibration["solve"], calibration["marker_db"]), ("gain", None))
        self.assertEqual([c["name"] for c in calibration["checks"]], ["level", "clipping", "response", "null"])
        self.assertAlmostEqual(calibration["playback_gain_db"], -6.0, delta=0.1)
        self.assertEqual(calibration["offset_db"], 0.0)
        rig = self.rig()
        self.assertIsNone(rig["hiz_at"])
        self.assertIsNotNone(rig["gain_at"])
        self.assertAlmostEqual(rig["playback_gain_db"], -6.0, delta=0.1)
        self.assertAlmostEqual(rig["loop_db"], 6.0, delta=0.1)
        self.assertEqual(self.steps("p107")["calibrate"], "done")
        measure = self.measure()["measure"]                         # v1 is AYGBMG at volume 106
        self.assertAlmostEqual(measure["metrics"]["vs_di"]["level_db"], 6.0, delta=0.2)
        self.record("c", pid="p106")                                # Record needs the probe only
        again = self.result(self.lm.calibrate(clip="c"))            # then the offset by default, with its dial check
        self.assertTrue(again["passed"], again["checks"])
        self.assertEqual(again["solve"], "offset")
        self.assertIn("dial", [c["name"] for c in again["checks"]])
        self.aux = "hiz"                                            # a Hi-Z gain takes over the playback level
        self.assertTrue(self.result(self.lm.hiz())["passed"])
        self.assertEqual([self.rig()[k] for k in ("gain_at", "calibrated_at")], [None, None])
        self.assertAlmostEqual(self.rig()["playback_gain_db"], -6.02, delta=0.1)

    def test_split_gain_solve_steps_down_when_its_first_pass_clips(self):
        # Both channels at +12 dB. The take already carries the Hi-Z boost, so playing it at 0 dB through the
        # pedal channel boosts it twice and clips. The solve plays the first pass again 12 dB lower.
        self.hiz = lambda x: x * 4 * self.dial
        self.guitar = self.guitar / 4
        self.process = self.gain(12.0)
        self.lm.set_rig(setup="split")
        self.assertTrue(self.result(self.lm.probe())["passed"])
        self.record("b")
        calibration = self.result(self.lm.calibrate())
        self.assertTrue(calibration["passed"], calibration["checks"])
        self.assertAlmostEqual(calibration["playback_gain_db"], -12.0, delta=0.1)
        self.assertIsNotNone(self.rig()["gain_at"])

    def test_split_gain_solve_again_after_the_knob_moves(self):
        self.split_by_gain()
        self.dial = 10 ** (-3 / 20)                                 # a monitor knob moves
        failed = self.result(self.lm.calibrate())
        self.assertEqual([(c["passed"], c["text"]) for c in failed["checks"] if c["name"] == "dial"],
                         [(False, DIAL_MOVED % -3.0)])
        self.assertIsNone(self.rig()["calibrated_at"])
        solved = self.result(self.lm.calibrate(solve="gain"))       # no dial check: the gain solve sets the level again
        self.assertTrue(solved["passed"], solved["checks"])
        self.assertNotIn("dial", [c["name"] for c in solved["checks"]])
        rig = self.rig()
        self.assertAlmostEqual(rig["playback_gain_db"], -3.0, delta=0.1)
        self.assertAlmostEqual(rig["loop_db"], 3.0, delta=0.1)
        self.assertIsNotNone(rig["calibrated_at"])
        self.assertIn(UNKNOWN_DIAL, self.clips()["b"]["problems"])  # taken at the old dial
        self.assertTrue(self.result(self.lm.probe())["passed"])     # the dial check reads the new loop gain

    def test_setup_change_forgets_the_gain_solve(self):
        self.split_by_gain()
        self.lm.set_rig(setup="swap")
        self.lm.set_rig(setup="split")
        rig = self.rig()
        self.assertEqual([rig[k] for k in ("gain_at", "calibrated_at")], [None, None])
        with self.assertRaises(PedalError) as ctx:
            self.lm.calibrate(solve="offset")
        self.assertTrue(str(ctx.exception).startswith("set the playback level first"))

    def test_dial_move_fails_the_dial_check(self):
        self.split_first()
        self.record("b")
        self.assertTrue(self.result(self.lm.calibrate())["passed"])
        self.dial = 10 ** (-3 / 20)
        self.record("c", pid="p106")                                # the probe still stands
        calibration = self.result(self.lm.calibrate(clip="c"))
        self.assertEqual([(c["passed"], c["text"]) for c in calibration["checks"] if c["name"] == "dial"],
                         [(False, DIAL_MOVED % -3.0)])
        self.assertEqual([self.rig()[k] for k in ("calibrated_at", "probed_at")], [None, None])
        clips = self.clips()
        self.assertIn(UNKNOWN_DIAL, clips["c"]["problems"])
        self.assertNotIn(UNKNOWN_DIAL, clips["b"]["problems"])
        with self.assertRaises(PedalError) as ctx:
            self.lm.record("d", pid="p106")
        self.assertEqual(str(ctx.exception), "probe the loop first: the mute is not checked yet")
        probe = self.result(self.lm.probe())
        self.assertEqual([(c["name"], c["passed"]) for c in probe["checks"] if c["name"] == "dial"], [("dial", False)])
        self.assertIsNone(self.rig()["probed_at"])
        self.dial = 1.0
        dial_at = self.rig()["dial_at"]
        self.assertTrue(self.result(self.lm.probe())["passed"])
        self.assertTrue(self.result(self.lm.calibrate(clip="b"))["passed"])
        self.assertGreater(self.rig()["dial_at"], dial_at)
        self.hiz, self.aux = (lambda x: x * 2.5 * self.dial), "hiz"   # the Hi-Z gain moves +1.9 dB
        self.assertTrue(self.result(self.lm.hiz())["passed"])
        clips = self.clips()
        for name in ("b", "c"):
            self.assertIn(UNKNOWN_DIAL, clips[name]["problems"])
        self.assertEqual([self.rig()[k] for k in ("loop_db", "dial_at")], [None, None])


@unittest.skipUnless(HAVE_NUMPY, "numpy is not installed")
class MarkerAndPeakTest(unittest.TestCase):
    """The three footswitch markers and the cut for rare hot peaks (run on the real pedal 2026-12-03)."""

    def test_marker_k_switches_stomp_effect_k(self):
        marks = [{"at_s": 1.0, "on": True, "marker": 0}, {"at_s": 2.0, "on": True, "marker": 1},
                 {"at_s": 3.0, "on": True, "marker": 2}]
        self.assertEqual(levelmatch._swap_stomps(marks, ["DIST 1", "Squeak", "UpOctBSTR"]),
                         [{"at_s": 1.0, "effect": "DIST 1", "on": True},
                          {"at_s": 2.0, "effect": "Squeak", "on": True},
                          {"at_s": 3.0, "effect": "UpOctBSTR", "on": True}])

    def test_a_marker_past_the_stomp_effects_switches_nothing(self):
        marks = [{"at_s": 1.0, "on": True, "marker": 2}]
        self.assertEqual(levelmatch._swap_stomps(marks, ["DIST 1"]), [])

    def test_an_old_mark_without_a_marker_switches_every_effect(self):
        marks = [{"at_s": 1.0, "on": False}]
        self.assertEqual(levelmatch._swap_stomps(marks, ["A", "B"]),
                         [{"at_s": 1.0, "effect": "A", "on": False}, {"at_s": 1.0, "effect": "B", "on": False}])

    def test_rare_hot_peaks_are_cut_at_full_scale(self):
        x = np.full(100000, 0.5)
        x[:5] = 1.5                                         # 5 of 100000 over: 0.005 %
        y = levelmatch._gained(x, 0.0)
        self.assertLessEqual(float(np.max(np.abs(y))), audio.HOT)
        self.assertEqual(float(y[10]), 0.5)

    def test_many_hot_peaks_still_refuse(self):
        x = np.full(100000, 0.5)
        x[:100] = 1.5                                       # 0.1 %: the playback gain is wrong
        with self.assertRaises(ValueError):
            levelmatch._gained(x, 0.0)


if __name__ == "__main__":
    unittest.main()
