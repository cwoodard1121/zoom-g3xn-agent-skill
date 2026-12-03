"""MCP server: lets any MCP client (Claude Code, Claude Desktop, ...) design
and play tones on a connected Zoom G3n / G3Xn, or a B1X FOUR bass pedal (pedal_mode).

    g3xn-mcp            # stdio transport

While the g3xn daemon (the desktop app) is running it owns the pedal, so tool
calls go through it and the app shows every change; otherwise each call opens
the pedal itself. The app drives one pedal at a time too: pedal_mode shows the
app's pedal and switches the app.

Tones use the same JSON format as the CLI:
    {"name": "BLUES", "volume": 90,
     "chain": [{"effect": "TS Drive", "on": true, "knobs": {"Gain": 40}}, ...]}
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from . import Pedal, PedalError, gig, models, service

try:
    from mcp.server.mcpserver import MCPServer as _Server   # mcp >= 2
except ImportError:
    from mcp.server.fastmcp import FastMCP as _Server       # mcp 1.x

INSTRUCTIONS = """Controls a Zoom pedal over USB: a G3Xn guitar pedal, or a B1X FOUR bass pedal.
One at a time: pedal_mode shows which one, and switches when the user says which pedal they are on
(bass, B1X FOUR -> "b1xfour"; guitar, G3Xn -> "g3xn"). pedal_status gives that pedal's chain size and
scratch slot; build tones for that pedal with its own effects (find_effects).
Workflow: audition(tone) to hear a tone on the scratch slot, tweak(...) to adjust it live while the
user plays, save_to_slot(n) only when the user says to keep it. When the user names a slot that holds
a patch, or says to save over it, save over it (replace=true): the old patch is kept in a file. Don't
pick a slot that holds a patch on your own; pick an Empty one or ask. Knob values are the raw numbers the pedal stores; each
result also has `shown`, the text on the pedal's screen, which is what the user sees.
Gigs saved in the g3xn app: saved_gigs, get_gig, edit_gig (one change to every song; preview
first), load_saved_gig, and check_gig to find and undo changes made on the pedal during a show.
Level match (the app's Levels screen) walks Cameron's patches in order: the reference (UTB), then the
gig's songs, then his other patches. Each patch gets a DI recording, a measure of each version, his
approval, then a save. Cameron sets the rig on the screen: the setup switch (One cable or Two channels)
and the Guitar in and Aux in buttons. Ask him to press them: no tool sets them. The Two channels rig
sets its playback level with a one-time Hi-Z gain (level_match_hiz), or, Cameron's way, with a take
through the Hi-Z channel and a calibrate with solve "gain". level_match_tone says which half of a broken
loop to fix. Change one or two knobs per version, and say each change
in the pedal's words. Keep the level equal while Cameron judges tone. Play the whole take with its
stomps, and let him judge the stomped part last. Label the versions he compares (level_match_label:
"Softer", "Bolder") so he never looks up a number. Call level_match_decisions before each new version, and
save only what he approved. Read the PNG paths in a measure to see the waveform and the EQ. On the split
rig Cameron plays dry and stomps the song's switches. Read the logged stomps back to him before the first
measure. Past patch volume 120, raise a level effect after the amp (OutputBST, Gt GEQ 7 VOL or the amp's
VOL). Never add gain before the amp. Keep compression light and per song: no heavy squash with make-up
gain."""

DAEMON_FILE = os.path.join(os.path.expanduser("~"), ".g3xn", "daemon.json")
GIGS_FOLDER = gig.FOLDER    # the app's saved gigs (G3Xn); the bass pedal keeps its own
open_pedal = Pedal          # tests swap in a virtual pedal

server = _Server("g3xn", instructions=INSTRUCTIONS)


def _pedal(direct, method, path, body=None, needs_pedal=True):
    """Run a tool through the g3xn daemon when it is running (the app owns the pedal then),
    otherwise open the pedal for this one call (needs_pedal=False: call direct(None)).
    The app is on one pedal (guitar or bass) and its tools are that pedal's, whatever the mode file says.
    Errors come back as {"error": ...}."""
    url = _daemon_url()
    if url:
        try:
            return _http(url, method, path, body)
        except urllib.error.HTTPError as err:
            reply = json.loads(err.read() or b"{}")
            return {"error": reply.get("error") or str(reply.get("detail") or err)}
        except urllib.error.URLError:
            if os.environ.get("G3XN_DAEMON"):               # started by that daemon: never go round it
                return {"error": "the g3xn app isn't running any more"}
            # stale daemon.json: no daemon running
    try:
        if not needs_pedal:
            return direct(None)
        with open_pedal() as pedal:
            return direct(pedal)
    except (PedalError, KeyError, ValueError, IndexError) as err:
        return {"error": err.args[0] if isinstance(err, KeyError) and err.args else str(err)}


def _daemon_url():
    """G3XN_DAEMON (set by the app for its own Claude chat), else the running daemon's file."""
    if os.environ.get("G3XN_DAEMON"):
        return os.environ["G3XN_DAEMON"]
    try:
        with open(DAEMON_FILE) as f:
            return json.load(f)["url"]
    except (OSError, ValueError, KeyError):
        return None


def _http(url, method, path, body):
    req = urllib.request.Request(url + path, method=method,
                                 headers={"Content-Type": "application/json", "X-G3xn-Source": "claude"},
                                 data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def _status_from_daemon(snap):
    """The daemon's /api/status in the same shape as service.status."""
    return dict(snap.get("pedal") or {}, current_slot=snap["current_slot"], current_name=snap["current_name"],
                scratch_slot=snap["scratch_slot"], auditioning=snap["current_slot"] == snap["scratch_slot"],
                connection=snap["connection"], problem=snap["problem"], via="g3xn app")


# --- looking around ---

@server.tool()
def pedal_mode(pedal: str = "") -> dict:
    """Which pedal g3xn drives: "g3xn" (G3Xn, guitar) or "b1xfour" (B1X FOUR, bass). Pass `pedal` to
    switch when the user says which one is plugged in. Each keeps its own effects, scratch slot and backups."""
    try:
        want = models.get(pedal).key if pedal else ""
        return _app_mode(want) or service.mode(want)
    except ValueError as err:
        return {"error": str(err)}


def _app_mode(want=""):
    """pedal_mode through the running app: its pedal, or switch it and wait until it is back on
    the other pedal. None when no app is running."""
    url = _daemon_url()
    if not url:
        return None
    try:
        if want and _http(url, "POST", "/api/mode", {"pedal": want})["restarting"]:
            deadline = time.time() + 30
            while time.time() < deadline:               # the app restarts its pedal side on the same address
                time.sleep(0.3)
                try:
                    if _http(url, "GET", "/api/mode", None)["mode"] == want:
                        break
                except (urllib.error.URLError, OSError, KeyError):
                    pass
            else:
                return {"error": "the g3xn app did not come back on the %s" % models.get(want).name}
        now = _http(url, "GET", "/api/mode", None)
    except urllib.error.HTTPError as err:
        reply = json.loads(err.read() or b"{}")
        return {"error": reply.get("error") or str(reply.get("detail") or err)}
    except (urllib.error.URLError, OSError):
        if os.environ.get("G3XN_DAEMON"):
            return {"error": "the g3xn app isn't running any more"}
        return None                                     # stale daemon.json: no app running
    if os.environ.get("G3XN_PEDAL"):
        models.pin(now["mode"])                         # the app's own chat: follow its pedal
    choices = {m["key"]: "%s (%s)" % (m["name"], m["kind"]) for m in now.pop("modes")}
    now.pop("name", None)
    return dict(now, switched=bool(want), choices=choices, via="g3xn app")


@server.tool()
def pedal_status() -> dict:
    """Pedal model, firmware, the patch it is on, and the scratch slot used for auditions."""
    result = _pedal(service.status, "GET", "/api/status")
    return _status_from_daemon(result) if "connection" in result else result


@server.tool()
def list_patches() -> dict:
    """Every slot number and patch name ("Empty" = free slot). On the G3Xn slots 1-75 are Zoom factory
    demos; on the B1X FOUR the factory patches fill the first slots."""
    return _pedal(service.list_patches, "GET", "/api/patches")


@server.tool()
def get_patch(slot: int) -> dict:
    """A slot's effect chain and knobs as tone JSON. If the pedal is on that slot, this is what is
    playing right now (including unsaved tweaks) and includes `shown` screen values."""
    return _pedal(lambda p: service.get_patch(p, slot), "GET", "/api/patches/%d" % slot)


@server.tool()
def find_effects(query: str = "", group: str = "") -> dict:
    """Search the active pedal's effects by name or description (e.g. "fuzz", "SVT", "spring"): 162 on
    the G3Xn, 80 on the B1X FOUR. group: DYNAMICS, FILTER, DRIVE, AMP, CABINET, MODULATION, SFX, DELAY,
    REVERB, PEDAL (and LOOPER, RHYTHM on the G3Xn). `positions` 2 = a two-screen effect: on the G3Xn it
    takes 2 of the 7 chain positions; the B1X FOUR holds 5 effects whatever their size."""
    return _pedal(lambda p: service.find_effects(query, group), "GET",
                  "/api/effects?" + urllib.parse.urlencode({"query": query, "group": group}), needs_pedal=False)


@server.tool()
def effect_details(name: str) -> dict:
    """One effect's knobs: name, range (0..max), the pedal's default, and what each knob does."""
    return _pedal(lambda p: service.effect_details(name), "GET", "/api/effects/" + urllib.parse.quote(name, safe=""),
                  needs_pedal=False)


# --- hearing tones ---

@server.tool()
def audition(tone: dict | None = None, slot: int | None = None, reason: str = "") -> dict:
    """Play a tone on the pedal right now, on the scratch slot (nothing of the user's is changed).
    Pass `tone` (tone JSON: name, volume 0-120, chain of {effect, on, knobs}; effects in signal
    order, max 7 positions, unset knobs use defaults) or `slot` to audition a copy of a stored patch.
    `reason`: a few words on what you were going for; the g3xn app shows it in its history."""
    return _pedal(lambda p: service.audition(p, tone, slot), "POST", "/api/audition",
                  {"tone": tone, "slot": slot, "reason": reason})


@server.tool()
def tweak(changes: list[dict] | None = None, volume: int | None = None, name: str | None = None,
          reason: str = "") -> dict:
    """Adjust the tone being auditioned, live (under 0.1 s). Each change is
    {"effect": "FD TWNR", "knob": "Treble", "value": 40} or {"effect": "TS Drive", "on": false}.
    `effect` may be a name or its 1-based chain number. Make several related changes in one call.
    `reason`: why, in the user's terms ("too ice-picky"); the g3xn app shows it in its history."""
    return _pedal(lambda p: service.tweak(p, changes, volume, name), "POST", "/api/tweak",
                  {"changes": changes or [], "volume": volume, "name": name, "reason": reason})


@server.tool()
def change_chain(tone: dict, reason: str = "") -> dict:
    """Replace the auditioned tone with a new chain (add/remove/reorder effects). Same as audition,
    but keeps you on the scratch slot. Use tweak for knob-only changes; it is faster."""
    return audition(tone=tone, reason=reason)


@server.tool()
def save_to_slot(slot: int, name: str | None = None, replace: bool = False) -> dict:
    """Store the tone being auditioned into `slot` and switch the pedal to it. Only do this when the
    user asks. A slot that isn't Empty needs replace=true: pass it when the user named that slot or said
    to save over it. The old patch is kept in a file first."""
    return _pedal(lambda p: service.save_to_slot(p, slot, name, replace), "POST", "/api/patches/%d/save" % slot,
                  {"name": name, "replace": replace})


@server.tool()
def write_tone(tone: dict, slot: int, replace: bool = False) -> dict:
    """Write a tone straight into a slot without auditioning it. A slot that isn't Empty needs
    replace=true: pass it when the user named that slot or said to save over it. The old patch is
    kept in a file first."""
    return _pedal(lambda p: service.write_tone(p, tone, slot, replace), "PUT", "/api/patches/%d" % slot,
                  {"tone": tone, "replace": replace})


@server.tool()
def stage(song: str | None = None, line: str | None = None, part: str | None = None, at: float | None = None,
          nudge: float | None = None, action: str | None = None, live: bool = True) -> dict:
    """Move the g3xn app's stage view (the gig song on screen and where its words are), or with
    nothing given, say where it is now.

    When the user says where the band is or where to go ("we're at 'way on down south' in
    Sultans", "skip to the solo", "next song", "you're two bars behind", "stop the words"), use
    this, not the tone tools. song: a title or part of one ("sultans"), or the song's number in
    the set (1 = first). line: a bit of the words. part: "chorus", "second verse", "last chorus",
    "solo". at: seconds into the song. nudge: bars, + when the band is ahead of the words, -
    when behind. action: "pause", "go" or "top". live: it's where the band is right now (allow
    for the time since it was said); false for "skip to" / "go to".
    The app must be running with Stage open."""
    move = {k: v for k, v in dict(song=song, line=line, part=part, at=at, nudge=nudge, action=action).items() if v is not None}
    no_app = lambda _: {"error": "the g3xn app isn't running: open it, with Stage showing"}
    if not move:
        return _pedal(no_app, "GET", "/api/stage", needs_pedal=False)
    return _pedal(no_app, "POST", "/api/stage", dict(move, live=live), needs_pedal=False)


@server.tool()
def guitar(slot: int | None = None, name: str | None = None) -> dict:
    """Which guitar a tone is for ("Strat", "Les Paul"...), kept by slot (the pedal can't store it).
    With slot and name: name it (name "" forgets it). Without: every slot's guitar and the guitars
    named so far. When you make or save a tone for the user, name the guitar they said they play it on."""
    from .guitars import FILE, Guitars
    if slot is not None and name is not None:
        return _pedal(lambda p: (Guitars(FILE).set(slot, name), Guitars(FILE).info())[1], "PUT", "/api/guitars/%d" % slot,
                      {"guitar": name}, needs_pedal=False)
    return _pedal(lambda p: Guitars(FILE).info(), "GET", "/api/guitars", needs_pedal=False)


@server.tool()
def load_gig(gig: dict, confirm: bool = False) -> dict:
    """Load a setlist into consecutive slots. gig = {"name", "start_slot", "patches": [entries]}, each
    entry {"song", "tone": tone JSON} or {"song", "from_slot": n} (optionally "slot" to pin it).
    Without confirm=true this only returns the plan: show it to the user, especially any
    overwrites_real_patch, and call again with confirm=true once they agree. Writing always backs up
    every slot first."""
    if not confirm:
        return _pedal(lambda p: service.plan_gig(p, gig), "POST", "/api/gigs/plan", gig)
    return _pedal(lambda p: service.load_gig(p, gig), "POST", "/api/gigs/load", gig)


@server.tool()
def export_gig(first_slot: int, last_slot: int, name: str = "Exported gig") -> dict:
    """Read a run of slots as a gig (full tone JSON for each non-Empty slot), to save or edit."""
    query = urllib.parse.urlencode({"first_slot": first_slot, "last_slot": last_slot, "name": name})
    return _pedal(lambda p: service.export_gig(p, first_slot, last_slot, name), "GET", "/api/gigs/export?" + query)


# --- the app's saved gigs ---

def _library():
    model = models.active()
    return gig.GigLibrary(GIGS_FOLDER if model.key == "g3xn" else os.path.join(models.HOME, model.key, "gigs"))


def _saved(gig_id):
    try:
        return _library().get(gig_id)
    except OSError:
        raise KeyError("no saved gig %r; saved_gigs lists them" % gig_id)


@server.tool()
def gigs_on_github(action: str = "status") -> dict:
    """Move the app's gigs between computers through the user's GitHub (a private repo,
    <login>/g3xn-gigs). action: "status" (signed in? which repo? last sync), "send" (every gig here
    goes up; this computer's version wins), "get" (every gig there comes down; GitHub's wins). Signing
    in is done in the app's Gigs view, or with `gh auth login`."""
    if action not in ("status", "send", "get"):
        return {"error": "action is status, send or get"}

    def here(_):
        from .gig import GigLibrary
        from .gigsync import GigSync
        sync = GigSync({m.key: GigLibrary(GIGS_FOLDER if m.key == "g3xn" else m.gigs_folder)
                        for m in models.MODELS.values()})
        return sync.status() if action == "status" else getattr(sync, action)()
    try:
        return _pedal(here, "GET" if action == "status" else "POST",
                      "/api/github" if action == "status" else "/api/github/" + action, needs_pedal=False)
    except Exception as err:            # SyncError when the app isn't running
        return {"error": str(err)}


@server.tool()
def saved_gigs() -> dict:
    """The gigs (setlists) saved in the g3xn app: id, name, songs, first slot, when each was last
    loaded, which one is on the pedal (active) and which is locked for a show."""
    return _pedal(lambda p: {"gigs": _library().list()}, "GET", "/api/setlists", needs_pedal=False)


@server.tool()
def get_gig(gig_id: str) -> dict:
    """A saved gig's songs: each with its tone (or the slot it copies), tempo, key and notes, plus
    which slots it was last loaded into."""
    return _pedal(lambda p: gig.shown(_saved(gig_id)), "GET", "/api/setlists/%s" % urllib.parse.quote(gig_id),
                  needs_pedal=False)


@server.tool()
def edit_gig(gig_id: str, edit: dict, save: bool = False) -> dict:
    """Make one change to every song of a saved gig ("every reverb down 10%", "a venue EQ on every
    song"). edit is one of:
      {"change": "knob", "effects": "reverb", "knob": "Mix", "percent": -10}   (or "by": n, "to": n)
      {"change": "volume", "by": 5}
      {"change": "off", "effects": "delay"}   (or "on")
      {"change": "add", "effect": "Gt GEQ", "at": 1, "knobs": {...}}   (at: chain number; default end)
      {"change": "remove", "effects": "Comp"}
    effects: a group (reverb, delay, drive, amp, cabinet, modulation, filter, dynamics, pedal,
    sfx), an effect name, a list, or "all". percent is of each knob's current value.
    First call with save=false: it returns what each song would get and why any are left alone
    (no match, wouldn't fit on the pedal). Tell the user, then call with save=true. This changes
    the saved gig only; load_saved_gig puts it on the pedal."""
    return _pedal(lambda p: service.edit_gig(p, _library(), _saved(gig_id)["id"], edit, save),
                  "POST", "/api/setlists/%s/batch" % urllib.parse.quote(gig_id), {"edit": edit, "save": save})


@server.tool()
def load_saved_gig(gig_id: str, confirm: bool = False) -> dict:
    """Put a saved gig on the pedal. Without confirm=true this only returns the plan: show it to the
    user, especially any overwrites_real_patch (replaces_own means the slot already holds this gig's
    own song), and call again with confirm=true once they agree. Every slot is backed up first."""
    path = "/api/setlists/%s/" % urllib.parse.quote(gig_id)
    if not confirm:
        return _pedal(lambda p: service.plan_gig(p, _saved(gig_id)), "POST", path + "plan")
    return _pedal(lambda p: service.load_saved_gig(p, _library(), _saved(gig_id)["id"]), "POST", path + "load")


@server.tool()
def check_gig(gig_id: str, restore: bool = False) -> dict:
    """Which songs of a loaded gig changed on the pedal since it was loaded (turning a knob on the
    pedal autosaves into the slot), e.g. "Hall Mix 40 → 55". restore=true puts them back (the
    changed versions are backed up first, and the pedal stays on its patch); ask the user first,
    since it undoes their changes."""
    def direct(p):
        loaded = (_saved(gig_id).get("loaded") or {}).get("slots")
        if not loaded:
            raise ValueError("that gig hasn't been loaded to the pedal yet")
        return service.restore_gig(p, loaded) if restore else service.check_gig(p, loaded)
    return _pedal(direct, "POST", "/api/setlists/%s/%s" % (urllib.parse.quote(gig_id), "restore" if restore else "check"))


@server.tool()
def select_patch(slot: int) -> dict:
    """Switch the pedal to a stored patch (nothing is changed)."""
    return _pedal(lambda p: service.select_patch(p, slot), "POST", "/api/patches/%d/select" % slot)


@server.tool()
def backup_pedal(folder: str = "") -> dict:
    """Copy every slot to .zptc files (default: ~/g3xn-backups/<timestamp>). Do this before
    writing several slots."""
    return _pedal(lambda p: service.backup(p, folder), "POST", "/api/backup", {"folder": folder})


@server.tool()
def tuner(seconds: float = 8.0) -> dict:
    """Turn on the tuner for a few seconds while the user plays a string; returns the notes seen and
    how far off they were (meter: negative = flat, 0 = in tune, positive = sharp)."""
    return _pedal(lambda p: service.tuner(p, seconds), "POST", "/api/tuner/read", {"seconds": seconds})


# --- level match (only through the app) ---

WAIT_POLL = 1.0         # seconds between two looks at a running job
WAIT_SECONDS = 270      # a waiting tool gives up before the 300 s MCP timeout
NO_APP = "level match runs inside the g3xn app: start it (g3xn-app or g3xn-daemon) and try again"


def _lm(method, path, body=None):
    """Call /api/levelmatch<path> on the running app. Without it: {"error": NO_APP}."""
    return _pedal(lambda _: {"error": NO_APP}, method, "/api/levelmatch" + path, body, needs_pedal=False)


def _patch_path(patch, rest=""):
    return "/patches/" + urllib.parse.quote(patch, safe="") + rest


def _poll(until):
    """GET the job every WAIT_POLL seconds until until(reply) is true, an error comes back or WAIT_SECONDS
    pass. Returns the last reply."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        reply = _lm("GET", "/job")
        if "error" in reply or until(reply) or time.monotonic() >= deadline:
            return reply
        time.sleep(WAIT_POLL)


def _lm_wait(started, wait=True):
    """A job a tool just started. With wait: its result once it ends, or {"error"} when it failed, or
    {"job", "waiting"} when it still runs after WAIT_SECONDS. Without wait: the job."""
    if not wait or "error" in started:
        return started

    def ended(reply):
        return reply["last"] is not None and reply["last"]["job"]["id"] == started["id"]
    reply = _poll(ended)
    if "error" in reply:
        return reply
    if not ended(reply):
        return {"job": reply["job"], "waiting": "still running: call level_match_job(wait=true)"}
    last = reply["last"]
    return {"error": last["error"]} if last["error"] else last["result"]


def _given(**fields):
    """The fields that are not None: what a tool sends, so the rest keep their value."""
    return {k: v for k, v in fields.items() if v is not None}


@server.tool()
def level_match_status(patch: str = "") -> dict:
    """Level match as the Levels screen shows it. No patch: the rig, the cable, the job, the queue (each
    patch's plan and status), the DI clips and the reference. rig.setup says which rig: swap (One cable)
    or split (Two channels). With a patch id ("p107"): that patch's versions with their measures,
    listens, notes and decisions."""
    return _lm("GET", _patch_path(patch) if patch else "")


@server.tool()
def level_match_setup(backup: str = "", gig: str = "", output_device: str = "", input_device: str = "",
                      playback_gain_db: float | None = None, replace: bool = False) -> dict:
    """Set the sound devices and start the walk-through. output_device and input_device are part of a
    device's name ("BenQ", "Rocksmith"). backup is a backup folder's name or path, and gig a saved gig's
    id: the queue is the reference, the gig's songs in set order, then the backup's other patches. A
    walk-through with work in it needs replace=true. Ask Cameron to press Guitar in or Aux in.
    playback_gain_db is for the swap rig: the split rig sets its own, from the Hi-Z gain or a calibrate
    with solve "gain"."""
    rig = _given(output=output_device or None, input=input_device or None, playback_gain_db=playback_gain_db)
    if rig:
        reply = _lm("PUT", "/rig", rig)
        if "error" in reply or not backup:
            return reply
    if backup:
        return _lm("POST", "/queue", {"backup": backup, "gig": gig or None, "replace": replace})
    return _lm("GET", "")


@server.tool()
def level_match_patch(patch: str, song: str | None = None, clip: str | None = None, start_s: float | None = None,
                      seconds: float | None = None, stomp_effects: list[str] | None = None,
                      stomps: list[dict] | None = None, target_slot: int | None = None, show: bool = True) -> dict:
    """Change a walk-through patch. Arguments left out keep their value. clip is the DI it plays (""
    for none). start_s and seconds pick the excerpt (seconds 0: to the clip's end). stomp_effects are
    the effects Cameron stomps in the song. stomps are typed stomps, [{"at_s", "effect", "on"}], when
    the recording logged none. target_slot is the slot it saves to (0 for none). show: the Levels
    screen shows this patch."""
    body = _given(song=song, clip=clip, start_s=start_s, seconds=seconds, stomp_effects=stomp_effects,
                  stomps=stomps, target_slot=target_slot)
    if clip == "":
        body["clip"] = None
    if target_slot == 0:
        body["target_slot"] = None
    return _lm("PUT", _patch_path(patch), dict(body, current=show))


@server.tool()
def level_match_check(kind: str = "calibrate", clip: str = "", start_s: float = 5.0, seconds: float = 15.0,
                      solve: str = "", wait: bool = True) -> dict:
    """Check the loop. kind "probe": test chirps for the delay, gain, noise, hum and echo, with the aux
    in. kind "calibrate": play a DI excerpt (clip, from start_s for seconds; seconds 0 to its end) and
    solve the playback gain (solve "gain") or the recorder offset (solve "offset": after the monitor dial
    moved). solve defaults to "gain" until the playback gain is solved on the rig. On the split rig a
    gain solve plays a Hi-Z take through the Empty patch and stands in for the Hi-Z gain. Measure waits
    for a passing calibrate."""
    if kind == "probe":
        started = _lm("POST", "/probe", {})
    elif kind == "calibrate":
        started = _lm("POST", "/calibrate", {"clip": clip or None, "start_s": start_s, "seconds": seconds,
                                             "solve": solve or None})
    else:
        return {"error": "kind is probe or calibrate"}
    return _lm_wait(started, wait)


@server.tool()
def level_match_hiz(wait: bool = True) -> dict:
    """The split rig's one-time Hi-Z gain: chirps from the aux into the Hi-Z channel set the playback
    gain. Start it only after Cameron says the aux is in the Hi-Z channel."""
    return _lm_wait(_lm("POST", "/hiz", {}), wait)


@server.tool()
def level_match_tone(wait: bool = True) -> dict:
    """A 2 s test tone (440 Hz, -20 dBFS peak) through the loop. verdict says which half of the loop is
    broken: nothing came back (the aux cable, the pedal output or the monitor knob), too loud (the monitor
    knob), or noise (the guitar volume). It needs no cable, no probe and no queue, and changes nothing."""
    return _lm_wait(_lm("POST", "/tone", {}), wait)


@server.tool()
def level_match_record(clip: str, song: str = "", patch: str = "", replace: bool = False, wait: bool = False) -> dict:
    """Record a DI clip: Cameron plays the song's part dry. Guitar volume at 9. The take starts when he
    plays and ends after 10 s of quiet. patch ("p107") gives the patch this DI; the split rig needs it.
    A clip name that exists needs replace=true. Without wait it returns the job at once: tell Cameron
    to play, then call level_match_job(wait=true)."""
    return _lm_wait(_lm("POST", "/record", {"clip": clip, "song": song, "patch": patch or None,
                                            "replace": replace}), wait)


@server.tool()
def level_match_listen(patch: str, version: int | None = None, seconds: float = 60.0, wait: bool = True) -> dict:
    """Record Cameron playing live through a version (default the newest) for up to `seconds`, and
    measure his take. The swap rig only, with the guitar in."""
    return _lm_wait(_lm("POST", _patch_path(patch, "/listen"), _given(version=version, seconds=seconds)), wait)


@server.tool()
def level_match_measure(patch: str, version: int | None = None, from_version: int | None = None,
                        changes: list[dict] | None = None, volume: int | None = None, tone: dict | None = None,
                        why: str = "", start_s: float | None = None, seconds: float | None = None,
                        label: str = "", wait: bool = True) -> dict:
    """Play the patch's DI through a version and measure the take: loudness, peak, squash, EQ against
    the DI and the reference, with paths to a waveform PNG and an EQ PNG. version measures that version
    again. A new version: from_version (default the newest) with changes (as tweak's: {"effect",
    "knob", "value"} or {"effect", "on"}) and volume, or a whole tone. why says the change in the
    pedal's words. start_s and seconds pick another excerpt. label ("Softer", "Bolder", up to 24
    characters) names the version on Cameron's Compare list, as level_match_label does. It lands when the
    measure ends, unless Cameron changed that version's label while it ran."""
    body = _given(version=version, from_version=from_version, changes=changes, volume=volume, tone=tone,
                  start_s=start_s, seconds=seconds, label=label or None)
    return _lm_wait(_lm("POST", _patch_path(patch, "/measure"), dict(body, why=why)), wait)


@server.tool()
def level_match_note(patch: str, text: str, kind: str = "note", version: int | None = None) -> dict:
    """A note on a patch, shown on the Levels screen. kind: "proposal" (the tone you plan, before the
    first new version), "finding", "question" or "note"."""
    return _lm("POST", _patch_path(patch, "/notes"), {"text": text, "kind": kind, "version": version})


@server.tool()
def level_match_decisions(since: float = 0.0, patch: str = "") -> dict:
    """Cameron's decisions newer than `since`, across the walk-through or for one patch, oldest first.
    Pass the reply's `now` as `since` next time. Call it before each new version."""
    return _lm("GET", "/decisions?" + urllib.parse.urlencode({"since": since, "patch": patch}))


@server.tool()
def level_match_decide(patch: str, decision: str, version: int | None = None, text: str = "") -> dict:
    """Record a decision: "approve", "deny", "remove" or "note", on a version (default the newest
    measured). Record only a decision Cameron made. Put his words in text."""
    return _lm("POST", _patch_path(patch, "/decision"), {"decision": decision, "version": version, "text": text})


@server.tool()
def level_match_label(patch: str, version: int, label: str | None = None, picked: bool | None = None) -> dict:
    """Label a version for Cameron's Compare list, or record his pick, so he never looks up which version is
    which. label: up to 24 characters ("Softer", "Bolder", "Your patch"); "" clears it. A patch has one
    version per label: the label moves from the version that had it. It shows as the version's `tag`.
    picked: true when Cameron picks this version, false to clear his pick. Record only a pick he made.
    Arguments left out keep their value."""
    body = _given(label=label or None, picked=picked)
    if label == "":
        body["label"] = None
    return _lm("PUT", _patch_path(patch, "/versions/%d" % version), body)


@server.tool()
def level_match_save(patch: str, slot: int | None = None, replace: bool = False) -> dict:
    """Write the approved version into its slot (default its target slot, else the next Empty one) and
    switch the pedal to it. A slot that holds a patch needs replace=true and the slot named; the old
    patch is kept in a file. Ask Cameron before you save."""
    return _lm("POST", _patch_path(patch, "/save"), {"slot": slot, "replace": replace})


@server.tool()
def level_match_job(wait: bool = False, stop: bool = False, keep: bool = True) -> dict:
    """The job running now and how the last one ended ({job, last}; last.result or last.error). wait:
    until no job runs. stop: end the running job; keep=true keeps a recording so far."""
    if stop:
        reply = _lm("POST", "/job/stop", {"keep": keep})
        if "error" in reply:
            return reply
    return _poll(lambda reply: reply["job"] is None) if wait else _lm("GET", "/job")


def main():
    server.run()


if __name__ == "__main__":
    main()
