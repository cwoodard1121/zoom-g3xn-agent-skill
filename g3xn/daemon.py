"""The g3xn daemon: one process that owns the pedal, for the app, Claude and the CLI.

    g3xn-daemon                  # http://127.0.0.1:8370, API docs at /docs
    g3xn-daemon --sim            # a virtual pedal (data/pedal_dump if present), no hardware;
                                 # Claude's tool calls keep going to the real pedal

MIDI ports are exclusive and the pedal answers one request at a time, so a
single worker thread holds the port and runs every pedal action in turn.
Between actions it watches the pedal (patch changes, knob turns, tuner) and
reconnects by itself when the pedal is unplugged or another program lets go.

Clients get live events from the WebSocket at /api/events:
    {"type": "status", ...}                      connection, what the pedal is doing
    {"type": "patches", "patches": [...]}        every slot's name (after connecting)
    {"type": "patch", "slot": 12, "name": ...}   a slot was written
    {"type": "current", "slot": 150, "name": ...} the pedal switched patches
    {"type": "live", "tone": {...}}              the tone playing now changed
    {"type": "history", "position": 4, "entries": [...]}   the time machine (see history.py)
    {"type": "tuner", "note": "E", "meter": -1}  while the tuner is on
    {"type": "levelmatch", "kind": "job", ...}   level match: its job (and on connect), "level" while it
                                                 records, "changed" (a patch, or null) and "done" (with
                                                 `notice`, one line for a phone or desktop notification)

The daemon writes ~/.g3xn/daemon.json while it runs, so g3xn-mcp sends its
tool calls here instead of opening the port itself.
"""
import argparse
import asyncio
import concurrent.futures
import contextlib
import json
import os
import queue
import socket
import tempfile
import threading
import time
from typing import Optional, Union

import uvicorn
from fastapi import Body, FastAPI, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import protocol as P
from . import audio, service
from . import gig as gig_files
from .gig import GigLibrary, shown as shown_gig
from .gigsync import GigSync, SyncError
from .chat import Chat, ChatError
from .footswitch import Footswitches
from .backups import Backups, write as write_backup
from . import tracks as track_files
from .tracks import Tracks
from .guitars import FILE as GUITARS_FILE, Guitars
from .history import History
from .levelmatch import BUSY as LM_BUSY, LevelMatch, NoAudio, NotFound as LmNotFound
from .notify import Notifier
from .patch import Patch
from .lyrics import LyricsError
from . import lyrics as lyric_search
from .remote import COOKIE, Remote
from .remote import DEFAULT_PORT as REMOTE_PORT
from . import models
from .pedal import Pedal, PedalError
from .voice import Talk

DEFAULT_PORT = 8370
DISCOVERY_FILE = os.path.join(os.path.expanduser("~"), ".g3xn", "daemon.json")
HISTORY_FILE = os.path.join(os.path.expanduser("~"), ".g3xn", "history.json")
GIGS_FOLDER = gig_files.FOLDER
TRACKS_FOLDER = track_files.FOLDER
REMOTE_FILE = os.path.join(os.path.expanduser("~"), ".g3xn", "remote.json")
MIDI_FILE = os.path.join(os.path.expanduser("~"), ".g3xn", "midi.json")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI_DIR = os.path.join(REPO, "app", "dist")          # the built web UI (npm run build in app/)
RETRY_SECONDS = 2.0
WATCH_SECONDS = 1.0


class NotConnected(PedalError):
    pass


# --- the worker thread that owns the pedal ---

class PedalWorker(threading.Thread):
    """Runs pedal actions one at a time and watches the pedal in between."""

    def __init__(self, make_pedal, emit, backups=None, extra=None):
        super().__init__(name="pedal", daemon=True)
        self.make_pedal = make_pedal      # () -> Pedal (not yet open)
        self.extra = extra or {}          # in every status: which pedal this daemon drives, and the choices
        self.emit = emit                  # (event dict) -> None, thread-safe
        self.backups = backups            # a backups.Backups: keep every slot each time the pedal connects
        self.jobs = queue.Queue()
        self.pedal = None
        self.connection = "connecting"    # connected / disconnected / released
        self.problem = ""
        self.doing = None
        self.info = {}
        self.names = {}
        self.current = None
        self.tuner_on = False
        self._stopping = threading.Event()
        self._next_watch = 0.0
        self._live_dirty = None
        self._loaded = None                 # the edit buffer last time it was looked at (see _poll_current)
        self.watchers = []                  # fn(pedal, events) on every idle pass (level match's stomp watcher)
        self._watchers_lock = threading.Lock()

    # --- called from the web server ---

    def submit(self, label, fn, touches=()):
        """Queue fn(pedal). `touches`: slots it may write (or a function of its result),
        so their names are re-read afterwards. Returns a concurrent Future."""
        future = concurrent.futures.Future()
        self.jobs.put((label, fn, touches, future))
        return future

    def watch(self, fn):
        """Call fn(pedal, events) on every idle pass between jobs (about every 50 ms), first thing after
        the pedal's events are read. fn runs on the worker thread, so it may talk to the pedal. A
        PedalError from it counts as the pedal's; any other error drops that watcher."""
        with self._watchers_lock:
            self.watchers.append(fn)

    def unwatch(self, fn):
        """Stop calling fn. A watcher that is not there is fine."""
        with self._watchers_lock:
            if fn in self.watchers:
                self.watchers.remove(fn)

    def snapshot(self):
        return dict(self.extra, type="status", connection=self.connection, problem=self.problem, doing=self.doing,
                    pedal=self.info, current_slot=self.current, current_name=self.names.get(self.current),
                    scratch_slot=self.pedal.scratch if self.pedal else None, tuner=self.tuner_on)

    def release(self):
        """Let go of the pedal (so ToneLib can use it) until connect() is called."""
        return self.submit("letting go of the pedal", lambda p: self._close("released"))

    def connect(self):
        if self.connection == "released":
            self.connection = "connecting"
            self._status()

    def stop(self):
        self._stopping.set()
        self.join(timeout=5)

    # --- the loop ---

    def run(self):
        while not self._stopping.is_set():
            if self.pedal is None:
                self._fail_waiting_jobs()
                if self.connection != "released":
                    self._open()
                if self.pedal is None:
                    self._stopping.wait(RETRY_SECONDS if self.connection != "released" else 0.1)
                continue
            try:
                job = self.jobs.get(timeout=0.05)
            except queue.Empty:
                self._watch()
                continue
            self._run(*job)
        if self.pedal:
            self._close("disconnected")

    def _run(self, label, fn, touches, future):
        if not future.set_running_or_notify_cancel():
            return
        self._busy(label)
        try:
            result = fn(self.pedal)
            if self.pedal:
                for slot in touches(result) if callable(touches) else touches:
                    self.names[slot] = self.pedal.read(slot).name
                    self.emit({"type": "patch", "slot": slot, "name": self.names[slot]})
            future.set_result(result)
        except Exception as err:
            future.set_exception(err)
            self._check_still_there()
        finally:
            self._busy(None)
            if self.pedal and not self.tuner_on:
                self._poll_current()

    def _open(self):
        try:
            pedal = self.make_pedal()
            pedal.open()
        except PedalError as err:
            if self.connection != "disconnected" or self.problem != str(err):
                self.connection, self.problem = "disconnected", str(err)
                self._status()
            return
        self.pedal, self.connection, self.problem = pedal, "connected", ""
        try:
            self.info = dict(pedal.identity(), virtual=pedal.device is not None)
            self._status()
            self._read_names()
            self._poll_current()
        except PedalError as err:
            self.problem = str(err)
            self._close("disconnected")

    def _read_names(self):
        count, raw = self.pedal.patch_count, {}
        for n in range(1, count + 1):
            if n % 15 == 1:
                self._busy("reading your patches %d/%d" % (n, count))
            raw[n] = self.pedal.read_raw(n)
            self.names[n] = Patch.decode(raw[n]).name
        self._busy(None)
        if self.backups:                  # they're all read anyway: keep them, if anything changed
            try:
                folder = self.backups.auto(raw)
            except OSError as err:
                self.emit({"type": "backup", "problem": "couldn't save the automatic backup: %s" % err})
            else:
                if folder:
                    self.emit({"type": "backup", "folder": folder})
        self.emit({"type": "patches", "patches": [{"slot": n, "name": self.names[n]} for n in range(1, count + 1)]})

    def _watch(self):
        """Between jobs: pass on what the pedal says, and check it's still there."""
        try:
            events = self.pedal.events()
            self._tell_watchers(events)
            for ev in events:
                if ev["type"] == "tuner":
                    self.emit(ev)
                elif ev["type"] == "patch":
                    self._set_current(ev["slot"])
                elif ev["type"] == "edit":
                    if (ev["target"], ev["param"]) == (P.TARGET_SETTINGS, P.SETTING_TEMPO):
                        self.emit({"type": "tempo", "bpm": ev["value"]})     # tapped on the pedal
                    self._live_dirty = self._live_dirty or time.time()
            if self._live_dirty and time.time() - self._live_dirty > 0.15:
                self._live_dirty = None
                self.emit({"type": "live", "tone": service.live_view(self.pedal)})
            if time.time() >= self._next_watch and not self.tuner_on:
                self._next_watch = time.time() + WATCH_SECONDS
                self._poll_current()
        except PedalError:
            self._check_still_there()

    def _tell_watchers(self, events):
        with self._watchers_lock:
            watchers = list(self.watchers)
        for fn in watchers:
            try:
                fn(self.pedal, events)
            except PedalError:
                raise
            except Exception:
                self.unwatch(fn)

    def _poll_current(self):
        self._set_current(self.pedal.current())
        # The pedal doesn't always say when its own footswitches turn an effect on or off (or a knob
        # is turned on it): compare what it has loaded with last time, and send the live tone if it moved.
        loaded = self.pedal.edit_buffer().encode()
        if self._loaded is not None and loaded != self._loaded:
            self._live_dirty = self._live_dirty or time.time()
        self._loaded = loaded

    def _set_current(self, slot):
        if slot != self.current:
            self.current = slot
            self.emit({"type": "current", "slot": slot, "name": self.names.get(slot)})

    def _check_still_there(self):
        if self.pedal and not self.pedal.present():
            self.problem = "the pedal was unplugged"
            self._close("disconnected")

    def _close(self, connection):
        with contextlib.suppress(Exception):
            if self.tuner_on:
                self.pedal.tuner(False)
            self.pedal.close()
        self.pedal, self.connection, self.tuner_on = None, connection, False
        self._status()

    def _fail_waiting_jobs(self):
        while True:
            try:
                *_, future = self.jobs.get_nowait()
            except queue.Empty:
                return
            if future.set_running_or_notify_cancel():
                future.set_exception(NotConnected("the pedal is not connected" + (": " + self.problem if self.problem else "")))

    def _busy(self, doing):
        self.doing = doing
        self._status()

    def _status(self):
        self.emit(self.snapshot())


# --- events to WebSocket clients ---

class EventHub:
    def __init__(self):
        self.clients = set()
        self.loop = None

    def emit(self, event):
        """Thread-safe: queue an event for every connected client."""
        if self.loop:
            self.loop.call_soon_threadsafe(self._publish, event)

    def _publish(self, event):
        for q in list(self.clients):
            if q.full():
                q.get_nowait()          # a slow client loses old events, not new ones
            q.put_nowait(event)


# --- the web app ---

class AuditionRequest(BaseModel):
    tone: dict | None = None
    slot: int | None = None
    reason: str = ""          # why (Claude says what it was going for); shown in the history


class TweakRequest(BaseModel):
    changes: list[dict] = []
    volume: int | None = None
    name: str | None = None
    reason: str = ""


class PlayRequest(BaseModel):
    tone: dict
    reason: str = ""


class MorphRequest(BaseModel):
    to: dict
    seconds: float = 3.0


class WriteRequest(BaseModel):
    tone: dict
    replace: bool = False


class SaveRequest(BaseModel):
    name: str | None = None
    replace: bool = False


class BackupRequest(BaseModel):
    folder: str = ""


class ModeRequest(BaseModel):
    pedal: str                        # "g3xn" / "guitar", or "b1xfour" / "bass"


class TunerRequest(BaseModel):
    on: bool = True


class StompRequest(BaseModel):
    effect: Union[int, str]   # its number in the chain (1 = first) or its name
    on: bool
    slot: Optional[int] = None  # only if the pedal is still on this slot (a song's cue, not the next song's)


class RestoreRequest(BaseModel):
    backup: str               # its name, as GET /api/backups lists it
    slot: int


class LockRequest(BaseModel):
    on: bool = True


class BatchRequest(BaseModel):
    edit: dict
    save: bool = False


class GuitarRequest(BaseModel):
    guitar: Optional[str] = None  # "Strat", "Les Paul"...; empty or null forgets it


class GitHubRequest(BaseModel):
    token: str | None = None          # sign in with a token pasted in
    repo: str | None = None           # use another repo ("" = the default, <login>/g3xn-gigs)


class RemoteRequest(BaseModel):
    on: bool = True


class PairRequest(BaseModel):
    code: str
    name: str = ""


class MidiInputsRequest(BaseModel):
    inputs: list[str]


class LearnRequest(BaseModel):
    action: dict              # {"do": "next_song"}, {"do": "effect", "effect": 2}, ...
    when: str | None = None   # press (default), release or any (default for talk)
    seconds: float = 20.0


class BindingRequest(BaseModel):
    input: str = "*"
    message: dict             # {"type": "control_change", "channel": 0, "control": 80}, note, program_change
    action: dict
    when: str = "press"


class TunerReadRequest(BaseModel):
    seconds: float = 8.0


class ChatRequest(BaseModel):
    text: str


class StageRequest(BaseModel):
    """Where the stage should be. Any of these; `song` first, then the rest in that song."""
    song: Union[str, int, None] = None   # a title (or part of one: "sultans") or the set's song number (1 = first)
    line: str | None = None             # a bit of the words: "way on down south"
    part: str | None = None             # "chorus", "second verse", "last chorus", "solo"
    at: float | None = None             # seconds into the song
    nudge: float | None = None          # bars: + moves the words on (the band is ahead), - back
    action: str | None = None           # "pause", "go" or "top"
    live: bool = True                   # it's where the band is now: allow for the time since it was said


class TalkRequest(BaseModel):
    pressed: bool | None = None   # the app's hold-to-talk button: down (true) and up (false)
    mic: str | None = None        # laptop or phone
    input: str | None = None      # which of this computer's microphones ("" = the system default)
    stage: bool | None = None     # the stage view is open (sent every few seconds) or closed
    say: str | None = None        # words typed instead of spoken
    wake: bool | None = None      # hands free: listen all the time for "Hey Claude"


# Level match. setup and cable are plain strings, so a bad one reaches the engine and answers 400.

class LmRigRequest(BaseModel):
    setup: str | None = None              # "swap" (One cable) or "split" (Two channels); Cameron's only
    output: str | None = None             # part of a WASAPI output's name: "BenQ"
    input: str | None = None              # part of a WASAPI input's name: "Rocksmith"
    playback_gain_db: float | None = None  # the swap rig's only
    cable: str | None = None              # "guitar" or "aux"; Cameron's only


class LmQueueRequest(BaseModel):
    backup: str                           # a backup's name, or an absolute path
    gig: str | None = None                # a saved gig's id
    reference_from: int | None = 94       # the backup slot UTB came from, left out of the queue
    first_own_slot: int = 76
    replace: bool = False


class LmPatchRequest(BaseModel):
    song: str | None = None
    clip: str | None = None               # null: no DI
    start_s: float | None = None
    seconds: float | None = None          # 0 = to the end of the clip
    stomp_effects: list[str] | None = None
    stomps: list[dict] | None = None      # [{"at_s", "effect", "on"}]
    target_slot: int | None = None        # null: none
    current: bool | None = None           # true: the patch the screen shows


class LmCalibrateRequest(BaseModel):
    clip: str | None = None
    start_s: float = 5.0
    seconds: float = 15.0
    solve: str | None = None              # "gain" or "offset"


class LmRecordRequest(BaseModel):
    clip: str
    song: str = ""
    patch: str | None = None
    replace: bool = False
    min_seconds: float = 20
    quiet_seconds: float = 10
    max_seconds: float = 240


class LmRecordAllRequest(BaseModel):
    seconds: float = 30                   # each take, from the first note
    lead_seconds: float = 4               # the count-in before each take
    only_missing: bool = True             # leave out the songs that have a DI
    patches: list[str] | None = None      # these patches in this order (default: the queue)


class LmMeasureRequest(BaseModel):
    version: int | None = None
    from_version: int | None = None
    changes: list[dict] | None = None     # as /api/tweak's
    volume: int | None = None
    tone: dict | None = None
    why: str = ""
    start_s: float | None = None
    seconds: float | None = None
    label: str | None = None              # Cameron's label for the version measured: "Softer", "Bolder"


class LmVersionRequest(BaseModel):
    label: str | None = None              # 1 to 24 characters; null clears it; left out: no change
    picked: bool | None = None            # true: the version Cameron picked; false clears the pick


class LmListenRequest(BaseModel):
    version: int | None = None
    seconds: float = 60
    quiet_seconds: float = 5


class LmNoteRequest(BaseModel):
    text: str
    kind: str = "note"                    # proposal, finding, question or note
    version: int | None = None


class LmDecisionRequest(BaseModel):
    decision: str                         # approve, deny, remove or note
    version: int | None = None
    text: str = ""


class LmSaveRequest(BaseModel):
    slot: int | None = None
    replace: bool = False


class LmStopRequest(BaseModel):
    keep: bool = True                     # a recording ends and is kept


def create_app(make_pedal, port=DEFAULT_PORT, announce=True, history_file=None, gigs_folder=None,
               remote=None, remote_on=False, footswitches=None, chat=None, talk=None, backups_folder=None,
               tracks_folder=None, guitars_file=None, model=None, switch=None, keep_chat=False, gig_sync=None,
               levelmatch_folder=None, sound=None, notice=None):
    """announce: write ~/.g3xn/daemon.json so g3xn-mcp finds this daemon.
    model: the pedal this app drives (default: the mode's). One app drives one pedal;
    switch(key): restart on the other pedal (see ModeServer), None = this daemon can't.
    keep_chat: the chat outlives this app (it carries on across a pedal switch): don't close it.
    gig_sync: gigs on GitHub (a gigsync.GigSync over every pedal's gigs; None = off, as on a virtual pedal).
    history_file: where the time machine keeps its versions (None = memory only).
    gigs_folder: where saved gigs live (None = a temporary folder).
    remote: the phone remote (a remote.Remote; default: one that forgets phones on exit);
    remote_on: start it listening on the network straight away.
    footswitches: MIDI controllers driving the pedal (a footswitch.Footswitches; default: one that
    forgets its bindings on exit).
    chat: Claude in the app (a chat.Chat; default: the user's Claude Code, on this daemon's tools).
    talk: push to talk (a voice.Talk; default: the laptop microphone, words to the chat).
    backups_folder: where whole-pedal backups are listed from, and where one is kept each time the
    pedal connects (None = no automatic backups, none listed).
    tracks_folder: where the ghost band's recordings live (None = ~/.g3xn/tracks, made when the
    first one is uploaded).
    guitars_file: which guitar each slot's tone is for (None = only until the daemon stops).
    levelmatch_folder: the level match session (None = a temporary folder).
    sound: level match's sound, (output, input) -> a loop (audio.SoundCard, audio.SimLoop); None = no sound.
    notice: (text) when a level match job ends, to the phone (a notify.Notifier); None = no notice."""
    remote = remote or Remote()
    footswitches = footswitches or Footswitches()
    if remote.port == port:
        raise ValueError("the phone remote needs a port of its own (both are %d)" % port)
    model = models.get(model) if model else models.active()
    modes = [{"key": m.key, "name": m.name, "kind": m.kind} for m in models.MODELS.values()]
    hub = EventHub()
    backups = Backups(backups_folder) if backups_folder else None
    worker = PedalWorker(make_pedal, hub.emit, backups, {"model": model.app_view(), "modes": modes})
    history = History(history_file)
    gigs = GigLibrary(gigs_folder or tempfile.mkdtemp(prefix="g3xn-gigs-"))
    tracks = Tracks(tracks_folder or TRACKS_FOLDER)
    guitars = Guitars(guitars_file)
    chat = chat or Chat("http://127.0.0.1:%d" % port, hub.emit)
    talk = talk or Talk(hub.emit, chat.send)

    def heard(view, reason):
        """A level match job changed what the scratch slot plays (on its own thread). The event loop tells
        the clients and keeps it in the time machine, so live and history events leave in order."""
        if hub.loop:
            hub.loop.call_soon_threadsafe(tried, view, "levelmatch", reason)
    levelmatch = LevelMatch(levelmatch_folder or tempfile.mkdtemp(prefix="g3xn-levelmatch-"), model, worker.submit,
                            hub.emit, worker.watch, worker.unwatch, sound, heard, lambda: dict(worker.names),
                            notice=notice)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        hub.loop = asyncio.get_running_loop()
        worker.start()
        footswitches.start(on_footswitch, hub.emit)
        if announce:
            _write_discovery(port)
        if remote_on:
            await asyncio.to_thread(remote.start, app)
            info = remote.info()
            print("Phone remote: open %s on your phone and enter %s" % (info["url"], info["code"]))
        try:
            yield
        finally:
            if announce:
                _remove_discovery()
            await asyncio.to_thread(remote.stop)
            if not keep_chat:
                await asyncio.to_thread(chat.close)
            await asyncio.to_thread(footswitches.stop)
            await asyncio.to_thread(levelmatch.close)     # a job stops, and nothing half done is kept
            await asyncio.to_thread(worker.stop)

    app = FastAPI(title="g3xn", version="0.1.0", lifespan=lifespan,
                  description="Control a Zoom G3n / G3Xn: patches, live tone editing, gigs and the tuner.")
    app.state.worker = worker
    app.state.emit = hub.emit
    loaded = [g for g in gigs.list() if g.get("loaded")]
    state = {"active_gig": max(loaded, key=lambda g: g["loaded"]["time"])["id"] if loaded else None,
             "locked_gig": None}

    async def run(label, fn, touches=()):
        return await asyncio.wrap_future(worker.submit(label, fn, touches))

    def playing(request, view, reason="", merge=False):
        """A new version of the tone being tried: tell every client and add it to the history."""
        return tried(view, source_of(request), reason, merge)

    def tried(view, source, reason="", merge=False):
        hub.emit({"type": "live", "tone": view})
        if worker.pedal and view.get("slot") == worker.pedal.scratch:
            history.record(view, source, reason, merge)
            hub.emit(dict(history.summary(), type="history"))
        return view

    def source_of(request):
        """Who sent a request: "claude" (the MCP tools say so), else "app"."""
        return request.headers.get("x-g3xn-source", "app")

    def refusal(scope, path, headers, cookies):
        """None if a request may go ahead, else (status, why). On this computer's own port, only
        pages from this computer (so web pages on other sites can't drive the pedal through the
        browser); on the phone remote's port, only paired phones."""
        if _arrived_on(scope, remote.port):
            return remote.refusal(path, headers, cookies)
        return None if _local_request(headers) else (403, "g3xn only answers requests from this computer")

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        refused = refusal(request.scope, request.url.path, request.headers, request.cookies)
        if refused:
            return JSONResponse({"error": refused[1]}, status_code=refused[0])
        return await call_next(request)

    @app.exception_handler(PedalError)
    async def pedal_error(request, err):
        return JSONResponse({"error": str(err)}, status_code=503 if isinstance(err, NotConnected) else 409)

    @app.exception_handler(SyncError)
    async def sync_error(request, err):
        return JSONResponse({"error": str(err)}, status_code=400)

    @app.exception_handler(PermissionError)
    async def refused(request, err):
        return JSONResponse({"error": str(err)}, status_code=403)

    @app.exception_handler(ValueError)
    @app.exception_handler(KeyError)
    @app.exception_handler(IndexError)
    async def bad_request(request, err):
        return JSONResponse({"error": err.args[0] if err.args else str(err)}, status_code=400)

    # --- the pedal ---

    @app.get("/api/status", tags=["pedal"])
    async def status():
        """Connection, what the pedal is doing right now, and the patch it is on."""
        return worker.snapshot()

    @app.get("/api/mode", tags=["pedal"])
    async def mode():
        """The pedal this app drives (one at a time), and the pedals to pick from."""
        return dict(model.limits(), mode=model.key, name=model.name, modes=modes)

    @app.post("/api/mode", tags=["pedal"])
    async def set_mode(req: ModeRequest):
        """Switch the app to the other pedal: "g3xn" (guitar) or "b1xfour" (bass). The app lets go of
        the pedal and starts again on the same address with the other pedal's effects, history,
        gigs and backups. `restarting` says whether anything changed."""
        want = models.get(req.pedal)
        if want is not model:
            kind = levelmatch.busy()
            if kind:
                raise ValueError("level match is busy (%s): stop it before switching pedals" % kind)
            if switch is None:
                raise ValueError("this g3xn app can't switch pedals; start it with --pedal %s" % want.key)
            if state["locked_gig"]:
                raise ValueError("a gig is locked for the show; unlock it before switching pedals")
            hub.emit({"type": "mode", "mode": want.key, "name": want.name})
            asyncio.get_running_loop().call_later(0.2, switch, want.key)     # after this answer is sent
        return {"mode": want.key, "name": want.name, "restarting": want is not model}

    @app.post("/api/release", tags=["pedal"])
    async def release():
        """Let go of the pedal so another program (ToneLib, a standalone g3xn) can use it."""
        _refuse_if_lm_busy()
        await asyncio.wrap_future(worker.release())
        return worker.snapshot()

    @app.post("/api/connect", tags=["pedal"])
    async def connect():
        """Take the pedal back after /api/release."""
        worker.connect()
        return worker.snapshot()

    @app.post("/api/backup", tags=["pedal"])
    async def backup(req: BackupRequest = BackupRequest()):
        """Copy every slot to .zptc files (default ~/g3xn-backups/<timestamp>). Refused while a level match job
        plays: 150 slot reads hold the pedal worker, and the job's stomps and record watcher wait on it."""
        _refuse_if_lm_busy()
        return await run("backing up every patch", lambda p: service.backup(p, req.folder))

    # --- patches ---

    @app.get("/api/patches", tags=["patches"])
    async def list_patches():
        """Every slot's name ("Empty" = free). Slots 1-75 are Zoom's demos."""
        if not worker.names:
            return await run("reading your patches", service.list_patches)
        return {"patches": [{"slot": n, "name": name} for n, name in sorted(worker.names.items())]}

    @app.get("/api/patches/{slot}", tags=["patches"])
    async def get_patch(slot: int):
        """A slot's chain and knobs. The slot the pedal is on is read live, with screen text."""
        return await run("reading patch %d" % slot, lambda p: service.get_patch(p, slot))

    @app.put("/api/patches/{slot}", tags=["patches"])
    async def write_patch(slot: int, req: WriteRequest):
        """Write a tone into a slot. A slot holding a patch needs replace=true."""
        _refuse_if_lm_busy()
        refuse_if_locked([slot])
        return await run("writing patch %d" % slot, lambda p: service.write_tone(p, req.tone, slot, req.replace),
                         touches=[slot])

    @app.post("/api/patches/{slot}/select", tags=["patches"])
    async def select_patch(slot: int):
        """Switch the pedal to a slot (changes nothing)."""
        _refuse_if_lm_busy()
        return await run("switching to patch %d" % slot, lambda p: service.select_patch(p, slot))

    @app.post("/api/patches/{slot}/save", tags=["patches"])
    async def save_to_slot(slot: int, req: SaveRequest = SaveRequest()):
        """Keep the auditioned tone: store it in `slot` and switch to it. A slot holding a patch needs replace=true."""
        _refuse_if_lm_busy()
        refuse_if_locked([slot])
        return await run("saving to patch %d" % slot, lambda p: service.save_to_slot(p, slot, req.name, req.replace),
                         touches=lambda r: [worker.pedal.scratch, slot])

    # --- the tone playing now ---

    @app.get("/api/live", tags=["live"])
    async def live():
        """The tone playing now (unsaved tweaks included), with the screen's text for each knob."""
        return await run("reading the live tone", service.live_view)

    @app.post("/api/audition", tags=["live"])
    async def audition(req: AuditionRequest, request: Request):
        """Play a tone (or a copy of a slot) on the scratch slot. Nothing of yours is changed.
        This is also how the chain is edited: send the whole tone with effects added, removed or moved."""
        _refuse_if_lm_busy()
        view = await run("loading a tone to audition", lambda p: service.audition(p, req.tone, req.slot),
                         touches=lambda r: [worker.pedal.scratch])
        return playing(request, view, req.reason)

    @app.post("/api/tweak", tags=["live"])
    async def tweak(req: TweakRequest, request: Request):
        """Change knobs, on/off, volume or name of the auditioned tone, live."""
        _refuse_if_lm_busy()
        view = await run("tweaking", lambda p: service.tweak(p, req.changes, req.volume, req.name),
                         touches=[] if req.name is None else lambda r: [worker.pedal.scratch])
        return playing(request, view, req.reason, merge=True)

    @app.post("/api/play", tags=["live"])
    async def play(req: PlayRequest, request: Request):
        """Make the scratch slot sound like a tone the fastest way (live edits when the chain is
        the same). For A/B snapshots and anything else that already has the tone JSON."""
        _refuse_if_lm_busy()
        view = await run("playing a tone", lambda p: service.play(p, req.tone),
                         touches=lambda r: [worker.pedal.scratch])
        return playing(request, view, req.reason)

    @app.post("/api/morph", tags=["live"])
    async def morph(req: MorphRequest, request: Request):
        """Glide from the tone playing now to another with the same effects, over `seconds`."""
        _refuse_if_lm_busy()
        if not 0.2 <= req.seconds <= 30:
            raise ValueError("morph time must be 0.2 to 30 seconds")
        view = await run("morphing over %g s" % req.seconds, lambda p: service.morph(p, req.to, req.seconds),
                         touches=lambda r: [worker.pedal.scratch])
        return playing(request, view, "")

    # --- the time machine ---

    @app.get("/api/history", tags=["history"])
    async def get_history():
        """Every version of the tone being tried, oldest first; `position` is the one playing."""
        return history.summary()

    @app.get("/api/history/{entry_id}", tags=["history"])
    async def history_entry(entry_id: int):
        """One version, with its tone JSON."""
        return history.entries[history.find(entry_id)]

    @app.post("/api/history/{entry_id}/play", tags=["history"])
    async def history_play(entry_id: int):
        """Go back (or forward) to a version and hear it."""
        _refuse_if_lm_busy()
        return await go(history.find(entry_id))

    @app.post("/api/undo", tags=["history"])
    async def undo():
        """Back to the previous version."""
        _refuse_if_lm_busy()
        return await go(history.position - 1)

    @app.post("/api/redo", tags=["history"])
    async def redo():
        """Forward again after an undo."""
        _refuse_if_lm_busy()
        return await go(history.position + 1)

    async def go(index):
        if not 0 <= index < len(history.entries):
            raise IndexError("nothing to go back or forward to")
        view = await run("going back to an earlier version", lambda p: service.play(p, history.entries[index]["tone"]),
                         touches=lambda r: [worker.pedal.scratch])
        history.go(index)
        hub.emit({"type": "live", "tone": view})
        hub.emit(dict(history.summary(), type="history"))
        return view

    # --- effects ---

    @app.get("/api/effects", tags=["effects"])
    async def find_effects(query: str = "", group: str = ""):
        """Search the pedal's effects by name or description."""
        return service.find_effects(query, group)

    @app.get("/api/effects/{name}", tags=["effects"])
    async def effect_details(name: str):
        """One effect's knobs: range, default, what each does, how the screen shows it."""
        return service.effect_details(name)

    # --- gigs ---

    @app.post("/api/gigs/plan", tags=["gigs"])
    async def plan_gig(gig: dict = Body(...)):
        """Where each song of a gig would go and what it would replace. Writes nothing."""
        return await run("planning a gig", lambda p: service.plan_gig(p, gig))

    @app.post("/api/gigs/load", tags=["gigs"])
    async def load_gig(gig: dict = Body(...)):
        """Back up every slot, then write the gig to the pedal."""
        _refuse_if_lm_busy()
        refuse_if_locked()
        return await run("loading a gig", lambda p: service.load_gig(p, gig),
                         touches=lambda r: [s["slot"] for s in r["written"] if not s.get("in_place")])

    @app.get("/api/gigs/export", tags=["gigs"])
    async def export_gig(first_slot: int, last_slot: int, name: str = "Exported gig"):
        """A run of slots as a gig file."""
        return await run("reading slots %d-%d" % (first_slot, last_slot),
                         lambda p: service.export_gig(p, first_slot, last_slot, name))

    @app.get("/api/lyrics", tags=["gigs"])
    async def find_lyrics(song: str, artist: str = ""):
        """A song's words from LRCLIB, for a gig song's lyrics. {"found": false} when it has none."""
        try:
            hit = await asyncio.to_thread(lyric_search.find, song, artist or None)
        except LyricsError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        return dict(hit, found=True) if hit else {"found": False, "song": song}

    @app.post("/api/stomp", tags=["pedal"])
    async def stomp(req: StompRequest):
        """Turn one effect of the patch that's playing on or off, the way its footswitch does (with
        autosave on, the slot keeps it). It sets the state asked for; it never toggles, so asking
        twice is harmless. Like the footswitches, it still works while the app's edits are locked."""
        _refuse_if_lm_busy()

        def go(p):
            if req.slot is not None and p.current() != req.slot:
                return {"skipped": "the pedal has moved on from slot %d" % req.slot}
            fx = service.effect_in(p.edit_buffer().chain, req.effect)
            if fx.enabled != req.on:
                p.stomp(fx.position, req.on)
            view = service.live_view(p)
            hub.emit({"type": "live", "tone": view})
            return view
        return await run("turning %s %s" % (req.effect, "on" if req.on else "off"), go)

    # --- backups ---

    @app.get("/api/backups", tags=["backups"])
    async def list_backups():
        """Every whole-pedal backup, newest first, each with what changed since the one before."""
        return {"backups": await asyncio.to_thread(backups.history) if backups else [], "folder": backups and backups.root}

    @app.post("/api/backups/restore", tags=["backups"])
    async def restore_from_backup(req: RestoreRequest):
        """Put one slot back the way a backup has it. What the slot holds now is saved first
        (in <backups>/replaced/<time>/)."""
        _refuse_if_lm_busy()
        if not backups:
            raise PedalError("this daemon keeps no backups")
        refuse_if_locked([req.slot])
        data = backups.slot(req.backup, req.slot)

        def put_back(p):
            now = p.read_raw(req.slot)
            folder = os.path.join(backups.root, "replaced", time.strftime("%Y-%m-%d_%H%M%S"))
            write_backup(folder, {req.slot: now})
            here = p.current()
            if here == req.slot:
                p.select(p.scratch)       # a write to the slot the pedal is on is lost
            p.write(req.slot, data)
            if here == req.slot:
                p.select(here)
            return {"slot": req.slot, "patch": Patch.decode(data).name, "saved_current": folder}

        return await run("putting slot %d back" % req.slot, put_back, touches=[req.slot])

    # --- the ghost band's recordings ---

    @app.get("/api/tracks", tags=["tracks"])
    async def list_tracks():
        """Every song recording kept for the ghost band, by key."""
        return {"tracks": await asyncio.to_thread(tracks.list)}

    @app.get("/api/tracks/{key}", tags=["tracks"])
    async def get_track(key: str):
        """A recording's name, type, size in bytes and when it was added."""
        return tracks.info(key) or no_track(key)

    @app.put("/api/tracks/{key}", tags=["tracks"])
    async def put_track(key: str, request: Request, name: str = ""):
        """Upload a song's recording (mp3, m4a, ogg, wav, webm or flac, up to 80 MB) as the raw
        request body, with its file's name as ?name=. Replaces any earlier one under the same key."""
        size = request.headers.get("content-length", "")
        if size.isdigit() and int(size) > track_files.LIMIT:
            raise ValueError("that recording is over %d MB" % (track_files.LIMIT // (1024 * 1024)))
        tracks.info(key)                  # a bad key is refused before the upload is read
        data = await request.body()
        return await asyncio.to_thread(tracks.put, key, data, name, request.headers.get("content-type", ""))

    @app.get("/api/tracks/{key}/audio", tags=["tracks"])
    async def track_audio(key: str):
        """The recording itself, for an <audio> element. Range requests work, so it can seek."""
        info, path = tracks.info(key), tracks.path(key)
        if not info or not path:
            return no_track(key)
        return FileResponse(path, media_type=info["type"], headers={"Cache-Control": "no-cache"})

    @app.delete("/api/tracks/{key}", tags=["tracks"])
    async def delete_track(key: str):
        if not await asyncio.to_thread(tracks.delete, key):
            return no_track(key)
        return {"deleted": key}

    def no_track(key):
        return JSONResponse({"error": "there's no recording for %s" % key}, status_code=404)

    # --- saved gigs (the app's setlists) ---

    @app.get("/api/setlists", tags=["gigs"])
    async def list_setlists():
        """Saved gigs, by name. `active` is the one last loaded to the pedal (the stage view follows it);
        `locked` is the one locked for the show, if any."""
        return {k: v for k, v in gigs_event().items() if k != "type"}

    @app.get("/api/setlists/{gig_id}", tags=["gigs"])
    async def get_setlist(gig_id: str):
        return shown_gig(_gig_or_404(gig_id))

    @app.put("/api/setlists/{gig_id}", tags=["gigs"])
    async def save_setlist(gig_id: str, gig: dict = Body(...)):
        """Save a gig. Use the id "new" to create one. What was loaded to the pedal is kept as it was."""
        gig = dict({k: v for k, v in gig.items() if k != "loaded"}, id=None if gig_id == "new" else gig_id)
        if gig["id"]:
            try:
                gig["loaded"] = gigs.get(gig_id).get("loaded")
            except OSError:
                pass
        saved = gigs.save(gig)
        hub.emit(gigs_event())
        return shown_gig(saved)

    @app.delete("/api/setlists/{gig_id}", tags=["gigs"])
    async def delete_setlist(gig_id: str):
        _gig_or_404(gig_id)
        gigs.delete(gig_id)
        for key in ("active_gig", "locked_gig"):
            if state.get(key) == gig_id:
                state[key] = None
        hub.emit(gigs_event())
        return {"deleted": gig_id}

    @app.post("/api/setlists/{gig_id}/plan", tags=["gigs"])
    async def plan_setlist(gig_id: str):
        """Where each song would go and what it would replace. Writes nothing."""
        gig = _gig_or_404(gig_id)
        return await run("planning %s" % gig.get("name", "the gig"), lambda p: service.plan_gig(p, gig))

    @app.post("/api/setlists/{gig_id}/load", tags=["gigs"])
    async def load_setlist(gig_id: str):
        """Back up every slot, write the gig, and make it the one the stage view follows."""
        _refuse_if_lm_busy()
        refuse_if_locked()
        gig = _gig_or_404(gig_id)
        result = await run("loading %s" % gig.get("name", "the gig"), lambda p: service.load_saved_gig(p, gigs, gig_id),
                           touches=lambda r: [s["slot"] for s in r["written"] if not s.get("in_place")])
        state["active_gig"] = gig_id
        # Each song's guitar goes with it to its new slot: the gig's, or its patch's old slot's.
        try:
            dest = {s["song"]: s["slot"] for s in gigs.get(gig_id)["loaded"]["slots"]}
        except (OSError, KeyError, TypeError):
            dest = {}
        for entry in gig.get("patches", []):
            guitar = entry.get("guitar") or guitars.get(entry.get("from_slot"))
            if guitar and entry.get("song") in dest:
                guitars.set(dest[entry["song"]], guitar)
        hub.emit(dict(guitars.info(), type="guitars"))
        hub.emit(gigs_event())
        return result

    # --- which guitar each tone is for ---

    @app.get("/api/guitars", tags=["guitars"])
    async def guitar_list():
        """The guitar named for each slot ({"slots": {"12": "Strat"}}), and every name used so far."""
        return guitars.info()

    @app.put("/api/guitars/{slot}", tags=["guitars"])
    async def guitar_for(slot: int, req: GuitarRequest):
        """Name the guitar a slot's tone is for (empty forgets it)."""
        guitars.set(slot, req.guitar)
        hub.emit(dict(guitars.info(), type="guitars"))
        return guitars.info()

    @app.post("/api/setlists/{gig_id}/batch", tags=["gigs"])
    async def batch_setlist(gig_id: str, req: BatchRequest):
        """One change to every song: "every reverb down 10%", "a venue EQ on every song". The forms:
        {"change": "knob", "effects": "reverb", "knob": "Mix", "percent": -10} (or "by"/"to"),
        {"change": "volume", "by": 5}, {"change": "on"|"off", "effects": "delay"},
        {"change": "add", "effect": "Gt GEQ", "at": 1}, {"change": "remove", "effects": "Comp"}.
        save=false previews it (what each song would get, and why any are left alone); save=true
        keeps it in the gig. The pedal isn't written: load the gig again for that."""
        gig = _gig_or_404(gig_id)
        result = await run("editing %s" % gig.get("name", "the gig"),
                           lambda p: service.edit_gig(p, gigs, gig_id, req.edit, req.save))
        if result["saved"]:
            hub.emit(gigs_event())
        return result

    @app.post("/api/setlists/{gig_id}/check", tags=["gigs"])
    async def check_setlist(gig_id: str):
        """Which songs changed on the pedal since the gig was loaded (a knob turned on the pedal
        autosaves into the slot). Each has "change", e.g. "Hall Mix 40 → 55". Writes nothing."""
        gig = _gig_or_404(gig_id)
        loaded = loaded_slots(gig)
        return await run("checking %s" % gig.get("name", "the gig"), lambda p: service.check_gig(p, loaded))

    @app.post("/api/setlists/{gig_id}/restore", tags=["gigs"])
    async def restore_setlist(gig_id: str):
        """The panic button: put back every song that changed since the gig was loaded (the changed
        versions are backed up first). Works while the gig is locked; the pedal stays on its patch."""
        _refuse_if_lm_busy()
        gig = _gig_or_404(gig_id)
        loaded = loaded_slots(gig)
        return await run("putting %s back" % gig.get("name", "the gig"), lambda p: service.restore_gig(p, loaded),
                         touches=lambda r: [s["slot"] for s in r["restored"]])

    @app.post("/api/setlists/{gig_id}/lock", tags=["gigs"])
    async def lock_setlist(gig_id: str, req: LockRequest = LockRequest()):
        """Lock a loaded gig for the show (on=false unlocks). While it's locked nothing going through
        the daemon (the app, Claude, the CLI) can write to its slots or load a gig; switching
        patches, auditions on the scratch slot and the tuner still work. It can't stop the pedal's
        own autosave when a knob is turned on the pedal: /restore puts that back. Unlocks when the
        daemon restarts."""
        gig = _gig_or_404(gig_id)
        if req.on:
            loaded_slots(gig)
            state["locked_gig"] = gig_id
        elif state["locked_gig"] == gig_id:
            state["locked_gig"] = None
        hub.emit(gigs_event())
        return {"locked": state["locked_gig"]}

    def gigs_event():
        return {"type": "gigs", "gigs": gigs.list(), "active": state["active_gig"], "locked": state["locked_gig"]}

    def refuse_if_locked(slots=None):
        """While a gig is locked, refuse writes to its slots (slots=None: refuse any gig load)."""
        if not state["locked_gig"]:
            return
        gig = gigs.get(state["locked_gig"])
        name = gig.get("name", "the gig")
        if slots is None:
            raise PedalError("%s is locked for the show. Unlock it before loading a gig." % name)
        for s in gig["loaded"]["slots"]:
            if s["slot"] in slots:
                raise PedalError("slot %d holds %s (%s) in %s, which is locked for the show. Unlock the gig "
                                 "first, or pick another slot." % (s["slot"], s["patch"], s["song"], name))

    def loaded_slots(gig):
        if not gig.get("loaded"):
            raise ValueError("%s hasn't been loaded to the pedal yet" % gig.get("name", "that gig"))
        return gig["loaded"]["slots"]

    def _gig_or_404(gig_id):
        try:
            return gigs.get(gig_id)
        except OSError:
            raise KeyError("no saved gig %r" % gig_id)

    # --- gigs on GitHub ---

    def need_sync():
        if gig_sync is None:
            raise ValueError("gigs on GitHub are off for a virtual pedal")
        return gig_sync

    @app.get("/api/github", tags=["gigs"])
    async def github_status():
        """Gigs on GitHub: signed in or not, as whom, the repo, and the last send or get."""
        if gig_sync is None:
            return {"available": False}
        return dict(await asyncio.to_thread(gig_sync.status), available=True)

    @app.post("/api/github/sign-in", tags=["gigs"])
    async def github_sign_in():
        """Sign in through the GitHub CLI (`gh auth login --web`): it opens the page, and the user
        types the code this returns there. Needs the GitHub CLI installed."""
        return await asyncio.to_thread(need_sync().sign_in)

    @app.put("/api/github", tags=["gigs"])
    async def github_settings(req: GitHubRequest):
        """Sign in with a token (it needs the "repo" scope), or use another repo."""
        sync = need_sync()
        if req.token is not None:
            await asyncio.to_thread(sync.use_token, req.token)
        if req.repo is not None:
            await asyncio.to_thread(sync.set_repo, req.repo)
        return await asyncio.to_thread(sync.status)

    @app.post("/api/github/sign-out", tags=["gigs"])
    async def github_sign_out():
        """Forget the GitHub sign-in g3xn kept."""
        return await asyncio.to_thread(need_sync().sign_out)

    @app.post("/api/github/send", tags=["gigs"])
    async def github_send():
        """Send every gig on this computer (both pedals') to the GitHub repo. This computer's version wins."""
        return await asyncio.to_thread(need_sync().send)

    @app.post("/api/github/get", tags=["gigs"])
    async def github_get():
        """Get every gig from the GitHub repo onto this computer. GitHub's version wins; the one it
        replaces goes to the gigs' "deleted" folder."""
        result = await asyncio.to_thread(need_sync().get)
        hub.emit(gigs_event())
        return result

    # --- the phone remote ---

    @app.get("/api/remote", tags=["remote"])
    async def remote_info():
        """The phone remote: whether it's on, the address to open on the phone, the pairing code
        that's open (if any) and the paired phones. Only answered on this computer."""
        return remote.info()

    @app.post("/api/remote", tags=["remote"])
    async def remote_switch(req: RemoteRequest = RemoteRequest()):
        """Turn the phone remote on (listen on the network, with a fresh pairing code) or off."""
        if req.on:
            await asyncio.to_thread(remote.start, app)
        else:
            await asyncio.to_thread(remote.stop)
        hub.emit(remote_event())
        return remote.info()

    @app.post("/api/remote/code", tags=["remote"])
    async def remote_code():
        """A new six-digit pairing code (good for five minutes or five wrong tries)."""
        remote.new_code()
        return remote.info()

    @app.delete("/api/remote/devices/{device_id}", tags=["remote"])
    async def remote_forget(device_id: str):
        """Forget a paired phone: its cookie stops working."""
        remote.forget(device_id)
        hub.emit(remote_event())
        return remote.info()

    @app.post("/api/pair", tags=["remote"])
    async def pair(req: PairRequest, response: Response):
        """A phone on the network pairs with the code shown on the computer, and gets a cookie
        that works until it's forgotten."""
        token, device = remote.pair(req.code, req.name)
        response.set_cookie(COOKIE, token, max_age=400 * 86400, httponly=True, samesite="lax", path="/")
        hub.emit(remote_event())
        return {"paired": device}

    def remote_event():
        return dict(remote.info(with_code=False), type="remote")      # phones get events too: no code

    # --- MIDI footswitches ---

    @app.get("/api/midi", tags=["footswitches"])
    async def midi_info():
        """MIDI controllers on this computer (not the G3Xn), the ones listened to, the bindings,
        and the last few messages that came in (to see what a switch sends)."""
        return footswitches.info()

    @app.put("/api/midi/inputs", tags=["footswitches"])
    async def midi_inputs(req: MidiInputsRequest):
        """Listen to these MIDI inputs (names from /api/midi "available"). Kept for next time;
        a controller that's unplugged is picked up again when it's plugged back in."""
        await asyncio.to_thread(footswitches.choose_inputs, req.inputs)
        return footswitches.info()

    @app.post("/api/midi/learn", tags=["footswitches"])
    async def midi_learn(req: LearnRequest):
        """Bind the next switch pressed to an action. Waits up to `seconds` for the press.
        Actions: next_song, previous_song, patch_up, patch_down, select (slot), tuner,
        effect (effect: chain number, on/off), talk (press and release go to the app)."""
        if not 1 <= req.seconds <= 60:
            raise ValueError("wait 1 to 60 seconds")
        return await asyncio.to_thread(footswitches.learn, req.action, req.when, req.seconds)

    @app.post("/api/midi/bindings", tags=["footswitches"])
    async def midi_bind(req: BindingRequest):
        """Bind a MIDI message to an action without pressing anything."""
        return footswitches.add(req.input, req.message, req.action, req.when)

    @app.delete("/api/midi/bindings/{binding_id}", tags=["footswitches"])
    async def midi_unbind(binding_id: str):
        footswitches.remove(binding_id)
        return footswitches.info()

    def on_footswitch(binding, pressed):
        """A bound switch was pressed (on the MIDI driver's thread): tell the app, and do it."""
        action = binding["action"]
        hub.emit({"type": "footswitch", "action": action, "pressed": pressed})
        if action["do"] == "talk":
            talk.press() if pressed else talk.release()
            return
        kind = levelmatch.busy()
        if kind:                # nothing else may change what the pedal plays during a level match job
            hub.emit({"type": "footswitch", "error": LM_BUSY % kind})
            return
        job = worker.submit(action["do"].replace("_", " "), lambda p: footswitch_job(p, action))
        job.add_done_callback(footswitch_done)

    def footswitch_job(p, action):
        do = action["do"]
        if do == "tuner":
            worker.tuner_on = not worker.tuner_on
            p.tuner(worker.tuner_on)
            return {}
        if do == "effect":
            chain = p.edit_buffer().chain
            if not 1 <= action["effect"] <= len(chain):
                raise ValueError("this patch has %d effects; there's no effect %d" % (len(chain), action["effect"]))
            fx = chain[action["effect"] - 1]
            p.stomp(fx.position, not fx.enabled)
            return {"live": service.live_view(p)}
        here = p.current()
        if do == "select":
            target = action["slot"]
        elif do in ("next_song", "previous_song") and gig_slots():
            songs = gig_slots()
            step = 1 if do == "next_song" else -1
            target = songs[min(len(songs) - 1, max(0, songs.index(here) + step))] if here in songs else songs[0]
        else:
            target = next_slot(p, here, 1 if do in ("next_song", "patch_up") else -1)
        if target != here:
            service.select_patch(p, target)
        return {}

    # --- Claude, and push to talk ---

    @app.get("/api/chat", tags=["claude"])
    async def chat_info():
        """The conversation with Claude so far, and whether it's answering now."""
        return chat.info()

    @app.post("/api/chat", tags=["claude"])
    async def chat_send(req: ChatRequest):
        """Say something to Claude. The answer arrives as `chat` events on /api/events."""
        try:
            await asyncio.to_thread(chat.send, req.text)
        except ChatError as err:
            raise ValueError(str(err)) from err
        return {"sent": req.text}

    @app.post("/api/chat/stop", tags=["claude"])
    async def chat_stop():
        await asyncio.to_thread(chat.stop)
        return chat.info()

    @app.post("/api/chat/new", tags=["claude"])
    async def chat_new():
        await asyncio.to_thread(chat.new)
        return chat.info()

    @app.post("/api/chat/terminal", tags=["claude"])
    async def chat_terminal(request: Request):
        """Carry on this conversation in a Claude Code terminal on this computer."""
        if _arrived_on(request.scope, remote.port):
            raise PermissionError("open Claude Code from the computer")
        try:
            return await asyncio.to_thread(chat.open_terminal)
        except ChatError as err:
            raise ValueError(str(err)) from err

    @app.get("/api/talk", tags=["claude"])
    async def talk_info():
        """Push to talk: which microphone, and what it's doing."""
        return talk.info()

    @app.post("/api/talk", tags=["claude"])
    async def talk_switch(req: TalkRequest):
        """Pick the microphone (`mic`: laptop or phone; `input`: which of this computer's), press
        and release the app's talk button (`pressed`), say the stage view is open (`stage`: the
        words go to it while it is) or type the words (`say`)."""
        if req.stage is not None:
            talk.stage(req.stage)
        if req.say is not None:
            await asyncio.to_thread(talk.said, req.say)
        if req.wake is not None:
            await asyncio.to_thread(talk.wake, req.wake)
        if req.mic is not None:
            talk.set_mic(req.mic)
        if req.input is not None:
            talk.set_input(req.input or None)
        if req.mic is not None or req.input is not None:
            hub.emit(dict(talk.info(), type="talk"))
        if req.pressed is not None:
            await asyncio.to_thread(talk.press if req.pressed else talk.release)
        return talk.info()

    # --- the stage view, driven from anywhere (the phone, Claude, a script) ---

    stage_now = {"state": None, "seen": 0.0, "n": 0}

    @app.get("/api/stage", tags=["stage"])
    async def stage_where():
        """Where the app's stage view is: the song, how far in, the part and line of the words."""
        fresh = time.monotonic() - stage_now["seen"] < 10
        return {"open": talk.to_stage(), "state": stage_now["state"] if fresh else None}

    @app.post("/api/stage", tags=["stage"])
    async def stage_move(req: StageRequest):
        """Move the stage view: switch song, jump to a line or part of the words, a time, nudge
        them by bars, pause or carry on. The open stage view does it; with `live`, it allows for
        the time since the last words were said (so "we're at ..." lands where they were)."""
        move = req.model_dump(exclude_none=True)
        if set(move) <= {"live"}:
            raise ValueError("say where: a song, line, part, at, nudge or action")
        if req.action not in (None, "pause", "go", "top"):
            raise ValueError("action is pause, go or top")
        if not talk.to_stage():
            raise ValueError("the stage isn't open: open Stage in the g3xn app")
        if req.live and talk.said_at and time.monotonic() - talk.said_at < 60:
            move["ago"] = round(time.monotonic() - talk.said_at, 2)
        stage_now["n"] += 1
        hub.emit(dict(move, type="stage", n=stage_now["n"]))
        return {"sent": move}

    @app.post("/api/stage/state", tags=["stage"])
    async def stage_state(state: dict = Body(...)):
        """The stage view saying where it is (every couple of seconds while it's open)."""
        stage_now["state"], stage_now["seen"] = state, time.monotonic()
        return {"ok": True}

    @app.post("/api/talk/audio", tags=["claude"])
    async def talk_audio(request: Request, wake: bool = False, ago: float | None = None):
        """A recording (webm, ogg, wav...) from the phone or the app: turned into words, then sent
        to Claude (or the stage). `ago`: seconds since the recording started, when it was sent.
        `wake`: heard hands free, so only "Hey Claude..." (or the rest after one) counts. Returns
        the words."""
        arriving = time.monotonic()
        data = await request.body()
        if len(data) > 20 * 1024 * 1024:
            raise ValueError("that recording is too long")
        if ago is not None:
            ago += time.monotonic() - arriving             # and the time it took to get here
        if wake:
            return {"text": await asyncio.to_thread(talk.wake_audio, data, ago)}
        return {"text": await asyncio.to_thread(talk.audio, data, ago)}

    def footswitch_done(job):
        if job.exception():
            hub.emit({"type": "footswitch", "error": str(job.exception())})
        elif job.result().get("live"):
            hub.emit({"type": "live", "tone": job.result()["live"]})

    def gig_slots():
        """The slots of the gig on the pedal, in order ([] if none)."""
        try:
            return [s["slot"] for s in gigs.get(state["active_gig"])["loaded"]["slots"]] if state["active_gig"] else []
        except (OSError, KeyError, TypeError):
            return []

    def next_slot(p, slot, step):
        """The slot before or after, round the end, past the scratch slot."""
        while True:
            slot = (slot - 1 + step) % p.patch_count + 1
            if slot != p.scratch:
                return slot

    # --- tuner ---

    @app.post("/api/tuner", tags=["tuner"])
    async def tuner(req: TunerRequest):
        """Turn the tuner on or off. Readings arrive as "tuner" events on /api/events."""
        _refuse_if_lm_busy()

        def go(p):
            p.tuner(req.on)
            worker.tuner_on = req.on
            return {"tuner": req.on}
        return await run("tuner on" if req.on else "tuner off", go)

    @app.post("/api/tuner/read", tags=["tuner"])
    async def tuner_read(req: TunerReadRequest = TunerReadRequest()):
        """Run the tuner for a few seconds and report the note and how far off it was."""
        _refuse_if_lm_busy()
        return await run("tuning", lambda p: service.tuner(p, req.seconds))

    # --- level match (the Levels screen; see levelmatch.py) ---

    def _refuse_if_lm_busy():
        """While a level match job plays through the pedal, nothing else may change what the pedal plays."""
        kind = levelmatch.busy()
        if kind:
            raise PedalError(LM_BUSY % kind)

    def lm_backup(name):
        """The walk-through's backup folder: an absolute path, else the name of one of this daemon's backups."""
        if os.path.isabs(name):
            return name
        if backups:
            with contextlib.suppress(KeyError):
                return backups.folder(name)
        raise ValueError("there's no backup folder %r" % name)

    @app.get("/api/levelmatch", tags=["levelmatch"])
    async def lm_state():
        """Level match: whether it is installed and can run here, the rig and the cable, the job running and
        the last one, the queue, the DI clips and the reference. Never fails: `problem` says why it can't run."""
        return await asyncio.to_thread(levelmatch.state)

    @app.get("/api/levelmatch/devices", tags=["levelmatch"])
    async def lm_devices():
        """The WASAPI sound devices to play out of and record from."""
        return await asyncio.to_thread(levelmatch.devices)

    @app.put("/api/levelmatch/rig", tags=["levelmatch"])
    async def lm_rig(req: LmRigRequest, request: Request):
        """Change the rig: its setup (swap: One cable, split: Two channels) first, then the devices, the swap
        rig's playback gain and the cable (guitar or aux). Only Cameron sets the setup and the cable."""
        return await asyncio.to_thread(levelmatch.set_rig, source_of(request), **req.model_dump(exclude_unset=True))

    @app.post("/api/levelmatch/queue", tags=["levelmatch"])
    async def lm_queue(req: LmQueueRequest):
        """Start the walk-through: ref (UTB, read from pedal slot 1), the gig's songs in set order, then the
        rest of the backup's own patches. A walk-through with work in it needs replace=true; it is kept."""
        gig = _gig_or_404(req.gig) if req.gig else None
        return await asyncio.to_thread(levelmatch.build_queue, lm_backup(req.backup), gig, req.reference_from,
                                       req.first_own_slot, req.replace)

    @app.get("/api/levelmatch/decisions", tags=["levelmatch"])
    async def lm_decisions(since: float = 0.0, patch: str = ""):
        """Every decision newer than `since`, across the queue or for one patch, oldest first. Pass `now`
        as `since` next time."""
        return await asyncio.to_thread(levelmatch.decisions, since, patch)

    @app.get("/api/levelmatch/patches/{pid}", tags=["levelmatch"])
    async def lm_patch(pid: str):
        """One patch of the walk-through: its plan, clip, stomps, versions with their measures, listens,
        notes and decisions."""
        return await asyncio.to_thread(levelmatch.patch, pid)

    @app.put("/api/levelmatch/patches/{pid}", tags=["levelmatch"])
    async def lm_set_patch(pid: str, req: LmPatchRequest):
        """Change a patch: song, clip, start_s, seconds, stomp_effects, stomps, target_slot, and current
        (true: the patch the screen shows). clip and target_slot take null for none."""
        fields = {k: v for k, v in req.model_dump(exclude_unset=True).items()
                  if v is not None or k in ("clip", "target_slot")}
        return await asyncio.to_thread(levelmatch.set_patch, pid, **fields)

    @app.post("/api/levelmatch/probe", tags=["levelmatch"])
    async def lm_probe():
        """Check the loop with test chirps: delay, gain, noise, hum and echo, then the marker (swap) or the
        mute (split). Starts a job; its result is in the done event and GET /api/levelmatch/job."""
        return await asyncio.to_thread(levelmatch.probe)

    @app.post("/api/levelmatch/hiz", tags=["levelmatch"])
    async def lm_hiz():
        """The split rig's one-time Hi-Z gain, with the aux in the Hi-Z channel. Starts a job."""
        return await asyncio.to_thread(levelmatch.hiz)

    @app.post("/api/levelmatch/tone", tags=["levelmatch"])
    async def lm_tone():
        """A test tone through the loop, with a verdict that says which half of the loop is broken. Needs no
        cable, no probe and no queue, and changes nothing in the rig. Starts a job."""
        return await asyncio.to_thread(levelmatch.tone)

    @app.post("/api/levelmatch/calibrate", tags=["levelmatch"])
    async def lm_calibrate(req: LmCalibrateRequest = LmCalibrateRequest()):
        """Play a DI excerpt through the loop and solve the playback gain or the recorder offset. Starts a job."""
        return await asyncio.to_thread(levelmatch.calibrate, req.clip, req.start_s, req.seconds, req.solve)

    @app.post("/api/levelmatch/record", tags=["levelmatch"])
    async def lm_record(req: LmRecordRequest):
        """Record a DI clip, for `patch` when given (the split rig needs it). Starts a job."""
        return await asyncio.to_thread(levelmatch.record, req.clip, req.song, req.patch or None, req.replace,
                                       req.min_seconds, req.quiet_seconds, req.max_seconds)

    @app.post("/api/levelmatch/record_all", tags=["levelmatch"])
    async def lm_record_all(req: LmRecordAllRequest = LmRecordAllRequest()):
        """Record a DI for every song in one job, with the guitar in: a count-in, then a take of `seconds`,
        song after song in queue order (or `patches`). It leaves out ref and, with only_missing, every song
        that has a DI. Starts a job; each song's progress is in the job events."""
        return await asyncio.to_thread(levelmatch.record_all, req.seconds, req.lead_seconds, req.only_missing,
                                       req.patches)

    @app.post("/api/levelmatch/record_all/skip", tags=["levelmatch"])
    async def lm_record_all_skip():
        """End Record all's count-in or take now, keep no clip for that song, and go on to the next."""
        return await asyncio.to_thread(levelmatch.record_all_skip)

    @app.post("/api/levelmatch/record_all/redo", tags=["levelmatch"])
    async def lm_record_all_redo():
        """Record a song again: during a take, that song; during a count-in, the song before (its clip is
        deleted)."""
        return await asyncio.to_thread(levelmatch.record_all_redo)

    @app.post("/api/levelmatch/patches/{pid}/measure", tags=["levelmatch"])
    async def lm_measure(pid: str, request: Request, req: LmMeasureRequest = LmMeasureRequest()):
        """Play the patch's DI through a version and measure the take: `version` again, a new version from
        `from_version` with `changes` and `volume`, or from `tone`. Starts a job."""
        return await asyncio.to_thread(levelmatch.measure, pid, req.version, req.from_version, req.changes,
                                       req.volume, req.tone, req.why, req.start_s, req.seconds, source_of(request),
                                       req.label)

    @app.put("/api/levelmatch/patches/{pid}/versions/{n}", tags=["levelmatch"])
    async def lm_label_version(pid: str, n: int, req: LmVersionRequest):
        """Cameron's label for version n ("Softer", "Bolder"; kept as the version's `tag`) and his pick. label
        null clears it, and a label another version of the patch has moves here. picked true picks n, false
        clears the pick when it is n. Answers the patch, as GET /api/levelmatch/patches/{pid} does."""
        try:
            return await asyncio.to_thread(levelmatch.label_version, pid, n, **req.model_dump(exclude_unset=True))
        except LmNotFound as err:
            return JSONResponse({"error": str(err)}, status_code=404)

    @app.post("/api/levelmatch/patches/{pid}/listen", tags=["levelmatch"])
    async def lm_listen(pid: str, req: LmListenRequest = LmListenRequest()):
        """Record Cameron playing live through a version (swap rig, guitar in). Starts a job."""
        return await asyncio.to_thread(levelmatch.listen, pid, req.version, req.seconds, req.quiet_seconds)

    @app.post("/api/levelmatch/patches/{pid}/notes", tags=["levelmatch"])
    async def lm_note(pid: str, req: LmNoteRequest, request: Request):
        """A note on a patch: Claude's proposal, a finding, a question or a plain note."""
        return await asyncio.to_thread(levelmatch.add_note, pid, req.text, req.kind, req.version, source_of(request))

    @app.post("/api/levelmatch/patches/{pid}/decision", tags=["levelmatch"])
    async def lm_decide(pid: str, req: LmDecisionRequest, request: Request):
        """Cameron's decision: approve, deny, remove or note. From Claude, approve and remove quote his words."""
        return await asyncio.to_thread(levelmatch.decide, pid, req.decision, req.version, req.text,
                                       source_of(request))

    @app.post("/api/levelmatch/patches/{pid}/save", tags=["levelmatch"])
    async def lm_save(pid: str, req: LmSaveRequest = LmSaveRequest()):
        """Write the approved version into its slot and switch the pedal to it. A slot holding a patch needs
        replace=true and the slot named; the old patch is kept in a file."""
        return await asyncio.to_thread(levelmatch.save, pid, req.slot, req.replace,
                                       lambda slot: refuse_if_locked([slot]))

    @app.post("/api/levelmatch/scratch/clear", tags=["levelmatch"])
    async def lm_clear_scratch():
        """Write an Empty patch over the scratch slot when a job found a patch g3xn did not put there. The old
        patch is kept in a file. Refused while a job runs, or while a locked gig holds the slot."""
        return await asyncio.to_thread(levelmatch.clear_scratch, lambda slot: refuse_if_locked([slot]))

    @app.get("/api/levelmatch/job", tags=["levelmatch"])
    async def lm_job():
        """The level match job running now, and how the last one ended (its result or error)."""
        return await asyncio.to_thread(levelmatch.job)

    @app.post("/api/levelmatch/job/stop", tags=["levelmatch"])
    async def lm_stop(req: LmStopRequest = LmStopRequest()):
        """End the running job. keep: a recording ends and is kept. Any other job ends with "stopped"."""
        return await asyncio.to_thread(levelmatch.stop, req.keep)

    @app.get("/api/levelmatch/patches/{pid}/wave", tags=["levelmatch"])
    async def lm_wave(pid: str, version: int | None = None, listen: int | None = None, columns: int = 1000):
        """The waveform: the DI excerpt and a version's take lined up, a listen's take, or the DI alone."""
        return await asyncio.to_thread(levelmatch.wave, pid, version, listen, columns)

    def lm_audio(find, *args):
        """A take or DI as audio/wav for an <audio> element: Range requests work, so a phone's player can seek.
        The file comes from the patch's own record, never from the URL; a missing one is a 404."""
        try:
            path = find(*args)
        except NoAudio as err:
            return JSONResponse({"error": str(err)}, status_code=404)
        return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.get("/api/levelmatch/patches/{pid}/versions/{n}/take", tags=["levelmatch"])
    async def lm_version_take(pid: str, n: int):
        """The take version n's measure recorded through the pedal."""
        return await asyncio.to_thread(lm_audio, lambda: levelmatch.take_file(pid, version=n))

    @app.get("/api/levelmatch/patches/{pid}/listens/{n}/take", tags=["levelmatch"])
    async def lm_listen_take(pid: str, n: int):
        """The take of listen n: Cameron playing live through a version."""
        return await asyncio.to_thread(lm_audio, lambda: levelmatch.take_file(pid, listen=n))

    @app.get("/api/levelmatch/patches/{pid}/di", tags=["levelmatch"])
    async def lm_di(pid: str):
        """The patch's DI clip, the whole of it: the dry guitar before the pedal."""
        return await asyncio.to_thread(lm_audio, levelmatch.di_file, pid)

    @app.get("/api/levelmatch/patches/{pid}/spectrum", tags=["levelmatch"])
    async def lm_spectrum(pid: str, versions: str = ""):
        """The spectrum of the DI, each version named (versions=1,3; default every measured one) and the
        reference, shape only."""
        try:
            ns = [int(n) for n in versions.split(",")] if versions else None
        except ValueError:
            raise ValueError("versions is a list of version numbers: versions=1,3") from None
        return await asyncio.to_thread(levelmatch.spectrum, pid, ns)

    # --- live events ---

    @app.websocket("/api/events")
    async def events(ws: WebSocket):
        if refusal(ws.scope, "/api/events", ws.headers, ws.cookies):
            await ws.close(code=1008)
            return
        await ws.accept()
        q = asyncio.Queue(maxsize=500)
        hub.clients.add(q)

        async def send_events():
            await ws.send_json(worker.snapshot())
            if worker.names:
                await ws.send_json({"type": "patches", "patches": [{"slot": n, "name": name}
                                                                   for n, name in sorted(worker.names.items())]})
            await ws.send_json(dict(history.summary(), type="history"))
            await ws.send_json(gigs_event())
            job = (await asyncio.to_thread(levelmatch.job))["job"]
            await ws.send_json({"type": "levelmatch", "kind": "job", "job": job})
            while True:
                await ws.send_json(await q.get())

        sender = asyncio.create_task(send_events())
        try:
            while True:
                await ws.receive_text()        # nothing to read yet; this notices the client leaving
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sender.cancel()
            hub.clients.discard(q)

    if os.path.isdir(UI_DIR):
        app.mount("/", UiFiles(directory=UI_DIR, html=True), name="ui")

    return app


class UiFiles(StaticFiles):
    """app/dist as the daemon serves it. index.html (and every page outside assets/) answers Cache-Control:
    no-cache, so the Electron window asks again after npm run build and never keeps an old screen. The files
    under assets/ carry a hash in their names, so they keep the default."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if not path.replace("\\", "/").startswith("assets/"):
            response.headers["Cache-Control"] = "no-cache"
        return response


def start_in_thread(make_pedal, port=DEFAULT_PORT, announce=True, history_file=None, gigs_folder=None,
                    remote=None, footswitches=None, chat=None, talk=None, backups_folder=None, tracks_folder=None,
                    guitars_file=None, gig_sync=None, levelmatch_folder=None, sound=None):
    """Run the daemon on a background thread (for the desktop window and tests).
    Returns (url, stop) once it is serving."""
    app = create_app(make_pedal, port, announce, history_file, gigs_folder, remote, footswitches=footswitches,
                     chat=chat, talk=talk, backups_folder=backups_folder, tracks_folder=tracks_folder,
                     guitars_file=guitars_file, gig_sync=gig_sync, levelmatch_folder=levelmatch_folder, sound=sound)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, name="g3xn-daemon", daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("the g3xn daemon could not start (is port %d in use?)" % port)
        time.sleep(0.02)

    def stop():
        server.should_exit = True
        thread.join(timeout=10)
    return "http://127.0.0.1:%d" % port, stop


class ModeServer:
    """One daemon, one pedal at a time. build(model, switch) makes the app for a pedal; switch(key)
    stops the server and starts it again for the other pedal on the same port, so the app's pages
    and Claude keep the address. Each start pins this process to its pedal (models.pin), so the
    catalog, new patches and the Claude chat it starts are that pedal's."""

    def __init__(self, build, port, first):
        self.build, self.port = build, port
        self.key = None
        self.server = None
        self._next = models.get(first).key
        self._stopped = False

    @property
    def started(self):
        return bool(self.server and self.server.started)

    def switch(self, key):
        self._next = models.get(key).key
        if self.server:
            self.server.should_exit = True

    def stop(self):
        self._stopped = True
        interrupt = getattr(self.build, "interrupt", None)   # a sign-in waiting on the GitHub CLI
        if interrupt:
            interrupt()
        if self.server:
            self.server.should_exit = True

    def run(self):
        try:
            while self._next and not self._stopped:
                self.key, self._next = self._next, None
                models.pin(self.key)
                app = self.build(models.get(self.key), self.switch)
                self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port,
                                                            log_level="warning", timeout_graceful_shutdown=5))
                self.server.run()
        finally:
            close = getattr(self.build, "close", None)      # what lives across switches (the chat)
            if close:
                close()


def start_modes_in_thread(build, port, first):
    """Run a ModeServer on a background thread. Returns (url, stop, server) once it is serving."""
    modes = ModeServer(build, port, first)
    thread = threading.Thread(target=modes.run, name="g3xn-daemon", daemon=True)
    thread.start()
    while not modes.started:
        if not thread.is_alive():
            raise RuntimeError("the g3xn daemon could not start (is port %d in use?)" % port)
        time.sleep(0.02)

    def stop():
        modes.stop()
        thread.join(timeout=15)
    return "http://127.0.0.1:%d" % port, stop, modes


def app_builder(args, port=None):
    """(model, switch) -> the daemon's app for one pedal, from the command line options
    (add_pedal_options, and --port / --remote / --remote-port when the program has them).
    The real pedal keeps each pedal's history, gigs, guitar notes and backups apart; a virtual
    one keeps nothing, and never touches the mode file."""
    real = args.sim is None
    port = port or getattr(args, "port", DEFAULT_PORT)
    make = pedal_factory(args)
    remote = Remote(REMOTE_FILE if real else None, port=getattr(args, "remote_port", REMOTE_PORT), use_tailscale=real)
    footswitches = Footswitches(MIDI_FILE if real else None)
    tracks = TRACKS_FOLDER if real else tempfile.mkdtemp(prefix="g3xn-tracks-")
    was = {"remote_on": getattr(args, "remote", False), "emit": None}
    sync = GigSync({m.key: GigLibrary(m.gigs_folder) for m in models.MODELS.values()}) if real else None

    def emit(event):                                # to whichever app is up now
        with contextlib.suppress(RuntimeError):     # between two apps: nobody to tell
            if was["emit"]:
                was["emit"](event)
    # One conversation with Claude across pedal switches: asking Claude for the bass pedal mustn't
    # stop Claude mid-answer. It starts again (same conversation) with the new pedal's instructions.
    chat = Chat("http://127.0.0.1:%d" % port, emit)

    def build(model, switch):
        def change(key):
            was["remote_on"] = remote.on            # the phone remote comes back on if it was
            if real:
                models.use(key)                     # Claude and the command line follow the app
            chat.refresh()
            switch(key)
        make_pedal = make(model)                    # under --sim, this makes the model's virtual device
        if real:
            levelmatch_folder, sound = os.path.join(os.path.dirname(model.history_file), "levelmatch"), audio.SoundCard
        else:                                       # a loop over the virtual pedal: for screens, not numbers
            device = make.devices[model.key]
            levelmatch_folder, sound = None, lambda output, input: audio.SimLoop(device)
        app = create_app(make_pedal, port, announce=real, history_file=model.history_file if real else None,
                         gigs_folder=model.gigs_folder if real else None,
                         backups_folder=service.backup_root_of(model) if real else None, tracks_folder=tracks,
                         guitars_file=model.guitars_file if real else None, remote=remote,
                         remote_on=was["remote_on"], footswitches=footswitches, chat=chat, keep_chat=True,
                         model=model, switch=change, gig_sync=sync, levelmatch_folder=levelmatch_folder,
                         sound=sound, notice=Notifier() if real else None)
        was["emit"] = app.state.emit
        return app
    def close():
        chat.close()
        if sync:
            sync.close()          # a GitHub CLI sign-in still waiting
    build.close = close
    build.interrupt = sync.close if sync else None
    return build


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _arrived_on(scope, port):
    """Did this request come in on `port` (rather than look like it, from its headers)?"""
    server = scope.get("server")
    return bool(server) and server[1] == port


def _local_request(headers):
    """Sent to 127.0.0.1/localhost by a page on this computer (or by a non-browser client)."""
    local = ("127.0.0.1", "localhost")
    host = (headers.get("host") or "").rsplit(":", 1)[0]
    origin = headers.get("origin")
    return host in local and (not origin or origin.split("://", 1)[-1].rsplit(":", 1)[0] in local)


def _write_discovery(port):
    os.makedirs(os.path.dirname(DISCOVERY_FILE), exist_ok=True)
    with open(DISCOVERY_FILE, "w") as f:
        json.dump({"url": "http://127.0.0.1:%d" % port, "pid": os.getpid()}, f)


def _remove_discovery():
    with contextlib.suppress(OSError):
        os.remove(DISCOVERY_FILE)


def add_pedal_options(ap):
    ap.add_argument("--pedal", default="", metavar="KEY",
                    help="the pedal to start on: g3xn (guitar) or b1xfour (bass). Default: the mode (g3xn mode)")
    ap.add_argument("--scratch", type=int, default=None,
                    help="slot used for auditions (default: 150 on the G3Xn, 50 on the B1X FOUR)")
    ap.add_argument("--sim", nargs="?", const="", metavar="BACKUP",
                    help="use a virtual pedal, loaded from a backup folder (default data/pedal_dump if present)")


def first_pedal(args):
    """The pedal to start on: --pedal, else the mode."""
    return models.get(args.pedal) if args.pedal else models.active()


def pedal_factory(args):
    """model -> (() -> Pedal) for the options from add_pedal_options: the real pedal, or a virtual
    one. Each pedal has its own virtual device, kept for as long as this program runs, in the
    factory's `devices` by model key (level match's SimLoop plays through it)."""
    devices = {}

    def scratch(model):
        return args.scratch if args.scratch and args.scratch <= model.patch_count else None

    def for_model(model):
        model = models.get(model)
        if args.sim is None:
            return lambda: Pedal(scratch=scratch(model), model=model.key)
        if model.key not in devices:
            from .sim import VirtualPedal
            dump = os.path.join(REPO, "data", "pedal_dump" if model.key == "g3xn" else os.path.join(model.key, "pedal_dump"))
            folder = args.sim if args.sim and not devices else dump       # a named backup is the first pedal's
            devices[model.key] = (VirtualPedal.from_backup(folder, model.key) if os.path.isdir(folder)
                                  else VirtualPedal(model=model.key))
        device = devices[model.key]
        return lambda: Pedal(scratch=scratch(model), device=device)
    for_model.devices = devices
    return for_model


def main(argv=None):
    ap = argparse.ArgumentParser(prog="g3xn-daemon", description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--remote", action="store_true", help="start the phone remote (listen on the local network)")
    ap.add_argument("--remote-port", type=int, default=REMOTE_PORT, help="the phone remote's port (default %d)" % REMOTE_PORT)
    add_pedal_options(ap)
    args = ap.parse_args(argv)

    first = first_pedal(args)
    if args.pedal and args.sim is None:
        models.use(first.key)           # started on a named pedal: Claude and the command line follow
    print("g3xn daemon on http://127.0.0.1:%d, on the %s (API docs at /docs)%s" % (
        args.port, first.name, "" if os.path.isdir(UI_DIR) else
        "; build the app with: cd app && npm install && npm run build"))
    ModeServer(app_builder(args), args.port, first.key).run()


if __name__ == "__main__":
    main()
