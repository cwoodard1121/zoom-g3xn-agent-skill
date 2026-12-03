"""The notice a level match job sends when it ends: its text, the settings that turn it off, where the
ntfy topic comes from, and the send on its own thread. A fake sender stands in for the network, and
every setting comes from a temporary folder, so no test reads ~/.g3xn or sends a real message."""
import json
import os
import tempfile
import threading
import unittest

from g3xn import notify


def done(kind, result=None, error=None, patch="p107"):
    """An LmDone as the engine keeps it."""
    return {"job": {"id": 1, "kind": kind, "patch": patch, "doing": "", "progress": 1, "started_at": 1.0},
            "result": result, "error": error}


def version(gap, clipped=0, n=6):
    return {"n": n, "measure": {"metrics": {"vs_reference_lu": gap, "clipped": clipped}, "problems": []}}


SULTANS = {"name": "SULTANS", "song": "Sultans of Swing"}


class MessageTest(unittest.TestCase):
    def test_measure(self):
        self.assertEqual(notify.message(done("measure", version(0.1)), SULTANS),
                         "Sultans of Swing v6 measured: +0.1 LU vs UTB, 0 clips")
        self.assertEqual(notify.message(done("measure", version(-2.34, clipped=3, n=2)), SULTANS),
                         "Sultans of Swing v2 measured: -2.3 LU vs UTB, 3 clips")
        self.assertEqual(notify.message(done("measure", version(None)), {"name": "OTHER", "song": ""}),
                         "OTHER v6 measured: no reference yet, 0 clips")

    def test_calibrate(self):
        checks = [{"kind": "calibrate", "name": "level", "passed": True, "text": "the return is +0.10 dB from the DI"},
                  {"kind": "calibrate", "name": "response", "passed": False, "text": "the loop is not flat"},
                  {"kind": "calibrate", "name": "null", "passed": False, "text": "the take nulls only to -3 dB"}]
        failed = {"passed": False, "checks": checks, "playback_gain_db": 1.2}
        self.assertEqual(notify.message(done("calibrate", failed, patch=None)), "Calibrate failed: the loop is not flat")
        passed = {"passed": True, "checks": checks[:1], "playback_gain_db": 1.24}
        self.assertEqual(notify.message(done("calibrate", passed, patch=None)), "Calibrate passed: playback gain +1.2 dB")
        self.assertEqual(notify.message(done("calibrate", error="nothing came back from the pedal", patch=None)),
                         "Calibrate failed: nothing came back from the pedal")

    def test_record_all(self):
        songs = [{"pid": "p%d" % n, "clip": "c%d" % n, "too_hot": n == 3, "skipped": False} for n in range(12)]
        result = {"songs": songs, "total": 12, "recorded": 12, "skipped": 0, "too_hot": 1, "stopped": False}
        self.assertEqual(notify.message(done("record_all", result, patch="p11")), "Record all done: 12 songs, 1 too hot")
        result.update(recorded=1, skipped=2, too_hot=0, stopped=True)
        self.assertEqual(notify.message(done("record_all", result)), "Record all stopped: 1 song, 0 too hot, 2 skipped")

    def test_other_jobs_and_errors(self):
        self.assertEqual(notify.message(done("probe", {"passed": True, "checks": []}, patch=None)), "Probe passed")
        self.assertEqual(notify.message(done("record", {"seconds": 31.2, "peak_db": -6.04, "problems": []}), SULTANS),
                         "Sultans of Swing DI recorded: 31 s, peak -6.0 dBFS")
        self.assertEqual(notify.message(done("listen", error="stopped"), SULTANS), "Listen of Sultans of Swing stopped")
        self.assertEqual(notify.message(done("measure", error="no sound for 900 s"), SULTANS),
                         "Measure of Sultans of Swing failed: no sound for 900 s")
        self.assertEqual(notify.message(done("measure", {"odd": True}), SULTANS), "Measure of Sultans of Swing ended")
        self.assertEqual(notify.message(done("new_kind", None)), "New kind ended")


class NotifierTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.settings = os.path.join(self.home, "notify.json")
        self.notifications = os.path.join(self.home, "notifications.json")
        self.sent = []
        self.went = threading.Event()

    def fake(self, server, topic, token, title, text):
        self.sent.append((server, topic, token, title, text))
        self.went.set()

    def notifier(self, env=None):
        return notify.Notifier(send=self.fake, env=env or {}, settings_file=self.settings,
                               notifications_file=self.notifications)

    def write(self, path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_topic_from_the_notifications_config(self):
        self.write(self.notifications, {"provider": "ntfy", "ntfy": {"server": "https://ntfy.example", "topic": "t1",
                                                                     "token": ""}})
        self.notifier()("Probe passed")
        self.assertTrue(self.went.wait(5))
        self.assertEqual(self.sent, [("https://ntfy.example", "t1", "", "g3xn", "Probe passed")])

    def test_settings_file_and_env_win(self):
        self.write(self.notifications, {"ntfy": {"server": "https://ntfy.example", "topic": "t1"}})
        self.write(self.settings, {"ntfy": {"topic": "t2"}})
        self.assertEqual(self.notifier().target(), ("https://ntfy.sh", "t2", ""))
        env = {"G3XN_NTFY_TOPIC": "t3", "G3XN_NTFY_SERVER": "https://other.example"}
        self.assertEqual(self.notifier(env).target(), ("https://other.example", "t3", ""))
        env = {"NOTIFY_CONFIG": self.notifications}
        os.remove(self.settings)
        self.assertEqual(notify.Notifier(send=self.fake, env=env, settings_file=self.settings,
                                         notifications_file=os.path.join(self.home, "none.json")).target(),
                         ("https://ntfy.example", "t1", ""))

    def test_off_and_no_topic_send_nothing(self):
        self.notifier()("Probe passed")                                     # no topic anywhere
        self.write(self.notifications, {"ntfy": {"topic": "t1"}})
        self.notifier({"G3XN_NOTIFY": "off"})("Probe passed")
        self.notifier({"G3XN_NOTIFY": "desktop"})("Probe passed")
        self.write(self.settings, {"phone": False})
        self.notifier()("Probe passed")
        self.assertFalse(self.went.wait(0.3))
        self.assertEqual(self.sent, [])
        self.write(self.settings, {"phone": True, "desktop": False})
        self.notifier({"G3XN_NOTIFY": "phone"})("Probe passed")
        self.assertTrue(self.went.wait(5))

    def test_a_failed_send_is_logged_not_raised(self):
        self.write(self.notifications, {"ntfy": {"topic": "t1"}})

        def broken(*args):
            self.went.set()
            raise OSError("the network is down")
        with self.assertLogs("g3xn.notify", "WARNING") as logs:
            notify.Notifier(send=broken, env={}, settings_file=self.settings,
                            notifications_file=self.notifications)("Probe passed")
            self.assertTrue(self.went.wait(5))
            for _ in range(100):
                if logs.records:
                    break
                threading.Event().wait(0.02)
        self.assertIn("the network is down", logs.output[0])
        self.assertNotIn("t1", logs.output[0])

    def test_bad_settings_files_read_as_empty(self):
        with open(self.settings, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.write(self.notifications, ["not", "a", "dict"])
        self.assertIsNone(self.notifier().target())
        self.assertEqual(notify.wanted({}, self.settings), {"phone": True, "desktop": True})

    def test_ntfy_post_body(self):
        calls = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, n=-1):
                return b'{"id": "x"}'

        def opener(request, timeout):
            calls.append((request.full_url, request.get_method(), json.loads(request.data), dict(request.headers),
                          timeout))
            return Response()
        notify.ntfy("https://ntfy.example/", "t1", "tok", "g3xn", "Probe passed", urlopen=opener)
        url, method, body, headers, timeout = calls[0]
        self.assertEqual((url, method, timeout), ("https://ntfy.example/", "POST", 5))
        self.assertEqual(body, {"topic": "t1", "title": "g3xn", "message": "Probe passed", "priority": 3})
        self.assertEqual(headers["Authorization"], "Bearer tok")


if __name__ == "__main__":
    unittest.main()
