"""Level match through the daemon: the /api/levelmatch routes, the levelmatch event, and the pedal
routes that wait while a level match job plays. Each daemon runs on a virtual pedal with sound from
SimLoop, its MIDI footswitches see no controllers, and every class puts a fake sounddevice module in
audio._sd. So no test opens a sound device or a MIDI port."""
import pin_mode  # noqa: F401  (G3Xn mode for these tests)
import contextlib
import importlib.util
import json
import os
import time
import unittest
import urllib.error
import urllib.request

import lm_fixtures
from lm_fixtures import GIG
from g3xn import Patch

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
try:
    from websockets.sync.client import connect as ws_connect
    from g3xn.daemon import start_in_thread
    from g3xn.footswitch import Footswitches
    from test_daemon import request, start_daemon
except ImportError:                       # the app extra isn't installed
    start_in_thread = None
if HAVE_NUMPY:
    from g3xn.audio import SimLoop

LM = "/api/levelmatch"
BUSY = "level match is busy (listen): wait, or stop it first"
TONE = {"name": "BUSY", "chain": [{"effect": "TS Drive"}]}
METRICS = {"loudness_lufs", "vu_db", "vu_top_db", "peak_db", "peak_raw_db", "crest_db", "clipped", "offset_db",
           "vs_di", "vs_reference_lu", "squash", "delay_ms", "drift_ms", "null_db", "eq_vs_di"}
LEVEL = {"db", "peak_db", "recording", "seconds", "marks"}


def lm_daemon(owner, vp, sound=None, **options):
    """A daemon on the virtual pedal vp, with level match in a temporary folder and sound from
    sound(output, input) (None: no sound). It stops when owner, a test or a test class, ends.
    Returns its URL."""
    folder = lm_fixtures.temp_folder(owner)
    url, stop = start_daemon(vp, levelmatch_folder=folder, sound=sound,
                             footswitches=Footswitches(list_inputs=lambda: []), **options)
    (owner.addClassCleanup if isinstance(owner, type) else owner.addCleanup)(stop)
    return url


def fetch(url, headers=None):
    """(status, body bytes, headers) of a GET, for answers that are errors too. For the audio routes,
    whose answers are WAV bytes and not JSON."""
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as err:
        return err.code, err.read(), err.headers


def build_queue(url, backup):
    """Save the HALOWEEN gig in the daemon and build the walk-through from the backup and that gig.
    Returns the gig's id."""
    gig = request(url + "/api/setlists/new", "PUT", GIG)[1]
    status, reply, _ = request(url + LM + "/queue", "POST", {"backup": backup, "gig": gig["id"]})
    if status != 200:
        raise RuntimeError("the queue was not built: %s" % reply)
    return gig["id"]


class Calls:
    """Calls to the daemon at self.url, and the level match steps the tests share."""

    def call(self, method, path, body=None, claude=False):
        """(status, reply), for answers that are errors too."""
        status, reply, _ = request(self.url + path, method, body, {"X-G3xn-Source": "claude"} if claude else None)
        return status, reply

    def ok(self, method, path, body=None, claude=False):
        status, reply = self.call(method, path, body, claude)
        self.assertLess(status, 300, reply)
        return reply

    def refused(self, method, path, body, code, text, claude=False):
        """The call answers `code` with an error that starts with `text`."""
        status, reply = self.call(method, path, body, claude)
        error = (reply or {}).get("error", "")
        self.assertEqual((status, error[:len(text)]), (code, text), reply)

    def finish(self, job, seconds=60):
        """How the job ended (LmDone), polled from GET /job as the MCP tools poll it."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            last = self.ok("GET", LM + "/job")["last"]
            if last and last["job"]["id"] == job["id"]:
                return last
            time.sleep(0.02)
        self.fail("the %s job did not end" % job["kind"])

    def result(self, job):
        done = self.finish(job)
        self.assertIsNone(done["error"], done["error"])
        return done["result"]

    def wait_doing(self, text, seconds=30):
        """Wait until the running job's doing starts with text."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            job = self.ok("GET", LM + "/job")["job"]
            if job and job["doing"].startswith(text):
                return job
            time.sleep(0.01)
        self.fail("no job got to %r" % text)

    def events(self):
        """A WebSocket on the daemon's events, read past the ones every client gets on connect."""
        stack = contextlib.ExitStack()                  # TestCase.enterContext is Python 3.11's
        self.addCleanup(stack.close)
        ws = stack.enter_context(ws_connect("ws://127.0.0.1:%d/api/events" % int(self.url.rsplit(":", 1)[1])))
        while json.loads(ws.recv(timeout=5))["type"] != "gigs":
            pass
        return ws

    def cable(self, cable):
        return self.ok("PUT", LM + "/rig", {"cable": cable})

    def probe_first(self):
        """Aux in, a passing probe, then guitar in: what a swap recording needs."""
        self.cable("aux")
        probe = self.result(self.ok("POST", LM + "/probe", {}))
        self.assertTrue(probe["passed"], probe["checks"])
        self.cable("guitar")
        return probe

    def record(self, clip, pid="p107", **body):
        return self.result(self.ok("POST", LM + "/record",
                                   dict({"clip": clip, "patch": pid, "min_seconds": 1, "quiet_seconds": 0.5}, **body)))

    def ready(self):
        """Probe, record clip a for p107, then aux in and solve the gain on the whole clip."""
        self.probe_first()
        self.record("a")
        self.cable("aux")
        calibration = self.result(self.ok("POST", LM + "/calibrate", {"clip": "a", "start_s": 0, "seconds": 0}))
        self.assertTrue(calibration["passed"], calibration["checks"])

    def measure(self, pid="p107", **body):
        return self.result(self.ok("POST", LM + "/patches/%s/measure" % pid, body))


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(start_in_thread is None, "pip install g3xn[app] to test the daemon")
class RoutesTest(Calls, unittest.TestCase):
    """A daemon per test, so the cable starts unsaid and nothing carries over. Each job's loop plays at
    self.speed with self.guitar (None: SimLoop's strum)."""

    def setUp(self):
        lm_fixtures.use_fake_sd(self)
        self.backup = lm_fixtures.backup_folder(self)
        self.vp = lm_fixtures.utb_pedal()
        self.speed, self.guitar, self.hiz = 8, None, None
        self.url = lm_daemon(self, self.vp, self.make_loop)

    def make_loop(self, output, input):
        return SimLoop(self.vp, process=lm_fixtures.volume_gain, guitar=self.guitar, speed=self.speed, hiz=self.hiz)

    def build(self):
        build_queue(self.url, self.backup)

    def long_listen(self):
        """Cable guitar and a 60 s listen to p107 on a 30 s guitar at real time. Returns the job."""
        self.cable("guitar")
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(30)
        return self.ok("POST", LM + "/patches/p107/listen", {"seconds": 60})

    def test_rig_and_cable(self):
        state = self.ok("GET", LM)
        self.assertEqual((state["installed"], state["available"], state["cable"]), (True, True, None))
        self.assertEqual(self.ok("GET", LM + "/devices"), {"outputs": [], "inputs": [], "problem": ""})
        self.assertEqual(self.cable("aux")["cable"], "aux")
        self.refused("PUT", LM + "/rig", {"cable": "guitar"}, 400, "Cameron sets the cable with Guitar in or Aux in",
                     claude=True)
        self.refused("PUT", LM + "/rig", {"cable": "x"}, 400, "the cable is guitar or aux")
        self.refused("PUT", LM + "/rig", {"playback_gain_db": 30}, 400, "playback gain is -20 to +20 dB")
        status, reply = self.call("PUT", LM + "/rig", {"playback_gain_db": "loud"})
        self.assertEqual(status, 422)
        self.assertIsInstance(reply["detail"], list)
        state = self.ok("PUT", LM + "/rig", {"playback_gain_db": 1.5}, claude=True)    # Claude may set the gain
        self.assertEqual((state["cable"], state["rig"]["playback_gain_db"]), ("aux", 1.5))

    def test_queue_and_patch(self):
        self.refused("POST", LM + "/queue", {"backup": "no-such-backup"}, 400,
                     "there's no backup folder 'no-such-backup'")
        self.refused("POST", LM + "/queue", {"backup": self.backup, "gig": "nope"}, 400, "no saved gig 'nope'")
        self.build()
        state = self.ok("GET", LM)
        self.assertEqual([p["id"] for p in state["queue"]], ["ref", "p107", "p106", "p120"])
        self.assertEqual(state["source"]["skipped"], ["Ghost"])
        patch = self.ok("GET", LM + "/patches/p107")
        self.assertEqual((patch["name"], patch["song"], patch["clip"]), ("AYGBMG", "Are You Gonna Be My Girl", None))
        patch = self.ok("PUT", LM + "/patches/p107", {"stomp_effects": ["cho"], "target_slot": 5, "current": True})
        self.assertEqual((patch["stomp_effects"], patch["target_slot"]), (["AnalogCho"], 5))
        self.assertEqual(self.ok("GET", LM)["current"], "p107")
        self.refused("GET", LM + "/patches/p999", None, 400, "no patch 'p999' in the walk-through")
        self.refused("PUT", LM + "/patches/p107", {"target_slot": 1}, 400, "slot 1 is for the reference (UTB)")
        self.refused("PUT", LM + "/patches/p107", {"clip": "nope"}, 400, "there's no DI called 'nope'")

    def test_job_routes_check_before_starting(self):
        self.build()
        self.refused("POST", LM + "/probe", {}, 409, "say which cable is in first")
        self.cable("guitar")
        self.refused("POST", LM + "/record", {"clip": "a", "patch": "p107"}, 409, "probe the loop first")
        self.cable("aux")
        self.refused("POST", LM + "/patches/p107/measure", {}, 409, "calibrate the loop first")
        self.refused("POST", LM + "/calibrate", {"clip": "nope"}, 400, "there's no DI called")
        self.refused("POST", LM + "/hiz", {}, 409, "the Hi-Z gain is for the split rig")
        self.assertEqual(self.ok("GET", LM + "/job"), {"job": None, "last": None})     # nothing started
        self.ready()
        self.refused("POST", LM + "/patches/p106/measure", {}, 409, "p106 has no DI yet")

    def test_clear_the_scratch_slot(self):
        # Finding A: a leftover patch on the scratch slot. The job says the way out, and the route takes it.
        self.vp.slots[150] = Patch.blank("UTB v2").encode()
        self.cable("aux")
        done = self.finish(self.ok("POST", LM + "/probe", {}))
        self.assertEqual(done["error"], "scratch slot 150 holds 'UTB v2': press Clear the scratch slot (a copy is "
                                        "kept) or pick another scratch slot")
        cleared = self.ok("POST", LM + "/scratch/clear", {})
        self.assertEqual(cleared["cleared"], 150)
        self.assertEqual(Patch.load(cleared["kept"]).name, "UTB v2")
        self.assertEqual(Patch.decode(self.vp.slots[150]).name, "Empty")
        self.assertIsNone(self.ok("GET", LM + "/job")["last"])
        self.assertTrue(self.result(self.ok("POST", LM + "/probe", {}))["passed"])

    def test_split_calibrate_by_gain(self):
        # Rig event C, Cameron's method: no Hi-Z gain step. Record a take, then calibrate with Gain.
        self.build()
        self.hiz, self.guitar = (lambda x: x * 2), lm_fixtures.synthetic_di(8) / 4
        self.ok("PUT", LM + "/rig", {"setup": "split"})
        self.refused("POST", LM + "/calibrate", {"solve": "offset"}, 409, "set the playback level first")
        probe = self.result(self.ok("POST", LM + "/probe", {}))
        self.assertTrue(probe["passed"], probe["checks"])
        self.record("utb", pid="ref")
        calibration = self.result(self.ok("POST", LM + "/calibrate", {"start_s": 0, "seconds": 0}))
        self.assertTrue(calibration["passed"], calibration["checks"])
        self.assertEqual(calibration["solve"], "gain")
        rig = self.ok("GET", LM)["rig"]
        self.assertEqual((rig["hiz_at"], rig["gain_at"] is not None), (None, True))
        self.assertEqual(self.measure("ref")["n"], 1)

    def test_tone_needs_no_cable_and_no_queue(self):
        job = self.ok("POST", LM + "/tone", {})
        self.assertEqual((job["kind"], job["patch"]), ("tone", None))
        tone = self.result(job)
        self.assertEqual(tone["verdict"], "the tone came back at %+.1f dB: the loop works" % tone["gain_db"])
        self.assertTrue(tone["passed"])
        self.assertIsNone(self.ok("GET", LM)["rig"]["probed_at"])

    def test_record_calibrate_measure_end_to_end(self):
        self.build()
        self.probe_first()
        self.speed = 2
        job = self.ok("POST", LM + "/record", {"clip": "aygbmg", "patch": "p107", "min_seconds": 3,
                                               "quiet_seconds": 0.5})
        self.assertEqual((job["kind"], job["patch"]), ("record", "p107"))
        self.wait_doing("recording")
        self.vp.press(0)                                            # the marker, at chain position 1
        clip = self.result(job)
        self.assertEqual((clip["name"], clip["setup"], [m["on"] for m in clip["marks"]]), ("aygbmg", "swap", [True]))
        self.speed = 8
        self.cable("aux")
        calibration = self.result(self.ok("POST", LM + "/calibrate", {"start_s": 0, "seconds": 0}))
        self.assertTrue(calibration["passed"], calibration["checks"])
        self.assertEqual((calibration["clip"], calibration["solve"]), ("aygbmg", "gain"))
        version = self.measure()
        self.assertEqual(version["n"], 1)
        self.assertEqual(set(version["measure"]["metrics"]), METRICS)
        self.assertAlmostEqual(version["measure"]["metrics"]["vs_di"]["level_db"], 6.0, delta=0.3)
        self.assertIsNone(self.ok("GET", LM + "/job")["job"])

    def test_record_all_routes(self):
        self.build()
        for path in ("/record_all/skip", "/record_all/redo"):
            self.refused("POST", LM + path, {}, 409, "Record all is not running")
        self.cable("guitar")
        self.refused("POST", LM + "/record_all", {}, 409, "probe the loop first")
        self.probe_first()
        self.refused("POST", LM + "/record_all", {"seconds": 0}, 400, "seconds is 1 to 240")
        job = self.ok("POST", LM + "/record_all", {"seconds": 1, "lead_seconds": 0, "patches": ["p107", "p120"]})
        self.assertEqual((job["kind"], job["total"], job["pid"], job["phase"]), ("record_all", 2, "p107", "lead"))
        done = self.finish(job)
        self.assertEqual([(s["pid"], s["clip"]) for s in done["result"]["songs"]],
                         [("p107", "are-you-gonna-be-my-girl"), ("p120", "other")])
        self.assertEqual(done["notice"], "Record all done: 2 songs, 0 too hot")
        self.assertEqual(self.ok("GET", LM + "/patches/p120")["clip"], "other")
        self.refused("POST", LM + "/record_all", {"patches": ["p107", "p120"]}, 409, "nothing to record")
        self.speed, self.guitar = 1, lm_fixtures.synthetic_di(30)
        job = self.ok("POST", LM + "/record_all", {"lead_seconds": 30})
        self.wait_doing("next: Can't Stop")
        self.assertEqual(self.ok("POST", LM + "/record_all/skip", {})["job"]["kind"], "record_all")
        self.ok("POST", LM + "/job/stop", {})
        done = self.finish(job)
        self.assertEqual([(s["pid"], s["skipped"]) for s in done["result"]["songs"]], [("p106", True)])

    def test_wave_and_spectrum_shapes(self):
        self.build()
        self.ready()
        self.measure()
        wave = self.ok("GET", LM + "/patches/p107/wave?version=1&columns=500")
        self.assertEqual(set(wave), {"start_s", "seconds", "columns", "di", "take", "marks", "stomps"})
        for track in ("di", "take"):
            self.assertEqual({k: len(v) for k, v in wave[track].items()}, {"min": 500, "max": 500, "rms": 500})
        self.assertIsNone(self.ok("GET", LM + "/patches/p107/wave")["take"])
        spectrum = self.ok("GET", LM + "/patches/p107/spectrum")
        self.assertEqual(len(spectrum["hz"]), 61)
        self.assertEqual([(c["label"], c["version"], len(c["db"])) for c in spectrum["curves"]],
                         [("DI", None, 61), ("v1", 1, 61)])
        self.assertEqual([c["label"] for c in self.ok("GET", LM + "/patches/p107/spectrum?versions=1")["curves"]],
                         ["DI", "v1"])
        self.refused("GET", LM + "/patches/p107/wave?columns=50", None, 400, "columns is 100 to 4000")
        self.refused("GET", LM + "/patches/p106/spectrum?versions=1", None, 400, "p106 v1 has no measure yet")
        self.refused("GET", LM + "/patches/p107/spectrum?versions=one", None, 400, "versions is")

    def test_take_and_di_audio(self):
        """A version's take and the patch's DI come back as WAV, with Range for a phone's player, and
        every missing one is a 404 in plain words."""
        self.build()
        self.ready()
        version = self.measure()
        folder = self.ok("GET", LM)["folder"]
        take_url = self.url + LM + "/patches/p107/versions/1/take"
        di_url = self.url + LM + "/patches/p107/di"
        for url, path in ((take_url, version["measure"]["take"]), (di_url, os.path.join(folder, "di", "a.wav"))):
            with open(path, "rb") as f:
                data = f.read()
            status, body, headers = fetch(url)
            self.assertEqual((status, body[:4], len(body)), (200, b"RIFF", len(data)))
            self.assertEqual((headers["Content-Type"], headers["Cache-Control"], headers["Accept-Ranges"]),
                             ("audio/wav", "no-store", "bytes"))
            status, body, headers = fetch(url, {"Range": "bytes=0-1"})
            self.assertEqual((status, body, headers["Content-Range"]), (206, b"RI", "bytes 0-1/%d" % len(data)))
            status, body, headers = fetch(url, {"Range": "bytes=100-199"})
            self.assertEqual((status, body, headers["Content-Range"]),
                             (206, data[100:200], "bytes 100-199/%d" % len(data)))
            self.assertEqual(headers["Cache-Control"], "no-store")

        def missing(path, text):
            status, body, _ = fetch(self.url + LM + path)
            self.assertEqual((status, json.loads(body)["error"]), (404, text))

        missing("/patches/p999/versions/1/take", "no patch 'p999' in the walk-through")
        missing("/patches/p999/di", "no patch 'p999' in the walk-through")
        missing("/patches/p107/versions/9/take", "p107 has no version 9")
        missing("/patches/p106/versions/1/take", "p106 v1 has no take yet: play it through first")
        missing("/patches/p107/listens/1/take", "p107 has no listen 1")
        missing("/patches/p106/di", "p106 has no DI yet: record one with the guitar in")
        os.remove(version["measure"]["take"])
        missing("/patches/p107/versions/1/take", "the take of p107 v1 is gone from the disk")

    def test_notes_decisions_save(self):
        self.build()
        note = self.ok("POST", LM + "/patches/p107/notes", {"text": "a cranked AC30, light comp", "kind": "proposal"},
                       claude=True)
        self.assertEqual((note["source"], note["kind"]), ("claude", "proposal"))
        self.refused("POST", LM + "/patches/p107/decision", {"decision": "approve"}, 400,
                     "quote what Cameron said in text", claude=True)
        self.refused("POST", LM + "/patches/p107/save", {}, 409, "approve a version of p107 first")
        self.assertEqual(self.ok("POST", LM + "/patches/p107/decision", {"decision": "approve", "version": 1})["approved"], 1)
        decisions = self.ok("GET", LM + "/decisions?since=0&patch=p107")["decisions"]
        self.assertEqual([(d["decision"], d["source"], d["patch"]) for d in decisions], [("approve", "app", "p107")])
        self.refused("POST", LM + "/patches/p107/save", {"replace": True}, 400, "send the slot to replace")
        show = self.ok("PUT", "/api/setlists/new", {"name": "Show", "start_slot": 3,
                                                    "patches": [{"song": "Drive", "tone": TONE}]})["id"]
        self.ok("POST", "/api/setlists/%s/load" % show)
        self.ok("POST", "/api/setlists/%s/lock" % show)
        self.refused("POST", LM + "/patches/p107/save", {"slot": 3, "replace": True}, 409,
                     "slot 3 holds BUSY (Drive) in Show, which is locked for the show")
        self.ok("POST", "/api/setlists/%s/lock" % show, {"on": False})
        saved = self.ok("POST", LM + "/patches/p107/save", {})
        self.assertEqual((saved["saved"], saved["slot"], saved["patch"]["saved_slot"]), ("AYGBMG", 2, 2))
        names = {p["slot"]: p["name"] for p in self.ok("GET", "/api/patches")["patches"]}
        self.assertEqual(names[2], "AYGBMG")
        self.assertEqual(self.vp.current, 2)

    def test_label_and_pick_a_version(self):
        self.build()
        ws = self.events()
        patch = self.ok("PUT", LM + "/patches/p107/versions/1", {"label": " Softer "})
        self.assertEqual(patch, self.ok("GET", LM + "/patches/p107"))       # the patch, as GET answers it
        self.assertEqual(([v["tag"] for v in patch["versions"]], patch["picked"]), (["Softer"], None))
        while True:                                                         # open screens read the patch again
            event = json.loads(ws.recv(timeout=5))
            if event["type"] == "levelmatch" and event["kind"] == "changed":
                self.assertEqual(event["patch"], "p107")
                break
        self.assertEqual(self.ok("PUT", LM + "/patches/p107/versions/1", {"picked": True})["picked"], 1)
        patch = self.ok("PUT", LM + "/patches/p107/versions/1", {"picked": False}, claude=True)
        self.assertEqual(([v["tag"] for v in patch["versions"]], patch["picked"]), (["Softer"], None))
        patch = self.ok("PUT", LM + "/patches/p107/versions/1", {"label": None, "picked": True})
        self.assertEqual(([v["tag"] for v in patch["versions"]], patch["picked"]), ([None], 1))
        self.assertEqual(self.ok("PUT", LM + "/patches/p107/versions/1", {})["picked"], 1)   # nothing sent: no change
        self.refused("PUT", LM + "/patches/p107/versions/1", {"label": ""}, 400, "a label is 1 to 24 characters")
        self.refused("PUT", LM + "/patches/p107/versions/1", {"label": "x" * 25}, 400, "a label is 1 to 24 characters")
        self.refused("PUT", LM + "/patches/p999/versions/1", {"label": "Softer"}, 404,
                     "no patch 'p999' in the walk-through")
        self.refused("PUT", LM + "/patches/p107/versions/9", {"picked": True}, 404, "p107 has no version 9")

    def test_measure_with_a_label(self):
        self.build()
        self.ready()
        self.refused("POST", LM + "/patches/p107/measure", {"label": ""}, 400, "a label is 1 to 24 characters")
        version = self.measure(from_version=1, volume=100, label="Bolder")
        self.assertEqual((version["n"], version["tag"]), (2, "Bolder"))
        self.assertEqual([v["tag"] for v in self.ok("GET", LM + "/patches/p107")["versions"]], [None, "Bolder"])

    def test_events_job_level_changed_done(self):
        self.build()
        self.probe_first()
        ws = self.events()
        self.assertEqual(json.loads(ws.recv(timeout=5)), {"type": "levelmatch", "kind": "job", "job": None})
        job = self.ok("POST", LM + "/record", {"clip": "e", "patch": "p107", "min_seconds": 1, "quiet_seconds": 0.5})
        kinds, levels = [], []
        while "done" not in kinds:
            event = json.loads(ws.recv(timeout=10))
            if event["type"] != "levelmatch":
                continue
            if not kinds and (event["kind"] != "job" or (event["job"] or {}).get("id") != job["id"]):
                continue                                            # before the record job started
            if event["kind"] not in kinds:
                kinds.append(event["kind"])
            if event["kind"] == "level":
                levels.append(event)
        self.assertEqual(kinds, ["job", "level", "changed", "done"])
        for event in levels:
            self.assertTrue(LEVEL <= set(event), event)

    def test_mode_switch_refused_mid_job(self):
        self.build()
        job = self.long_listen()
        self.refused("POST", "/api/mode", {"pedal": "b1xfour"}, 400,
                     "level match is busy (listen): stop it before switching pedals")
        self.assertFalse(self.ok("POST", "/api/mode", {"pedal": "g3xn"})["restarting"])    # the same pedal is fine
        self.ok("POST", LM + "/job/stop", {"keep": False})
        self.assertEqual(self.finish(job)["error"], "stopped")

    def test_job_stop(self):
        self.build()
        self.probe_first()
        job = self.long_listen()
        self.wait_doing("recording")
        self.assertEqual(self.ok("POST", LM + "/job/stop", {"keep": False}), {"job": None})
        self.assertEqual(self.finish(job)["error"], "stopped")
        self.assertEqual(self.ok("GET", LM + "/patches/p107")["listens"], [])
        job = self.ok("POST", LM + "/record", {"clip": "kept", "patch": "p106", "min_seconds": 20})
        self.wait_doing("recording")
        time.sleep(0.5)
        self.assertEqual(self.ok("POST", LM + "/job/stop", {}), {"job": None})          # keep is the default
        self.assertEqual(self.result(job)["name"], "kept")
        self.assertEqual(self.ok("GET", LM + "/patches/p106")["clip"], "kept")

    def test_heard_records_history(self):
        self.build()
        self.ready()
        self.measure()
        entries = self.ok("GET", "/api/history")["entries"]
        self.assertIn(("levelmatch", "level match: p107 v1"), [(e["source"], e["reason"]) for e in entries])


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(start_in_thread is None, "pip install g3xn[app] to test the daemon")
class NoSoundTest(Calls, unittest.TestCase):
    """A daemon started without sound, as on a virtual pedal outside --sim."""

    @classmethod
    def setUpClass(cls):
        lm_fixtures.use_fake_sd(cls)
        cls.url = lm_daemon(cls, lm_fixtures.utb_pedal())

    def test_unavailable_and_job_refused(self):
        state = self.ok("GET", LM)
        self.assertEqual((state["available"], state["problem"]),
                         (False, "level match has no sound here: this virtual pedal has no sound"))
        self.refused("POST", LM + "/probe", {}, 400, "level match has no sound here")

    def test_installed_without_sound(self):
        state = self.ok("GET", LM)
        self.assertEqual((state["installed"], state["available"]), (True, False))


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(start_in_thread is None, "pip install g3xn[app] to test the daemon")
class FootswitchBusyTest(Calls, unittest.TestCase):
    """A MIDI footswitch bound to a pedal action does nothing while a level match job plays: a patch switch
    mid-probe would play the chirps through a real patch."""

    def setUp(self):
        from test_daemon import FakeController
        lm_fixtures.use_fake_sd(self)
        self.opened = {}

        def open_input(name, callback):
            self.opened[name] = FakeController(name, callback)
            return self.opened[name]
        backup, self.vp, guitar = lm_fixtures.backup_folder(self), lm_fixtures.utb_pedal(), lm_fixtures.synthetic_di(30)
        folder = lm_fixtures.temp_folder(self)
        self.url, stop = start_daemon(self.vp, levelmatch_folder=folder, footswitches=Footswitches(
            list_inputs=lambda: ["Foot Controller"], open_input=open_input),
            sound=lambda o, i: SimLoop(self.vp, process=lm_fixtures.volume_gain, guitar=guitar))
        self.addCleanup(stop)
        build_queue(self.url, backup)

    def test_a_footswitch_waits_while_a_job_plays(self):
        self.ok("PUT", "/api/midi/inputs", {"inputs": ["Foot Controller"]})
        self.ok("POST", "/api/midi/bindings", {"message": {"type": "control_change", "control": 80},
                                               "action": {"do": "select", "slot": 2}})
        self.cable("guitar")
        listen = self.ok("POST", LM + "/patches/p107/listen", {"seconds": 60})
        self.addCleanup(lambda: (self.ok("POST", LM + "/job/stop", {"keep": False}), self.finish(listen)))
        deadline = time.time() + 10
        while self.vp.current != 150 and time.time() < deadline:
            time.sleep(0.02)
        with ws_connect("ws://127.0.0.1:%d/api/events" % int(self.url.rsplit(":", 1)[1])) as ws:
            self.opened["Foot Controller"].press("control_change", control=80, value=127)
            said = None
            while said is None:
                ev = json.loads(ws.recv(timeout=5))
                if ev["type"] == "footswitch" and "error" in ev:
                    said = ev["error"]
        self.assertEqual(said, BUSY)
        time.sleep(0.3)
        self.assertEqual(self.vp.current, 150)


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(start_in_thread is None, "pip install g3xn[app] to test the daemon")
class BusyRoutesTest(Calls, unittest.TestCase):
    """While a listen runs, every route that changes what the pedal plays waits with 409 busy."""

    @classmethod
    def setUpClass(cls):
        lm_fixtures.use_fake_sd(cls)
        backup, vp, guitar = lm_fixtures.backup_folder(cls), lm_fixtures.utb_pedal(), lm_fixtures.synthetic_di(30)
        cls.url = lm_daemon(cls, vp, lambda o, i: SimLoop(vp, process=lm_fixtures.volume_gain, guitar=guitar))
        cls.gig = build_queue(cls.url, backup)

    def setUp(self):
        self.cable("guitar")
        self.listen = self.ok("POST", LM + "/patches/p107/listen", {"seconds": 60})
        self.addCleanup(self.stop_listen)

    def stop_listen(self):
        self.ok("POST", LM + "/job/stop", {"keep": False})
        self.finish(self.listen)

    def test_live_routes_wait(self):
        for path, body in (("/api/audition", {"tone": TONE}), ("/api/tweak", {"changes": []}),
                           ("/api/play", {"tone": TONE}), ("/api/morph", {"to": TONE})):
            self.refused("POST", path, body, 409, BUSY)

    def test_history_routes_wait(self):
        for path in ("/api/history/1/play", "/api/undo", "/api/redo"):
            self.refused("POST", path, None, 409, BUSY)

    def test_patch_routes_wait(self):
        self.refused("POST", "/api/patches/2/select", None, 409, BUSY)
        self.refused("POST", "/api/patches/2/save", {}, 409, BUSY)
        self.refused("PUT", "/api/patches/2", {"tone": TONE}, 409, BUSY)

    def test_gig_routes_wait(self):
        self.refused("POST", "/api/gigs/load", GIG, 409, BUSY)
        for path in ("/api/setlists/%s/load", "/api/setlists/%s/restore"):
            self.refused("POST", path % self.gig, None, 409, BUSY)

    def test_backup_restore_waits(self):
        self.refused("POST", "/api/backups/restore", {"backup": "any", "slot": 2}, 409, BUSY)
        self.refused("POST", "/api/backup", {}, 409, BUSY)       # 150 slot reads would hold the pedal worker

    def test_stomp_and_release_wait(self):
        self.refused("POST", "/api/stomp", {"effect": 1, "on": True}, 409, BUSY)
        self.refused("POST", "/api/release", None, 409, BUSY)

    def test_tuner_and_save_wait(self):
        self.refused("POST", "/api/tuner", {"on": True}, 409, BUSY)
        self.refused("POST", "/api/tuner/read", {"seconds": 1}, 409, BUSY)
        self.refused("POST", LM + "/patches/p107/save", {}, 409, BUSY)
        self.refused("POST", LM + "/scratch/clear", {}, 409, BUSY)


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(start_in_thread is None, "pip install g3xn[app] to test the daemon")
class SplitRoutesTest(Calls, unittest.TestCase):
    """The split rig through the daemon: the guitar in a Hi-Z channel at +6 dB, and the aux in the pedal
    while aux is "pedal" or in the Hi-Z channel while it is "hiz". The guitar plays 6 dB softer, so the
    +6 dB channel does not clip it."""
    aux, speed = "pedal", 8

    @classmethod
    def setUpClass(cls):
        lm_fixtures.use_fake_sd(cls)
        backup, cls.vp, guitar = lm_fixtures.backup_folder(cls), lm_fixtures.utb_pedal(), lm_fixtures.synthetic_di(8) / 2
        cls.url = lm_daemon(cls, cls.vp, lambda o, i: SimLoop(cls.vp, process=lm_fixtures.volume_gain, guitar=guitar,
                                                              hiz=lambda x: x * 2, aux=cls.aux, speed=cls.speed))
        build_queue(cls.url, backup)

    def test_setup_and_cable_routes(self):
        self.refused("PUT", LM + "/rig", {"setup": "split"}, 400, "Cameron sets the rig setup on the Levels screen",
                     claude=True)
        self.refused("PUT", LM + "/rig", {"setup": "x"}, 400, "the rig setup is swap or split")
        state = self.ok("PUT", LM + "/rig", {"setup": "split"})
        self.assertEqual(state["rig"]["setup"], "split")
        self.assertEqual(self.ok("GET", LM)["cable"], "split")
        self.refused("PUT", LM + "/rig", {"cable": "aux"}, 400, "the split rig has no cable to move")
        self.refused("PUT", LM + "/rig", {"playback_gain_db": 3}, 400,
                     "the split rig sets its playback gain itself: measure the Hi-Z gain, or calibrate with solve gain")
        self.assertEqual(self.ok("GET", LM)["rig"]["playback_gain_db"], state["rig"]["playback_gain_db"])
        self.refused("POST", LM + "/patches/p107/listen", {}, 409,
                     "Listen needs the guitar in the pedal: switch the rig to one cable")
        self.refused("POST", LM + "/record", {"clip": "x"}, 400, "the split rig records a DI for one patch: send patch")
        self.refused("POST", LM + "/calibrate", {"solve": "loud"}, 400, "solve is gain or offset")

    def test_hiz_probe_record_calibrate_measure(self):
        self.ok("PUT", LM + "/rig", {"setup": "split"})
        self.addCleanup(setattr, SplitRoutesTest, "aux", "pedal")
        SplitRoutesTest.aux = "hiz"                                 # the aux in the Hi-Z channel
        hiz = self.result(self.ok("POST", LM + "/hiz", {}))
        self.assertTrue(hiz["passed"], hiz["checks"])
        self.assertAlmostEqual(hiz["gain_db"], 6.02, delta=0.1)
        SplitRoutesTest.aux = "pedal"
        probe = self.result(self.ok("POST", LM + "/probe", {}))
        self.assertTrue(probe["passed"], probe["checks"])
        self.assertIsNone(probe["marker_db"])
        self.assertLess(probe["mute_db"], -40)

        ws = self.events()
        self.addCleanup(setattr, SplitRoutesTest, "speed", 8)
        SplitRoutesTest.speed = 2
        job = self.ok("POST", LM + "/record", {"clip": "aygbmg-split", "patch": "p107", "min_seconds": 1,
                                               "quiet_seconds": 0.5})
        self.wait_doing("recording")
        time.sleep(0.5)
        self.vp.press(3)                         # AnalogCho on, mid-take (MS 1959 takes chain positions 1 and 2)
        levels = []
        while True:
            event = json.loads(ws.recv(timeout=10))
            if event["type"] == "levelmatch" and event["kind"] == "level":
                levels.append(event)
            if event["type"] == "levelmatch" and event["kind"] == "done":
                break
        SplitRoutesTest.speed = 8
        clip = self.result(job)
        self.assertEqual(clip["setup"], "split")
        self.assertEqual([(m["effect"], m["on"]) for m in clip["marks"]], [("AnalogCho", True)])
        self.assertTrue(levels)
        for event in levels:
            self.assertTrue(LEVEL <= set(event), event)
        self.assertEqual([(m["effect"], m["on"]) for m in levels[-1]["marks"]], [("AnalogCho", True)])

        calibration = self.result(self.ok("POST", LM + "/calibrate", {"start_s": 0, "seconds": 0}))
        self.assertTrue(calibration["passed"], calibration["checks"])
        self.assertEqual((calibration["solve"], calibration["marker_db"]), ("offset", None))
        stomps = self.measure()["measure"]["stomps"]
        self.assertEqual([(s["effect"], s["on"]) for s in stomps], [("AnalogCho", True)])
        self.assertIsNotNone(stomps[0]["landed_s"])


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(start_in_thread is None, "pip install g3xn[app] to test the daemon")
class PhoneAudioTest(Calls, unittest.TestCase):
    """The takes and DIs through the phone remote, which listens on 127.0.0.1 here: a paired phone's
    cookie plays them, with Range, and a phone with no cookie gets nothing."""

    def setUp(self):
        from g3xn.remote import Remote
        from g3xn.daemon import free_port
        lm_fixtures.use_fake_sd(self)
        self.backup = lm_fixtures.backup_folder(self)
        self.vp = lm_fixtures.utb_pedal()
        port = free_port()
        self.url = lm_daemon(self, self.vp, self.make_loop, remote=Remote(port=port, host="127.0.0.1"))
        self.phone = "http://127.0.0.1:%d" % port

    def make_loop(self, output, input):
        return SimLoop(self.vp, process=lm_fixtures.volume_gain, speed=8)

    def test_a_paired_phone_plays_takes_and_dis(self):
        build_queue(self.url, self.backup)
        self.ready()
        self.measure()
        code = self.ok("POST", "/api/remote", {"on": True})["code"]
        self.addCleanup(self.call, "POST", "/api/remote", {"on": False})
        status, _, headers = request(self.phone + "/api/pair", "POST", {"code": code, "name": "Test phone"})
        self.assertEqual(status, 200)
        cookie = {"Cookie": headers["Set-Cookie"].split(";", 1)[0]}
        for path in ("/patches/p107/versions/1/take", "/patches/p107/di"):
            self.assertEqual(fetch(self.phone + LM + path, {"Range": "bytes=0-3"})[0], 401)
            status, body, headers = fetch(self.phone + LM + path, dict(cookie, Range="bytes=0-3"))
            self.assertEqual((status, body, headers["Content-Type"]), (206, b"RIFF", "audio/wav"))


if __name__ == "__main__":
    unittest.main()
