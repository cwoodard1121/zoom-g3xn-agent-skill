"""A short notice when a level match job ends: "Sultans of Swing v6 measured: +0.1 LU vs UTB, 0 clips".

The engine works out the text with message() and puts it in the done event as `notice`. The desktop
app shows it as a Windows toast. The daemon sends it to the phone through ntfy with Notifier.

    notice = Notifier()          # reads the settings on each send
    notice("Record all done: 12 songs, 1 too hot")

Settings, read on each send:

    G3XN_NOTIFY=off              no notices; "phone" or "desktop" keeps only that one
    ~/.g3xn/notify.json          {"phone": true, "desktop": true,
                                  "ntfy": {"server": "https://ntfy.sh", "topic": "...", "token": ""}}

The ntfy topic comes from G3XN_NTFY_TOPIC (with G3XN_NTFY_SERVER and G3XN_NTFY_TOKEN), else
notify.json, else the ntfy section of the notifications project's config.json: the file NOTIFY_CONFIG
names, else ~/Desktop/Projects/notifications/config.json. With no topic, nothing is sent.

A send runs on its own thread with a 5 s timeout. A failure is logged, never raised, so a job never
waits on the network."""
import json
import logging
import os
import threading
import urllib.request

TITLE = "g3xn"
TIMEOUT = 5
SERVER = "https://ntfy.sh"
HOT_DB = -1.0                   # a take that peaks over this is too hot
SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".g3xn", "notify.json")
NOTIFICATIONS_FILE = os.path.join(os.path.expanduser("~"), "Desktop", "Projects", "notifications", "config.json")
KINDS = {"probe": "Probe", "hiz": "Hi-Z gain", "calibrate": "Calibrate", "record": "Record", "measure": "Measure",
         "listen": "Listen", "record_all": "Record all"}
MAX_TEXT = 300

log = logging.getLogger("g3xn.notify")


def message(last, about=None):
    """The notice for a job that ended. last: the LmDone {job, result, error}. about: the job's patch,
    {name, song}, or None. It never raises: an odd result reads "<Kind> ended"."""
    kind = last["job"]["kind"]
    name = KINDS.get(kind) or kind.replace("_", " ").capitalize()
    label = ((about or {}).get("song") or (about or {}).get("name") or "") if last["job"].get("patch") else ""
    whole = "%s of %s" % (name, label) if label else name
    try:
        text = _text(kind, name, label, whole, last["result"], last["error"])
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        text = None
    return (text or whole + " ended")[:MAX_TEXT]


def _text(kind, name, label, whole, result, error):
    if error == "stopped":
        return whole + " stopped"
    if error:
        return "%s failed: %s" % (whole, error)
    if kind == "measure":
        metrics = result["measure"]["metrics"]
        gap = metrics["vs_reference_lu"]
        vs = "no reference yet" if gap is None else "%+.1f LU vs UTB" % gap
        return "%s v%d measured: %s, %d clips" % (label or "the patch", result["n"], vs, metrics["clipped"])
    if kind == "record_all":
        stopped = "stopped" if result["stopped"] else "done"
        text = "Record all %s: %s, %d too hot" % (stopped, _songs(result["recorded"]), result["too_hot"])
        return text + (", %d skipped" % result["skipped"] if result["skipped"] else "")
    if kind == "record":
        text = "%s DI recorded: %.0f s, peak %.1f dBFS" % (label or "the", result["seconds"], result["peak_db"])
        return text + (", %d problems" % len(result["problems"]) if result["problems"] else "")
    if kind == "listen":
        return "%s listen done: %.1f LUFS" % (label or "the patch", result["levels"]["loudness_lufs"])
    if kind in ("probe", "hiz", "calibrate"):
        failed = [c["text"] for c in result["checks"] if not c["passed"]]
        if failed or not result["passed"]:
            return "%s failed: %s" % (name, failed[0] if failed else "a check did not pass")
        if kind == "calibrate":
            return "Calibrate passed: playback gain %+.1f dB" % result["playback_gain_db"]
        if kind == "hiz":
            return "Hi-Z gain passed: %+.1f dB" % result["gain_db"]
        return name + " passed"
    return None


def _songs(n):
    return "%d song%s" % (n, "" if n == 1 else "s")


def wanted(env=None, settings_file=SETTINGS_FILE):
    """{phone, desktop}: which notices are on. G3XN_NOTIFY wins over notify.json."""
    env = os.environ if env is None else env
    settings = _read(settings_file)
    on = {key: settings.get(key) is not False for key in ("phone", "desktop")}
    say = (env.get("G3XN_NOTIFY") or "").strip().lower()
    if say in ("off", "0", "false", "no", "none"):
        return {"phone": False, "desktop": False}
    if say in ("phone", "desktop"):
        return {key: on[key] and key == say for key in on}
    return on


def ntfy(server, topic, token, title, text, urlopen=None):
    """Post one ntfy message, as the notifications project does: JSON to the server root."""
    body = json.dumps({"topic": topic, "title": title, "message": text, "priority": 3}).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "g3xn"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(server.rstrip("/") + "/", data=body, headers=headers, method="POST")
    with (urlopen or urllib.request.urlopen)(request, timeout=TIMEOUT) as response:
        response.read(65536)


class Notifier:
    """notice(text): send text to the phone through ntfy, on its own thread, when the phone notice is
    on and a topic is set. send(server, topic, token, title, text) does the posting (default: ntfy)."""

    def __init__(self, send=None, env=None, settings_file=SETTINGS_FILE, notifications_file=NOTIFICATIONS_FILE):
        self.send = send or ntfy
        self.env = os.environ if env is None else env
        self.settings_file, self.notifications_file = settings_file, notifications_file

    def target(self):
        """(server, topic, token) for ntfy, or None when no topic is set anywhere."""
        env = self.env
        if env.get("G3XN_NTFY_TOPIC"):
            return env.get("G3XN_NTFY_SERVER") or SERVER, env["G3XN_NTFY_TOPIC"], env.get("G3XN_NTFY_TOKEN") or ""
        for path in (self.settings_file, env.get("NOTIFY_CONFIG") or self.notifications_file):
            section = _read(path).get("ntfy")
            if isinstance(section, dict) and isinstance(section.get("topic"), str) and section["topic"]:
                server, token = section.get("server"), section.get("token")
                return (server if isinstance(server, str) and server else SERVER, section["topic"],
                        token if isinstance(token, str) else "")
        return None

    def __call__(self, text):
        if not wanted(self.env, self.settings_file)["phone"]:
            return
        target = self.target()
        if target is None:
            return
        threading.Thread(target=self._send, args=(target, text), name="g3xn notice", daemon=True).start()

    def _send(self, target, text):
        try:
            self.send(*target, TITLE, text)
        except Exception as err:            # the network, a bad server: logged, never raised
            log.warning("the phone notice was not sent: %s", type(err).__name__ + (": %s" % err if str(err) else ""))


def _read(path):
    """A JSON object from path, or {} when it is missing or not a JSON object."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
