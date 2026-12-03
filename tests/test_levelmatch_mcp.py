"""Level match through Claude's MCP tools. Each tool goes to a daemon on a virtual pedal with sound from
SimLoop, as test_levelmatch_daemon.py starts it. The tools never open a pedal (open_pedal is None), the
daemon file is a temporary one, and G3XN_DAEMON is unset, so no tool reaches a real app. The tests set
the rig and the cable over HTTP without the claude header, as Cameron's buttons do."""
import pin_mode  # noqa: F401  (G3Xn mode for these tests)
import importlib.util
import inspect
import json
import os
import unittest
from unittest import mock

import lm_fixtures
from lm_fixtures import GIG

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
try:
    from g3xn import mcp_server
except ImportError:                       # the mcp extra isn't installed
    mcp_server = None
try:
    from g3xn.daemon import start_in_thread
    from test_daemon import request
    from test_levelmatch_daemon import lm_daemon
except ImportError:                       # the app extra isn't installed
    start_in_thread = None
if HAVE_NUMPY:
    from g3xn.audio import SimLoop

LM = "/api/levelmatch"
NO_APP = "level match runs inside the g3xn app: start it (g3xn-app or g3xn-daemon) and try again"
TOOLS = ("level_match_status", "level_match_setup", "level_match_patch", "level_match_check", "level_match_hiz",
         "level_match_tone", "level_match_record", "level_match_listen", "level_match_measure", "level_match_note",
         "level_match_decisions", "level_match_decide", "level_match_label", "level_match_save", "level_match_job")


def use_daemon(test, url):
    """Point the MCP tools at the daemon at url (None: no daemon) until the test ends. They never open a
    pedal, and they poll the job every 0.05 s."""
    daemon_file = os.path.join(lm_fixtures.temp_folder(test), "daemon.json")
    if url:
        with open(daemon_file, "w") as f:
            json.dump({"url": url}, f)
    for name, value in (("DAEMON_FILE", daemon_file), ("open_pedal", None), ("WAIT_POLL", 0.05)):
        test.addCleanup(setattr, mcp_server, name, getattr(mcp_server, name))
        setattr(mcp_server, name, value)
    env = mock.patch.dict(os.environ)
    env.start()
    test.addCleanup(env.stop)
    os.environ.pop("G3XN_DAEMON", None)


class AsCameron:
    """What Cameron does on the Levels screen, over HTTP without the claude header."""

    def http(self, method, path, body=None):
        status, reply, _ = request(self.url + path, method, body)
        self.assertLess(status, 300, reply)
        return reply

    def cable(self, cable):
        self.http("PUT", LM + "/rig", {"cable": cable})


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(mcp_server is None or start_in_thread is None, "needs the mcp and app extras")
class ToolsTest(AsCameron, unittest.TestCase):
    """The swap rig. The guitar is a 30 s synthetic DI, and each loop plays at 8 times real time."""

    def setUp(self):
        lm_fixtures.use_fake_sd(self)
        self.backup = lm_fixtures.backup_folder(self)
        self.vp, guitar = lm_fixtures.utb_pedal(), lm_fixtures.synthetic_di(30)
        self.url = lm_daemon(self, self.vp, lambda o, i: SimLoop(self.vp, process=lm_fixtures.volume_gain,
                                                                 guitar=guitar, speed=8))
        self.gig = self.http("PUT", "/api/setlists/new", GIG)["id"]
        use_daemon(self, self.url)

    def setup_queue(self):
        state = mcp_server.level_match_setup(backup=self.backup, gig=self.gig)
        self.assertEqual([p["id"] for p in state["queue"]], ["ref", "p107", "p106", "p120"], state)

    def record(self):
        """Aux in and a probe, then guitar in and a DI for p107."""
        self.cable("aux")
        probe = mcp_server.level_match_check("probe")
        self.assertTrue(probe["passed"], probe)
        self.cable("guitar")
        return mcp_server.level_match_record("are-you-gonna-be-my-girl", patch="p107")

    def ready(self):
        """The queue, a DI for p107, then aux in and a passing calibrate."""
        self.setup_queue()
        self.record()
        mcp_server.level_match_job(wait=True)
        self.cable("aux")
        calibration = mcp_server.level_match_check("calibrate")
        self.assertTrue(calibration["passed"], calibration)
        return calibration

    def test_status_and_setup(self):
        self.cable("aux")
        self.setup_queue()
        state = mcp_server.level_match_setup(playback_gain_db=1.5)
        self.assertEqual((state["cable"], state["rig"]["playback_gain_db"]), ("aux", 1.5))
        patch = mcp_server.level_match_patch("p107", stomp_effects=["AnalogCho"])
        self.assertEqual(patch["stomp_effects"], ["AnalogCho"])
        self.assertEqual(mcp_server.level_match_status()["current"], "p107")
        patch = mcp_server.level_match_status("p107")
        self.assertEqual((patch["id"], patch["name"], patch["stomp_effects"]), ("p107", "AYGBMG", ["AnalogCho"]))
        self.assertEqual(mcp_server.level_match_status("p999"), {"error": "no patch 'p999' in the walk-through"})

    def test_record_and_job_wait(self):
        self.setup_queue()
        job = self.record()
        self.assertEqual((job["kind"], job["patch"]), ("record", "p107"))
        done = mcp_server.level_match_job(wait=True)
        self.assertIsNone(done["job"])
        self.assertEqual(done["last"]["job"]["id"], job["id"])
        clip = done["last"]["result"]
        self.assertEqual((clip["name"], clip["setup"]), ("are-you-gonna-be-my-girl", "swap"))
        self.assertEqual(mcp_server.level_match_status("p107")["clip"], "are-you-gonna-be-my-girl")

    def test_check_and_measure_wait_return_metrics_and_pngs(self):
        self.assertEqual(self.ready()["solve"], "gain")
        version = mcp_server.level_match_measure("p107", from_version=1, volume=100, why="match the reference",
                                                 label="Softer")
        self.assertEqual((version["n"], version["tone"]["volume"], version["why"], version["source"], version["tag"]),
                         (2, 100, "match the reference", "claude", "Softer"))
        measure = version["measure"]
        self.assertTrue({"metrics", "deltas", "plots"} <= set(measure), measure)
        self.assertAlmostEqual(measure["metrics"]["vs_di"]["level_db"], 0.0, delta=0.3)
        for path in measure["plots"].values():
            self.assertTrue(os.path.isfile(path), path)

    def test_tone_waits_and_returns_the_verdict(self):
        tone = mcp_server.level_match_tone()
        self.assertTrue(tone["passed"], tone)
        self.assertEqual(tone["verdict"], "the tone came back at %+.1f dB: the loop works" % tone["gain_db"])
        job = mcp_server.level_match_tone(wait=False)
        self.assertEqual(job["kind"], "tone")
        mcp_server.level_match_job(wait=True)

    def test_note_shows_on_the_patch(self):
        self.setup_queue()
        text = "Jet's rhythm tone is a cranked AC30, light comp"
        note = mcp_server.level_match_note("p107", text, kind="proposal")
        self.assertEqual((note["text"], note["kind"], note["source"]), (text, "proposal", "claude"))
        patch = mcp_server.level_match_status("p107")
        self.assertEqual([(n["text"], n["source"]) for n in patch["notes"]], [(text, "claude")])
        self.assertEqual({s["key"]: s["status"] for s in patch["steps"]}["propose"], "done")

    def test_decide_and_decisions_read_back(self):
        self.setup_queue()
        self.http("POST", LM + "/patches/p107/decision", {"decision": "approve", "version": 1})
        read = mcp_server.level_match_decisions(since=0)
        self.assertEqual([(d["decision"], d["source"], d["version"]) for d in read["decisions"] if d["patch"] == "p107"],
                         [("approve", "app", 1)])
        self.assertEqual(mcp_server.level_match_decisions(since=read["now"])["decisions"], [])
        refused = mcp_server.level_match_decide("p107", "approve")
        self.assertTrue(refused["error"].startswith("quote what Cameron said in text"), refused)
        patch = mcp_server.level_match_decide("p107", "approve", text="approve v2, sounds right")
        self.assertEqual(patch["approved"], 1)
        decisions = mcp_server.level_match_decisions(since=read["now"], patch="p107")["decisions"]
        self.assertEqual([(d["source"], d["text"]) for d in decisions], [("claude", "approve v2, sounds right")])

    def test_label_and_pick(self):
        self.setup_queue()
        patch = mcp_server.level_match_label("p107", 1, label="Your patch")
        self.assertEqual(([v["tag"] for v in patch["versions"]], patch["picked"]), (["Your patch"], None))
        patch = mcp_server.level_match_label("p107", 1, picked=True)
        self.assertEqual(([v["tag"] for v in patch["versions"]], patch["picked"]), (["Your patch"], 1))
        patch = mcp_server.level_match_label("p107", 1, label="", picked=False)      # "" clears the label
        self.assertEqual(([v["tag"] for v in patch["versions"]], patch["picked"]), ([None], None))
        self.assertEqual(mcp_server.level_match_label("p107", 9, label="Softer"), {"error": "p107 has no version 9"})
        self.assertEqual(mcp_server.level_match_label("p107", 1, label="x" * 25),
                         {"error": "a label is 1 to 24 characters"})

    def test_save(self):
        self.setup_queue()
        self.http("POST", LM + "/patches/p107/decision", {"decision": "approve", "version": 1})
        saved = mcp_server.level_match_save("p107")
        self.assertEqual((saved["saved"], saved["slot"], saved["patch"]["saved_slot"]), ("AYGBMG", 2, 2))
        self.assertEqual(self.vp.current, 2)

    def test_listen(self):
        self.setup_queue()
        self.cable("guitar")
        listen = mcp_server.level_match_listen("p107", seconds=2)
        self.assertEqual((listen["n"], listen["version"]), (1, 1))
        self.assertAlmostEqual(listen["seconds"], 2, delta=0.1)
        self.assertEqual([n["n"] for n in mcp_server.level_match_status("p107")["listens"]], [1])


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(mcp_server is None or start_in_thread is None, "needs the mcp and app extras")
class NoAppTest(unittest.TestCase):
    """No daemon is running: level match has no other way in."""

    def setUp(self):
        use_daemon(self, None)

    def test_tools_need_the_app(self):
        first = {"level_match_patch": ("p107",), "level_match_record": ("a",), "level_match_listen": ("p107",),
                 "level_match_measure": ("p107",), "level_match_note": ("p107", "a note"),
                 "level_match_decide": ("p107", "approve"), "level_match_label": ("p107", 1),
                 "level_match_save": ("p107",)}
        for name in TOOLS:
            self.assertEqual(getattr(mcp_server, name)(*first.get(name, ())), {"error": NO_APP}, name)
        self.assertEqual(mcp_server.level_match_job(wait=True), {"error": NO_APP})
        self.assertEqual(mcp_server.level_match_check("probe"), {"error": NO_APP})


@unittest.skipUnless(HAVE_NUMPY, "level match needs numpy: pip install g3xn[levelmatch]")
@unittest.skipIf(mcp_server is None or start_in_thread is None, "needs the mcp and app extras")
class SplitToolsTest(AsCameron, unittest.TestCase):
    """The split rig, with the aux in the Hi-Z channel (+6 dB) for the Hi-Z gain."""

    def setUp(self):
        lm_fixtures.use_fake_sd(self)
        vp = lm_fixtures.utb_pedal()
        self.url = lm_daemon(self, vp, lambda o, i: SimLoop(vp, process=lm_fixtures.volume_gain, hiz=lambda x: x * 2,
                                                            aux="hiz", speed=8))
        use_daemon(self, self.url)
        self.http("PUT", LM + "/rig", {"setup": "split"})

    def test_hiz_and_status_show_the_split_rig(self):
        hiz = mcp_server.level_match_hiz()
        self.assertTrue(hiz["passed"], hiz)
        self.assertAlmostEqual(hiz["gain_db"], 6.02, delta=0.1)
        state = mcp_server.level_match_status()
        self.assertEqual((state["rig"]["setup"], state["cable"]), ("split", "split"))
        self.assertEqual(mcp_server.level_match_setup(playback_gain_db=3),
                         {"error": "the split rig sets its playback gain itself: measure the Hi-Z gain, or "
                                   "calibrate with solve gain"})
        for name in TOOLS:
            self.assertFalse({"setup", "cable"} & set(inspect.signature(getattr(mcp_server, name)).parameters), name)


if __name__ == "__main__":
    unittest.main()
