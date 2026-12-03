"""Level match: the walk-through behind the Levels screen.

Cameron goes through his patches one at a time. For each one the app records his dry guitar (the
DI), plays it back through versions of the patch, and measures loudness, squash and EQ against UTB,
the reference. Claude proposes versions in chat. Cameron approves, denies or removes them, and an
approved version is saved to its slot.

    lm = LevelMatch(folder, "g3xn", worker.submit, hub.emit, worker.watch, worker.unwatch,
                    sound=audio.SoundCard, names=lambda: dict(worker.names))
    lm.build_queue(backup_folder, gig)     # ref (UTB, from pedal slot 1), the gig's songs, the rest
    lm.state()                             # what GET /api/levelmatch answers

The session lives in its folder: session.json, the DI clips in di/, and each version's bytes in
versions/<patch>/v<n>.zptc. docs/specs/2026-12-02-level-match-engine-design.md names every field.
Plan steps, status and every number against the reference are worked out on each read, never kept.

The jobs (probe, hiz, tone, calibrate, record, measure, listen) run one at a time on the engine's own
thread. Each job method checks what it can at once and returns an LmJob. The rest arrives as a
`done` event and in job()["last"].

numpy and sounddevice load only inside functions, so the daemon loads without the levelmatch extra.
A refusal raises ValueError when the request is wrong (the daemon answers 400), and PedalError when
it cannot be done now (409).
"""
import bisect
import collections
import contextlib
import copy
import json
import logging
import math
import os
import re
import shutil
import threading
import time
import unicodedata

from . import audio, models, notify, service
from . import protocol as P
from .backups import FILE as BACKUP_FILE, STAMP
from .patch import MAX_VOLUME, Patch
from .pedal import PedalError, ScratchTaken, same_sound

SETUPS = ("swap", "split")
CABLES = ("guitar", "aux")
NOTE_KINDS = ("proposal", "finding", "question", "note")
DECISIONS = ("approve", "deny", "remove", "note")
STEPS = (("di", "Record the DI"), ("calibrate", "Calibrate the loop"), ("baseline", "Measure as it was"),
         ("propose", "Claude's proposal"), ("versions", "Try versions"), ("approve", "Cameron approves"),
         ("save", "Save to slot"))
CLIP_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,59}$")
MAX_GAIN_DB = 20.0          # the playback gain, either way
QUIET_LU = -1.0             # at patch volume 120 and this far under the reference: problem 3
PEDAL_SECONDS = 30          # the longest a short pedal job may take
REF_DECISION = "approved in the trial on 2026-12-02"
NO_SOUND = "level match has no sound here: "
SPLIT_GAIN = "the split rig sets its playback gain itself: measure the Hi-Z gain, or calibrate with solve gain"
WORK_IN_IT = "the walk-through already has work in it: send replace=true to start again (the old session is kept)"
ORDER = "save or remove %s first: slots follow the set order (or send slot)"
OUT_OF_VOLUME = ("patch volume is at 120 and it is still %.1f LU quiet: lower the set and raise a level effect "
                 "after the amp")

RATE = audio.RATE
DI_NAME = "LM DI"           # the patch a DI records through, and the Empty patch the split rig plays through
MARKER = "Gt GEQ 7"         # the dummy stomp at chain position 1: every band at 0 dB, VOL 80, stored off
DI_VIA_HIZ = os.environ.get("G3XN_LM_DI_VIA_HIZ") == "1"   # Cameron's wiring: swap setup, but the DI goes
                                                            # through its own Hi-Z channel, which the pedal
                                                            # channel's monitor dial (the offset) never touches
PEAK_CUT_SHARE = 0.0001     # playback cuts at most this share of samples at full scale (Les Paul, 2026-12-03:
                            # 125 of 3 million samples over, 0.003 dB of loudness)
EXTRA_MARKERS = ("ParaEQ", "ParaEQ")   # the second and third footswitch: Gain 24 = 0 dB, VOL 80, stored off
LEAD, TAIL = 0.3, 1.0       # seconds of silence before and after a played excerpt
CHIRP_LEVELS = (-46, -40, -34, -28, -22, -16)   # the probe's chirp peaks, dBFS
CHIRP_TOP_DB = -12.0        # the probe stops raising the level once a return peaks over this
CHIRP_SECONDS, CHIRP_TAIL = 0.06, 0.5
SILENCE_SECONDS = 3.0
BACK_DB = 20.0              # a chirp came back when its return peaks this far over the noise
SNR_DB = 30.0               # the Hi-Z gain's snr check
SAME_DB = 0.5               # the gain, level and dial checks
SAME_MS = 10.0              # the delay check: each chirp opens its own duplex stream across two sound cards,
                            # and each stream starts up to ~6 ms apart (measured on the real rig 2026-12-03).
                            # Every take is lined up on its own, so that skew moves no number. A second path
                            # into the loop shows up in the echo check.
ECHO_DB = -30.0
MARKER_DB = 0.2
MUTE_DB = -40.0
FLAT_DB, FLAT_FROM, FLAT_TO, COHERENT = 1.5, 80, 4000, 0.85   # the real rig's two flat mixer channels
                                                                # tilt 1.4 dB from 250 Hz to 4 kHz, coherence 0.90
                                                                # at 4 kHz (2026-12-03): harmless to loudness
NULL_DB = -10.0
MARGIN_SECONDS = 0.25       # calibrate's marker halves leave this much out on each side of the switch
NOISE_DB = -60.0            # more noise than this under a DI is a problem
TAKE_BACK_DB = 10.0         # a take came back when it plays this far over the lead's noise
HEAVY_SQUASH = 2.0
LATE_SECONDS = 0.15
EARLY_SECONDS = 0.02        # a stomp job goes out this long before it is due
POLL_SECONDS = 0.1          # the record watcher reads the edit buffer this often
CUT_SECONDS = 0.5           # a DI cut short keeps the audio up to this long before the change
ALIGN_SECONDS = 20.0        # a take lines up on this much of its start
LEVEL_EVERY, JOB_EVERY = 0.25, 0.5      # at most 4 level events and 2 job events a second
MAX_LISTEN = 240
STOP_SECONDS = 5
TONE_HZ, TONE_DB, TONE_SECONDS = 440.0, -20.0, 2.0     # the test tone: its pitch, its peak in dBFS, its length
TONE_FADE = 0.01            # seconds of fade in and out, so the tone starts and ends without a click
TONE_FROM, TONE_TO = 0.7, 1.9   # the steady part of a test tone's recording, in seconds: past the lead and
                                # a delay up to 0.4 s, and before the tone ends
HUM_HZ = 60.0
LOUD_DB = 6.0               # a test tone that comes back more than this over what was sent: the loop is too loud
SINE_RMS_DB = 3.01          # a sine's peak over its RMS
RAISED = {"probe": "delay", "hiz": "gain", "calibrate": "level"}  # the failed check a job that raised keeps
COLOURS = ((90, 200, 240), (240, 140, 60), (200, 110, 230), (110, 220, 140), (240, 90, 120))
DI_COLOUR, REF_COLOUR = (160, 160, 160), (240, 200, 60)

BUSY = "level match is busy (%s): wait, or stop it first"
SCRATCH_TAKEN = "scratch slot %d holds %r: press Clear the scratch slot (a copy is kept) or pick another scratch slot"
NO_QUEUE = "build the queue first: pick the backup and the gig"
SAY_CABLE = "say which cable is in first: Guitar in or Aux in"
GUITAR_IS_IN = "the guitar is plugged in: put the aux cable in the pedal input, then press Aux in"
AUX_IS_IN = "the aux cable is plugged in: plug the guitar into the pedal, then press Guitar in"
PROBE_FIRST = "probe the loop first: the %s is not checked yet"
SPLIT_STEPS, SPLIT_STEP_DB = 3, 12.0   # a split gain solve's first pass that clips plays again this much lower
NO_LEVEL ="set the playback level first: measure the Hi-Z gain, or calibrate with solve gain"
HIZ_SWAP = "the Hi-Z gain is for the split rig: switch the rig to two channels"
LISTEN_SPLIT = "Listen needs the guitar in the pedal: switch the rig to one cable"
SPLIT_PATCH = "the split rig records a DI for one patch: send patch"
GAIN_FIRST = "calibrate with solve gain first: the playback gain is not solved on this rig"
NOT_CALIBRATED = "calibrate the loop first (aux in, the DI patch)"
NO_DI = "%s has no DI yet: record one with the guitar in"
NO_CLIP_HERE = "record a DI on the %s rig first: calibrate plays one"
OTHER_RIG = "%s was recorded on the %s rig: record it again, or switch the rig back"
CLIPPED_DI = "%s clipped while it was recorded: record it again"
NO_MEASURE = "%s v%d has no measure yet"
NO_TAKE = "%s v%d has no take yet: play it through first"
BAD_NAME = "a DI name is lowercase letters, digits and dashes, up to 60"
NAME_TAKEN = "there's already a DI called %r: pick another name, or send replace=true"
ONE_SOURCE = "give one of version, from_version or tone"
NOTHING_BACK = "nothing came back from the pedal: check the aux cable, the pedal's output and the monitor dial"
NOTHING_HIZ = "nothing came back through the Hi-Z channel: plug the aux into the Hi-Z channel, not the pedal"
NOTHING_HEARD = "no sound for 900 s: nothing was recorded"
UNKNOWN_DIAL = "recorded at an unknown monitor dial: record it again"
DIAL_MOVED = ("the monitor dial moved by %+.1f dB since the playback level was set: put it back, or set it again "
              "(Hi-Z gain, or calibrate with Gain) and record the DIs again")
SPLIT_RESPONSE = "the Hi-Z channel and the pedal channel differ: check both channels' EQ is flat"
DI_CLIPPED = "the DI clipped %d samples: turn the monitor dial down, calibrate (offset), and record it again"
DI_NOISE = ("the DI has %.0f dBFS of noise under the playing: check the pedal's mixer channel is silent and no "
            "Windows sound plays")
LEFT = "the pedal left the scratch slot at %.1f s"
CHANGED = "the scratch slot changed at %.1f s"
TAKE_CLIPPED = ("the recording side clipped %d samples: turn the monitor dial down, then calibrate again "
                "(recorder offset)")
HEAVY = "heavy squash: it evens playing out by %.1f to 1"
NO_BASELINE = "calibrate first: there is no Empty baseline for the squash"
LATE = "%s %s landed %.2f s late"
CHANGED_TAKE = "the scratch slot changed during the take: measure again"
ALL_SECONDS = 240          # the longest take Record all makes
ALL_LEAD = 60               # the longest lead-in before each take
NOT_ALL = "Record all is not running"
NOTHING_TO_RECORD = ("nothing to record: every song picked has a DI already (send only_missing=false to record them "
                     "again)")
NO_REDO = "there's no take to record again yet"
SKIPPED = "skipped"

MISSED = "%s %s at %.1f s did not land: measure again"
DROPPED = "the sound devices lost %d blocks of audio during the take: %s again"
TONE_WORKS = "the tone came back at %+.1f dB: the loop works"
TONE_NOTHING = "nothing came back: check the aux cable, the pedal output, and that channel's monitor knob"
TONE_LOUD = ("it came back %+.1f dB louder than sent: turn that channel's monitor knob down to where the loop is near "
             "0 dB")
TONE_NOISE = "noise at %.0f dBFS: turn the guitar volume to 0"
GAIN_RANGE = ("%s comes back %+.0f dB from the DI, past the 20 dB the playback gain makes up: turn that mixer "
              "channel %s, then try again")
TAG_LENGTH = 24             # the longest label Cameron gives a version ("Softer", "Bolder", "Your patch")
BAD_TAG = "a label is 1 to %d characters" % TAG_LENGTH

log = logging.getLogger("g3xn.levelmatch")


class NoAudio(Exception):
    """A take or DI the Levels screen asks to play is not there: the daemon answers 404 with this text."""


class NotFound(ValueError):
    """A label or a pick names a patch or a version that is not in the walk-through: the daemon answers 404."""


def fresh_rig():
    """The rig before anything is set or measured."""
    return {"setup": "swap", "output": "BenQ", "input": "Rocksmith", "playback_gain_db": 0.0, "offset_db": 0.0,
            "delay_ms": None, "baseline_slope": None, "calibrated_at": None, "probed_at": None, "hiz_gain_db": None,
            "hiz_at": None, "gain_at": None, "loop_db": None, "dial_at": None, "checks": []}


class LevelMatch:
    """The walk-through session. Every public method is thread-safe: one lock guards the session,
    and it is never held while the pedal works or sound plays."""

    def __init__(self, folder, model, submit, emit, watch=None, unwatch=None, sound=None, heard=None, names=None,
                 notice=None):
        """folder: the session folder. model: the pedal's models.Model or key. submit: the pedal worker's
        submit(label, fn, touches). emit: sends one event to every client. watch, unwatch: the worker's
        watcher hooks. sound: (output, input) -> a loop (audio.SoundCard or audio.SimLoop), None for no
        sound. heard: (view, reason) when a job changes what the scratch slot plays. names: () -> the
        name of every pedal slot, {slot: name}. notice: (text) once each job ends, with the text the
        done event carries (notify.message); None sends nothing."""
        self.folder = os.path.abspath(folder)
        self.model = models.get(model)
        self.submit, self.emit, self.watch, self.unwatch = submit, emit, watch, unwatch
        self.sound, self.heard, self.names, self.notice = sound, heard, names, notice
        self._control = None            # Record all's skip and redo: {job, command, poke}
        self._lock = threading.RLock()
        self._cable = None              # never kept: the cable can move while the app is closed
        self._job = self._last = None   # the job running now (LmJob), and how the last one ended (LmDone)
        self._saving = None             # "save" or "clear" while one writes to the pedal: no job starts until it ends
        self._step = None               # the plan step the running job works on
        self._jobs = 0                  # job ids handed out so far
        self._thread = None
        self._halt = threading.Event()  # set by stop(): the running job ends
        self._keep = True               # a stopped record or listen keeps its take
        self._told = 0.0                # when the last job event went out
        self.gate = None                # the TakeGate of the take recording now, or the last one
        self._stamped = 0.0
        self.session = self._load()

    # --- reading ---

    def state(self):
        """The LevelMatch reply: whether it can run, the rig and cable, the queue, the clips and the reference."""
        installed = audio.installed()
        with self._lock:
            problem = self._problem()
            rig = self.session["rig"]
            return copy.deepcopy({
                "installed": installed, "available": not problem, "problem": problem, "folder": self.folder,
                "cable": "split" if rig["setup"] == "split" else self._cable, "rig": rig, "job": self._job,
                "last": self._last, "source": self.session["source"], "reference": self._reference(),
                "current": self.session["current"], "next_slot": self.next_slot(), "clips": self._clips(),
                "queue": [self._summary(p) for p in self.session["queue"]]})

    def patch(self, pid):
        """One patch in full (LmPatch), with its numbers against the reference worked out now."""
        with self._lock:
            p = self._find(pid)
            ref = self._reference_measure()
            versions = [dict(v, measure=self._against(v["measure"], v["tone"]["volume"], ref) if v["measure"] else None)
                        for v in p["versions"]]
            listens = [dict(listen, vs_reference_lu=self._listen_gap(listen, ref)) for listen in p["listens"]]
            return copy.deepcopy(dict(self._summary(p), picked=p["picked"], clip=p["clip"], start_s=p["start_s"],
                                      seconds=p["seconds"],
                                      stomp_effects=p["stomp_effects"], stomps=p["stomps"], versions=versions,
                                      listens=listens, notes=p["notes"], decisions=p["decisions"]))

    def decisions(self, since=0.0, pid=""):
        """Every decision newer than `since`, across the queue or for one patch, oldest first. Pass
        `now` as `since` next time to get only the new ones."""
        with self._lock:
            now = self._stamp()
            patches = [self._find(pid)] if pid else self.session["queue"]
            found = [dict(d, patch=p["id"], name=p["name"], song=p["song"])
                     for p in patches for d in p["decisions"] if d["at"] > since]
            return copy.deepcopy({"now": now, "decisions": sorted(found, key=lambda d: d["at"])})

    def devices(self):
        """The WASAPI sound devices to pick from: {outputs, inputs, problem}."""
        return audio.devices()

    def job(self):
        """{job, last}: the job running now, and how the last one ended."""
        with self._lock:
            return copy.deepcopy({"job": self._job, "last": self._last})

    def busy(self):
        """The kind of the job running now, or None."""
        with self._lock:
            return self._job["kind"] if self._job else self._saving

    def wave(self, pid, version=None, listen=None, columns=1000):
        """LmWave: with version, the DI excerpt that version's measure played and its take, lined up. With
        listen, that listen's take only. With neither, the patch's DI excerpt only. Raw samples, no offset;
        marks and stomps are made relative to start_s."""
        from . import sound
        if not 100 <= columns <= 4000:
            raise ValueError("columns is 100 to 4000")
        with self._lock:
            p = self._find(pid)
            if listen is not None:
                heard = next((x for x in p["listens"] if x["n"] == listen), None)
                if heard is None:
                    raise ValueError("%s has no listen %d" % (pid, listen))
                clip, start_s, seconds, take, stomps = None, 0.0, heard["seconds"], heard["take"], []
            elif version is not None:
                m = self._version(p, version)["measure"]
                if m is None:
                    raise ValueError(NO_MEASURE % (pid, version))
                clip, start_s, seconds, take, stomps = m["clip"], m["start_s"], m["seconds"], m["take"], m["stomps"]
            else:
                if p["clip"] is None:
                    raise PedalError(NO_DI % pid)
                clip, start_s, seconds, take, stomps = p["clip"], p["start_s"], p["seconds"], None, p["stomps"]
            if take is None:
                info = self._existing_clip(clip)            # the DI excerpt is all there is to show
            else:
                info = self._clip(clip) if clip else None   # a deleted DI still leaves the take
        di = self._excerpt(info, start_s, seconds) if info else None
        back = audio.read_wav(take) if take else None
        if back is not None and di is not None:
            back = back[:len(di)]
        seconds = len(di if di is not None else back) / RATE
        inside = [s for s in stomps if start_s <= s["at_s"] <= start_s + seconds]
        return {"start_s": start_s, "seconds": _r2(seconds), "columns": columns,
                "di": sound.envelope(di, columns) if di is not None else None,
                "take": sound.envelope(back, columns) if back is not None else None,
                "marks": [dict(m, at_s=_r2(m["at_s"] - start_s)) for m in (info["marks"] if info else [])
                          if start_s <= m["at_s"] <= start_s + seconds],
                "stomps": [dict(s, **{k: _r2(s[k] - start_s) for k in ("at_s", "landed_s") if s.get(k) is not None})
                           for s in inside]}

    def take_file(self, pid, version=None, listen=None):
        """The WAV of a version's measured take, or with listen, of that listen's take, for the screen's
        players. The path comes from the patch's own record and must sit in takes/: NoAudio otherwise, or
        when there is no such patch, version, take or file."""
        with self._lock:
            try:
                p = self._find(pid)
                if listen is not None:
                    heard = next((x for x in p["listens"] if x["n"] == listen), None)
                    if heard is None:
                        raise ValueError("%s has no listen %d" % (pid, listen))
                    path, what = heard["take"], "%s listen %d" % (pid, listen)
                else:
                    m = self._version(p, version)["measure"]
                    if m is None or not m.get("take"):
                        raise ValueError(NO_TAKE % (pid, version))
                    path, what = m["take"], "%s v%d" % (pid, version)
            except ValueError as err:
                raise NoAudio(str(err)) from None
        return self._audio_in("takes", path, "the take of " + what)

    def di_file(self, pid):
        """The WAV of the patch's DI clip, the whole clip, for the screen's players: NoAudio when there is
        no such patch, the patch has no DI, or di/ has no such clip."""
        with self._lock:
            try:
                clip = self._find(pid)["clip"]
            except ValueError as err:
                raise NoAudio(str(err)) from None
        if clip is None:
            raise NoAudio(NO_DI % pid)
        if not CLIP_NAME.match(clip) or not os.path.isfile(self._path("di", clip + ".wav")):
            raise NoAudio("there's no DI called %r" % clip)
        return self._audio_in("di", self._path("di", clip + ".wav"), "the DI " + clip)

    def _audio_in(self, part, path, what):
        """path, resolved, when it is a file inside the session's folder `part`: NoAudio otherwise."""
        real = os.path.realpath(path)
        inside, seen = (os.path.normcase(x) for x in (os.path.realpath(self._path(part)), real))
        try:
            within = os.path.commonpath([inside, seen]) == inside and seen != inside
        except ValueError:                             # another drive
            within = False
        if not within:
            raise NoAudio("%s is not in the level match folder" % what)
        if not os.path.isfile(real):
            raise NoAudio("%s is gone from the disk" % what)
        return real

    def spectrum(self, pid, versions=None):
        """LmSpectrum: the DI, each version named (default: every measured one) and the reference, each shifted
        so its total power equals the DI's. The DI is the excerpt of the newest version named, else the
        patch's own."""
        from . import sound
        with self._lock:
            p = self._find(pid)
            ns = [v["n"] for v in p["versions"] if v["measure"]] if versions is None else list(versions)
            measures = [self._version(p, n)["measure"] for n in ns]
            for n, m in zip(ns, measures):
                if m is None:
                    raise ValueError(NO_MEASURE % (pid, n))
            source = measures[-1] if measures else p
            if source["clip"] is None:
                raise PedalError(NO_DI % pid)
            info = self._existing_clip(source["clip"])
        base = sound.spectrum(self._excerpt(info, source["start_s"], source["seconds"]))
        with self._lock:
            curves = self._curves([(n, m["spectrum"]) for n, m in zip(ns, measures)], base)
        return {"hz": list(sound.SPECTRUM_HZ), "curves": curves}

    # --- the queue ---

    def build_queue(self, folder, gig=None, reference_from=94, first_own_slot=76, replace=False):
        """Start a walk-through. The queue is ref (UTB, read from pedal slot 1), then the gig's songs in
        set order, then the other non-Empty backup slots from first_own_slot up. folder: the backup
        folder. gig: a saved gig, or None. reference_from: the backup slot UTB came from, left out.
        A walk-through so far is kept in old/<time>/. One with work in it needs replace=True."""
        backup = _read_backup(folder)
        ref = self._pedal("reading slot 1 for the reference", lambda pedal: pedal.read_raw(1))
        with self._lock:
            self._not_busy()
            if not replace and any(_has_work(p) for p in self.session["queue"]):
                raise PedalError(WORK_IN_IT)
            queue, skipped, firsts = self._queue(backup, ref, gig, reference_from, first_own_slot)
            if self.session["queue"]:
                self._keep_old()
            for pid, data in firsts.items():
                self._write_version(pid, 1, data)
            self.session.update(source={"backup": os.path.abspath(folder), "gig": gig.get("id") if gig else None,
                                        "gig_name": gig.get("name") if gig else None, "skipped": skipped},
                                queue=queue, current="ref")
            self._changed(None)
        return self.state()

    def _queue(self, backup, ref, gig, reference_from, first_own_slot):
        """The queue's patches, the gig songs left out, and each patch's v1 bytes by id. A song's backup
        slot is its from_slot, else its slot. A second song on a slot joins the first one's song."""
        first = self._new_patch("ref", ref, "", "", 1, "pedal")
        first.update(approved=1, saved_slot=1, saved_version=1)
        first["decisions"].append({"at": self._stamp(), "decision": "approve", "version": 1, "text": REF_DECISION,
                                   "source": "app"})
        queue, skipped = [first], []
        by_slot = {} if reference_from is None else {reference_from: first}
        for entry in (gig or {}).get("patches", []):
            slot, song = entry.get("from_slot") or entry.get("slot"), entry.get("song", "")
            if slot in by_slot:
                p = by_slot[slot]
                p["song"] = " / ".join(s for s in (p["song"], song) if s)
            elif slot not in backup or _is_empty(backup[slot]):
                skipped.append(song)
            else:
                by_slot[slot] = self._new_patch("p%03d" % slot, backup[slot], song, entry.get("artist", ""), slot,
                                                "backup")
                queue.append(by_slot[slot])
        for slot in sorted(backup):
            if (slot >= first_own_slot and slot not in by_slot and slot != self.model.scratch
                    and not _is_empty(backup[slot])):
                queue.append(self._new_patch("p%03d" % slot, backup[slot], "", "", slot, "backup"))
        firsts = dict({p["id"]: backup[p["from_slot"]] for p in queue[1:]}, ref=ref)
        return queue, skipped, firsts

    def _new_patch(self, pid, data, song, artist, from_slot, origin):
        """A queue patch whose v1 is `data`, the patch as it was."""
        patch = Patch.decode(data, self.model)
        label = "v1 as backed up" if origin == "backup" else "v1 from pedal slot 1"
        return {"id": pid, "name": patch.name, "song": song, "artist": artist, "from_slot": from_slot,
                "origin": origin, "approved": None, "picked": None, "target_slot": None, "saved_slot": None,
                "saved_version": None,
                "clip": None, "start_s": 0.0, "seconds": 0.0, "stomp_effects": [], "stomps": [],
                "versions": [_new_version(1, label, patch, [], "", "app")], "listens": [], "notes": [],
                "decisions": []}

    def _keep_old(self):
        """Move this walk-through into old/<time>/: session.json, versions/, plots/ and its own takes.
        DI clips stay in di/, because every walk-through shares them. The trial's takes stay too."""
        stamp = self._path("old", time.strftime(STAMP))
        old, n = stamp, 1
        while os.path.exists(old):
            n += 1
            old = "%s-%d" % (stamp, n)
        parts = [("session.json",), ("versions",), ("plots",), ("takes", "calibrate")]
        for part in parts + [("takes", p["id"]) for p in self.session["queue"]]:
            if os.path.exists(self._path(*part)):
                os.makedirs(os.path.join(old, *part[:-1]), exist_ok=True)
                shutil.move(self._path(*part), os.path.join(old, *part))

    # --- the rig ---

    def set_rig(self, source="app", **fields):
        """Change the rig: setup, output, input, playback_gain_db and the cable. setup applies first, and
        the rest is checked against the rig as it is after that. The whole body is checked before
        anything changes, so a refused body changes nothing. Only Cameron (source "app") sets the setup
        and the cable. Refused while a job runs."""
        with self._lock:
            self._not_busy()
            rig = self.session["rig"]
            setup, gain, cable = fields.get("setup"), fields.get("playback_gain_db"), fields.get("cable")
            if setup is not None:
                if source == "claude":
                    raise ValueError("Cameron sets the rig setup on the Levels screen")
                if setup not in SETUPS:
                    raise ValueError("the rig setup is swap or split")
            split = (setup or rig["setup"]) == "split"
            if gain is not None:
                if split:
                    raise ValueError(SPLIT_GAIN)
                if not -MAX_GAIN_DB <= gain <= MAX_GAIN_DB:
                    raise ValueError("playback gain is -20 to +20 dB")
            if cable is not None:
                if source == "claude":
                    raise ValueError("Cameron sets the cable with Guitar in or Aux in")
                if split:
                    raise ValueError("the split rig has no cable to move")
                if cable not in CABLES:
                    raise ValueError("the cable is guitar or aux")
            devices = {key: fields[key] for key in ("output", "input") if fields.get(key) is not None}
            for key, name in devices.items():
                if not name.strip():
                    raise ValueError("name the %s device: part of its name is enough" % key)

            if setup is not None and setup != rig["setup"]:
                rig.update(setup=setup, calibrated_at=None, probed_at=None, gain_at=None, offset_db=0.0,
                           checks=[c for c in rig["checks"] if c["kind"] not in ("probe", "calibrate")])
                self._cable = None
                if split and rig["hiz_at"] is not None:
                    rig["playback_gain_db"] = -rig["hiz_gain_db"]
            for key, name in devices.items():
                if name != rig[key]:
                    rig.update({key: name, "calibrated_at": None, "probed_at": None})
            if gain is not None and gain != rig["playback_gain_db"]:
                rig.update(playback_gain_db=float(gain), calibrated_at=None)
            if cable is not None:
                self._cable = cable
            self._changed(None)
        return self.state()

    # --- one patch ---

    def set_patch(self, pid, **fields):
        """Change a patch's settings: song, clip, start_s, seconds, stomp_effects, stomps, target_slot and
        current (true: the patch the screen shows). They apply in that order, and a refused body
        changes nothing. Every effect named must be in v1's chain. Refused while a job runs on this patch."""
        with self._lock:
            p = self._find(pid)
            if self._job and self._job["patch"] == pid:
                raise PedalError(BUSY % self._job["kind"])
            new = copy.deepcopy(p)
            if "song" in fields:
                new["song"] = str(fields["song"] or "")
            if "clip" in fields and fields["clip"] != p["clip"]:
                self._use_clip(new, fields["clip"])
            for key in ("start_s", "seconds"):
                if key in fields:
                    new[key] = _seconds(fields[key])
            if "stomp_effects" in fields:
                chain = self._version_patch(pid, 1).chain
                new["stomp_effects"] = [service.effect_in(chain, e).name for e in fields["stomp_effects"]]
                clip = new["clip"] and self._clip(new["clip"])
                if clip and clip["setup"] == "swap":
                    new["stomps"] = _swap_stomps(clip["marks"], new["stomp_effects"])
            if "stomps" in fields:
                chain = self._version_patch(pid, 1).chain
                new["stomps"] = sorted((_stomp(chain, s) for s in fields["stomps"]), key=lambda s: s["at_s"])
            if fields.get("target_slot") is not None:
                self._check_target(pid, fields["target_slot"])
            if "target_slot" in fields:
                new["target_slot"] = fields["target_slot"]
            p.update(new)
            if fields.get("current"):
                self.session["current"] = pid
            self._changed(pid)
            return self.patch(pid)

    def _use_clip(self, p, name):
        """Give patch p the clip `name` (None for none). Its start and length go back to 0. A split clip's
        marks become its stomps, checked against the chain a split DI plays. A swap clip's marks
        become one stomp per stomp effect, when the patch has stomp effects."""
        clip = None
        if name is not None:
            clip = self._existing_clip(name)
        p.update(clip=name, start_s=0.0, seconds=0.0)
        if clip and clip["setup"] == "split":
            chain = self._version_patch(p["id"], self._split_version(p)).chain
            p["stomps"] = [{"at_s": m["at_s"], "effect": service.effect_in(chain, m["effect"]).name, "on": m["on"]}
                           for m in clip["marks"]]
        elif clip and p["stomp_effects"]:
            p["stomps"] = _swap_stomps(clip["marks"], p["stomp_effects"])

    @staticmethod
    def _split_version(p):
        """The version a split DI plays: the newest, and for ref its approved version."""
        return p["approved"] if p["id"] == "ref" and p["approved"] else p["versions"][-1]["n"]

    def add_note(self, pid, text, kind="note", version=None, source="app"):
        """A note on a patch (LmNote): Claude's proposal, a finding, a question, or a plain note."""
        text = (text or "").strip()
        if not text:
            raise ValueError("a note needs text")
        if kind not in NOTE_KINDS:
            raise ValueError("a note is a proposal, finding, question or note")
        with self._lock:
            p = self._find(pid)
            if version is not None:
                self._version(p, version)
            note = {"at": self._stamp(), "kind": kind, "text": text, "version": version, "source": source}
            p["notes"].append(note)
            self._changed(pid)
            return dict(note)

    def decide(self, pid, decision, version=None, text="", source="app"):
        """Record Cameron's decision on a patch and return the patch. approve and deny take the newest
        measured version when none is named. A deny of the approved version clears it. remove holds
        until a later approve, and is refused while the patch is saved. From Claude, approve and
        remove need Cameron's words in text."""
        if decision not in DECISIONS:
            raise ValueError("a decision is approve, deny, remove or note")
        text = (text or "").strip()
        if decision == "note" and not text:
            raise ValueError("a note needs text")
        if source == "claude" and decision in ("approve", "remove") and not text:
            raise ValueError("quote what Cameron said in text")
        with self._lock:
            p = self._find(pid)
            if decision in ("approve", "deny") and version is None:
                measured = [v["n"] for v in p["versions"] if v["measure"]]
                version = measured[-1] if measured else p["versions"][-1]["n"]
            if version is not None:
                self._version(p, version)
            if decision == "remove" and p["saved_slot"] is not None:
                raise PedalError("%s is saved in slot %d" % (pid, p["saved_slot"]))
            if decision == "approve":
                p["approved"] = version
            elif decision == "deny" and p["approved"] == version:
                p["approved"] = None
            p["decisions"].append({"at": self._stamp(), "decision": decision, "version": version, "text": text,
                                   "source": source})
            self._changed(pid)
            return self.patch(pid)

    def label_version(self, pid, n, **fields):
        """Cameron's label for version n and his pick, so he compares "Softer" and "Bolder" without looking
        anything up. label: 1 to TAG_LENGTH characters, trimmed (kept as `tag`; the version's `label` stays
        its own name), None clears it. A label another version of the patch has moves to n. picked: true
        picks n, false clears the pick when it is n. A field left out keeps its value, and a refused body
        changes nothing. Works while a job runs. NotFound for a patch or version not in the walk-through."""
        tag = fields.get("label")
        if tag is not None:
            tag = _tag(tag)
        picked = fields.get("picked")
        with self._lock:
            try:
                p = self._find(pid)
                v = self._version(p, n)
            except ValueError as err:
                raise NotFound(str(err)) from None
            before = ([x.get("tag") for x in p["versions"]], p["picked"])
            if "label" in fields:
                _put_tag(p, v, tag)
            if picked:
                p["picked"] = n
            elif picked is not None and p["picked"] == n:
                p["picked"] = None
            if ([x.get("tag") for x in p["versions"]], p["picked"]) != before:
                self._changed(pid)
            return self.patch(pid)

    # --- slots and saving ---

    def next_slot(self):
        """The lowest Empty pedal slot from 2 up that no queue patch targets, never the scratch slot.
        None when nothing reports the pedal's names, or no such slot is left."""
        names = self.names() if self.names else {}
        with self._lock:
            targeted = {p["target_slot"] for p in self.session["queue"]}
        return next((n for n in sorted(names) if n >= 2 and n != self.model.scratch and names[n] == "Empty"
                     and n not in targeted), None)

    def slot_for(self, pid, slot=None):
        """The slot a save of pid goes to: `slot`, else its target_slot, else its saved_slot, else 1 for
        ref, else next_slot(). Without `slot`, a patch that is not saved yet keeps the set order: it
        waits until every earlier queue patch is saved or removed."""
        with self._lock:
            p = self._find(pid)
            if slot is not None:
                self._check_slot(pid, slot)
                return slot
            queue = self.session["queue"]
            if p["saved_slot"] is None:
                for earlier in queue[:queue.index(p)]:
                    if earlier["saved_slot"] is None and not _removed(earlier):
                        raise PedalError(ORDER % earlier["id"])
            for own in (p["target_slot"], p["saved_slot"], 1 if pid == "ref" else None):
                if own is not None:
                    return own
            free = self.next_slot()
            if free is None:
                raise PedalError("no Empty slot is left from 2 up: send the slot")
            return free

    def save(self, pid, slot=None, replace=False, check=None):
        """Write pid's approved version into its slot (slot_for) and switch the pedal to it. The version's
        own bytes go in, never the edit buffer, so a replayed stomp is never kept. A slot that holds a
        patch needs replace=True and the slot named; the old patch is kept in <backups>/replaced/. Refused
        while a job runs. check(slot) runs once the slot is known, before the write: the daemon refuses
        a slot that a gig locked for the show holds."""
        with self._lock:
            self._not_busy()
            p = self._find(pid)
            n = p["approved"]
            if n is None:
                raise PedalError("approve a version of %s first" % pid)
            if replace and slot is None:
                raise ValueError("send the slot to replace")
            slot = self.slot_for(pid, slot)
            if check:
                check(slot)
            patch = self._version_patch(pid, n)
            self._saving = "save"       # held from the busy check to the end of the write: no job slips in between
        try:
            written = self._pedal("saving %s v%d to slot %d" % (pid, n, slot),
                                  lambda pedal: _write_and_select(pedal, patch, slot, replace), touches=[slot])
        finally:
            with self._lock:
                self._saving = None
        with self._lock:
            moved = [o for o in self.session["queue"] if o is not p and o["saved_slot"] == slot]
            for other in moved:
                other.update(saved_slot=None, saved_version=None)
            p.update(saved_slot=slot, saved_version=n)
            self._changed(pid, *(o["id"] for o in moved))
            reply = {"saved": written["written"], "slot": slot, "patch": self.patch(pid)}
        if "kept" in written:
            reply["kept"] = written["kept"]
        return reply

    def clear_scratch(self, check=None):
        """Write an Empty patch over the scratch slot, with replace: write_patch keeps the old patch in
        <backups>/replaced/. It is the way out when a job finds a patch g3xn did not put there. Refused while
        a job runs. check(slot) runs before the write: the daemon refuses a slot that a gig locked for the
        show holds. The pedal stays where it was. When it sits on the scratch slot, it hops off for the
        write and back after."""
        with self._lock:
            self._not_busy()
            slot = self.model.scratch
            if check:
                check(slot)
            self._saving = "clear"
        model = self.model

        def clear(pedal):
            here = pedal.current()
            if here == slot:
                pedal.select(slot - 1)
            try:
                return service.write_patch(pedal, Patch.blank("Empty", model), slot, replace=True)
            finally:
                if here == slot:
                    pedal.select(slot)
        try:
            written = self._pedal("clearing the scratch slot %d" % slot, clear, touches=[slot])
        finally:
            with self._lock:
                self._saving = None
        with self._lock:
            taken = "scratch slot %d holds " % slot
            if self._last and (self._last["error"] or "").startswith(taken):
                self._last = None
            rig = self.session["rig"]
            rig["checks"] = [c for c in rig["checks"] if not c["text"].startswith(taken)]
            self._changed(None)
        reply = {"cleared": slot}
        if "kept" in written:
            reply["kept"] = written["kept"]
        return reply

    def _check_slot(self, pid, slot):
        if isinstance(slot, bool) or not isinstance(slot, int) or not 1 <= slot <= self.model.patch_count:
            raise ValueError("a slot is 1 to %d" % self.model.patch_count)
        if slot == self.model.scratch:
            raise ValueError("slot %d is the scratch slot: pick another" % slot)
        if slot == 1 and pid != "ref":
            raise ValueError("slot 1 is for the reference (UTB)")

    def _check_target(self, pid, slot):
        self._check_slot(pid, slot)
        for other in self.session["queue"]:
            if other["id"] != pid and slot in (other["target_slot"], other["saved_slot"]):
                raise ValueError("slot %d is already %s's" % (slot, other["id"]))

    # --- jobs ---

    def probe(self):
        """Check the loop with test chirps (an LmJob; result LmProbe). Swap: through the DI patch, then the
        marker off and on. Split: through the Empty patch, then once more at patch volume 0. A probe whose
        checks all pass lets Record run."""
        with self._lock:
            self._ready()
            self._cable_is("aux")
        return self._start("probe", None, "calibrate", self._loop(), self._probe)

    def hiz(self):
        """Measure the Hi-Z channel's gain on the split rig (an LmJob; result LmHiz), with the aux in the
        Hi-Z channel and the pedal muted. A pass sets the split rig's playback gain to minus that gain."""
        with self._lock:
            self._ready()
            if self.session["rig"]["setup"] != "split":
                raise PedalError(HIZ_SWAP)
        return self._start("hiz", None, "calibrate", self._loop(), self._hiz)

    def tone(self):
        """Play a test tone through the loop and say which half of it is broken (an LmJob; result LmTone).
        Swap: through the DI patch. Split: through the Empty patch at patch volume 100. It needs no cable,
        no probe and no queue, and it changes nothing in the rig."""
        with self._lock:
            self._ready()
        return self._start("tone", None, None, self._loop(), self._tone)

    def calibrate(self, clip=None, start_s=5.0, seconds=15.0, solve=None):
        """Play a DI excerpt through the loop and solve the playback gain or the recorder offset (an LmJob;
        result LmCalibration). clip defaults to the newest clip of the rig's setup; seconds 0 plays to its
        end. solve: "gain" until the playback gain is solved on this rig, then "offset". On the swap rig a
        calibrate solves it. On the split rig a Hi-Z gain or a calibrate with solve gain does: Cameron's way
        (2026-12-03) is a take through the Hi-Z channel, played back through the Empty patch."""
        with self._lock:
            rig = self.session["rig"]
            split = rig["setup"] == "split"
            self._ready()
            self._cable_is("aux")
            level = self._has_level()
            solve = solve or ("offset" if level else "gain")
            if solve not in ("gain", "offset"):
                raise ValueError("solve is gain or offset")
            if solve == "offset" and not level:
                if split:
                    raise PedalError(NO_LEVEL)
                raise ValueError(GAIN_FIRST)
            if clip is None:
                mine = [c["name"] for c in self._clips() if c["setup"] == rig["setup"]]
                if not mine:
                    raise PedalError(NO_CLIP_HERE % rig["setup"])
                clip = mine[-1]
            info = self._playable(clip)
            gain = rig["playback_gain_db"] + info["offset_db"]
        di = self._excerpt(info, _seconds(start_s), _seconds(seconds))
        sent = _gained(di, gain)
        return self._start("calibrate", None, "calibrate", self._loop(),
                           lambda job, loop: self._calibrate(job, loop, info, di, sent, solve))

    def record(self, clip, song="", pid=None, replace=False, min_seconds=20, quiet_seconds=10, max_seconds=240):
        """Record a DI clip (an LmJob; result LmClip). Swap: the guitar in the pedal, through the DI patch,
        with the marker's footswitch logged as marks. Split: the Hi-Z channel, with pid's newest version (for
        ref its approved one) on the scratch slot at patch volume 0, and every footswitch logged with its
        effect. With pid, the clip becomes that patch's DI."""
        with self._lock:
            rig = self.session["rig"]
            split = rig["setup"] == "split"
            self._ready(queue=split)
            if not isinstance(clip, str) or not CLIP_NAME.match(clip):
                raise ValueError(BAD_NAME)
            if not replace and os.path.isfile(self._path("di", clip + ".wav")):
                raise ValueError(NAME_TAKEN % clip)
            if split and pid is None:
                raise ValueError(SPLIT_PATCH)
            self._cable_is("guitar")
            if rig["probed_at"] is None:
                raise PedalError(PROBE_FIRST % ("mute" if split else "marker"))
            # No Hi-Z gain needed on the split rig: a calibrate with solve gain plays a take, so the take comes first.
            p = self._find(pid) if pid else None
            stored = None
            if split:
                stored = self._version_patch(pid, self._split_version(p))
                patch = stored.copy()
                patch.volume = 0
            else:
                patch = self._di_patch()
            song = song or (p["song"] if p else "")
            setup, offset_db = rig["setup"], 0.0 if split or DI_VIA_HIZ else rig["offset_db"]
        gate = audio.TakeGate(min_seconds=min_seconds, quiet_seconds=quiet_seconds, max_seconds=max_seconds)
        return self._start("record", pid, "di", self._loop(),
                           lambda job, loop: self._record(job, loop, gate, clip, pid, patch,
                                                          dict(song=song, setup=setup, offset_db=offset_db), stored))

    def measure(self, pid, version=None, from_version=None, changes=None, volume=None, tone=None, why="",
                start_s=None, seconds=None, source="app", label=None):
        """Play the patch's DI excerpt through a version and measure the take (an LmJob; result LmVersion).
        version: measure that version again. from_version with changes and volume, or tone: a new version,
        kept once its measure is done. With none of them, the newest version, or a new one made from it when
        changes or volume come. start_s and seconds default to the patch's. label: Cameron's label for the
        version measured, as label_version gives it. It lands when the measure ends, unless the version's
        label changed while the measure ran."""
        tag = None if label is None else _tag(label)
        with self._lock:
            self._ready(queue=True)
            p = self._find(pid)
            if sum(x is not None for x in (version, from_version, tone)) > 1:
                raise ValueError(ONE_SOURCE)
            if version is not None and (changes or volume is not None):
                raise ValueError("changes and volume make a new version: send from_version, not version")
            self._cable_is("aux")
            if not self._is_calibrated():
                raise PedalError(NOT_CALIBRATED)
            if p["clip"] is None:
                raise PedalError(NO_DI % pid)
            clip = self._playable(p["clip"])
            n, patch, changed = self._next_version(p, version, from_version, changes, volume, tone)
            tag_was = None if changed is not None else self._version(p, n).get("tag")
            stomps = [dict(s, effect=service.effect_in(patch.chain, s["effect"]).name) for s in p["stomps"]]
            start_s = p["start_s"] if start_s is None else _seconds(start_s)
            seconds = p["seconds"] if seconds is None else _seconds(seconds)
            gain = self.session["rig"]["playback_gain_db"] + clip["offset_db"]
        di = self._excerpt(clip, start_s, seconds)
        sent = _gained(di, gain)
        playing = dict(pid=pid, n=n, patch=patch, changed=changed, why=why, source=source, tag=tag, tag_was=tag_was)
        return self._start("measure", pid, "baseline" if n == 1 else "versions", self._loop(),
                           lambda job, loop: self._measure(job, loop, playing, clip, start_s, di, sent, stomps))

    def listen(self, pid, version=None, seconds=60, quiet_seconds=5):
        """Record Cameron playing live through a version (an LmJob; result LmListen): its levels and
        spectrum, and on read its gap to the reference. version defaults to the newest. Swap rig only,
        with the guitar in."""
        with self._lock:
            self._ready(queue=True)
            p = self._find(pid)
            if seconds > MAX_LISTEN:
                raise ValueError("listen is at most %d s" % MAX_LISTEN)
            if self.session["rig"]["setup"] == "split":
                raise PedalError(LISTEN_SPLIT)
            self._cable_is("guitar")
            n = p["versions"][-1]["n"] if version is None else self._version(p, version)["n"]
            patch = self._version_patch(pid, n)
        gate = audio.TakeGate(min_seconds=0, quiet_seconds=quiet_seconds, max_seconds=seconds)
        return self._start("listen", pid, None, self._loop(),
                           lambda job, loop: self._listen(job, loop, pid, n, patch, gate))

    def record_all(self, seconds=30, lead_seconds=4, only_missing=True, patches=None):
        """Record a DI for every song in one job (an LmJob; result LmRecordAll). It walks the queue in order,
        or `patches` in the order given, and leaves out ref, removed patches (unless named) and, with
        only_missing, every patch whose DI exists. For each song: a lead-in of lead_seconds, then a take
        of `seconds` from the first note, as record() makes one, kept as a clip named from the song and
        given to that patch. record_all_skip() and record_all_redo() steer it. stop() ends it: the songs
        done keep their clips, and the take in progress is dropped."""
        seconds, lead = float(seconds), float(lead_seconds)
        if not 1 <= seconds <= ALL_SECONDS:
            raise ValueError("seconds is 1 to %d" % ALL_SECONDS)
        if not 0 <= lead <= ALL_LEAD:
            raise ValueError("lead_seconds is 0 to %d" % ALL_LEAD)
        with self._lock:
            rig = self.session["rig"]
            split = rig["setup"] == "split"
            self._ready(queue=True)
            self._cable_is("guitar")
            if rig["probed_at"] is None:
                raise PedalError(PROBE_FIRST % ("mute" if split else "marker"))
            if split and rig["hiz_at"] is None:
                raise PedalError(NO_HIZ)
            named = patches is not None
            picked = [self._find(pid) for pid in dict.fromkeys(patches)] if named else self.session["queue"]
            pids = [p["id"] for p in picked if p["id"] != "ref" and (named or not _removed(p))
                    and not (only_missing and self._has_di(p))]
            if not pids:
                raise PedalError(NOTHING_TO_RECORD)
            info = dict(setup=rig["setup"], offset_db=0.0 if split or DI_VIA_HIZ else rig["offset_db"])
            first = dict(self._song_fields(pids, 0), phase="lead", seconds_left=_r1(lead), peak_db=None,
                         too_hot=None, takes=[])
            p = self._find(pids[0])
            first["doing"] = "next: %s, get ready" % _by(p["song"] or p["name"], p["artist"])
        control = {"job": None, "command": None, "poke": threading.Event()}
        return self._start("record_all", pids[0], "di", self._loop(),
                           lambda job, loop: self._record_all(job, loop, control, pids, seconds, lead, info),
                           fields=first, control=control)

    def record_all_skip(self):
        """End Record all's lead-in or take now, keep no clip for that song, and go on to the next. {job}."""
        return self._steer("skip")

    def record_all_redo(self):
        """Record a song again. During a take: that song, from its lead-in. During a lead-in: the song
        before, whose clip is deleted and whose patch gets its DI back as it was. {job}."""
        return self._steer("redo")

    def _steer(self, command):
        with self._lock:
            control, job = self._control, self._job
            if not job or job["kind"] != "record_all" or not control or control["job"] is not job:
                raise PedalError(NOT_ALL)
            target = job["index"]
            if command == "redo" and job["phase"] == "lead":
                target -= 1
                if target < 0:
                    raise PedalError(NO_REDO)
            control["command"] = (command, target)
            control["poke"].set()
            return {"job": copy.deepcopy(job)}

    def stop(self, keep=True):
        """End the running job, and wait up to 5 s for it. A record or listen keeps its take so far when
        keep is true. Record all with keep true ends with its result: the songs done keep their clips,
        and the take in progress is dropped. Every other job, and any job with keep false, ends with the
        error "stopped" and keeps nothing more. {job}: the job still running, else None."""
        with self._lock:
            thread = self._thread if self._job else None
            if thread:
                self._keep = keep
                self._halt.set()
        if thread:
            thread.join(STOP_SECONDS)
        with self._lock:
            return {"job": copy.deepcopy(self._job)}

    def close(self):
        """Stop any job without keeping it, as the daemon shuts down."""
        self.stop(keep=False)

    # --- the jobs' work, on the engine's thread ---

    def _probe(self, job, loop):
        from . import sound
        with self._lock:
            split, loop_db = self.session["rig"]["setup"] == "split", self.session["rig"]["loop_db"]
        self._progress(job, "putting the %s on the scratch slot" % ("Empty patch" if split else "DI patch"))
        self._push(self._empty(100) if split else self._di_patch(), "the patch the probe plays through")
        marker_db = mute_db = None
        try:
            silence = self._silence(job, loop)
            noise_db = _r2(sound.rms_db(silence))
            played = self._chirps(job, loop, noise_db, "through the pedal")
            checks, gain_db, delay_ms = _loop_checks(played)
            clean = [level for level, _ in played if level["snr_db"] >= BACK_DB and not level["clipped"]]
            if clean and split:
                self._progress(job, "playing a chirp at patch volume 0")
                self._push(self._empty(0), "the Empty patch at patch volume 0")
                mute_db = _r2(self._ping(loop, clean[-1]["sent_db"])[0]["gain_db"] - clean[-1]["gain_db"])
            elif clean:
                self._progress(job, "playing a chirp with the marker off, then on")
                gains = []
                for on in (False, True):
                    self._marker(on)
                    gains.append(self._ping(loop, clean[-1]["sent_db"])[0]["gain_db"])
                marker_db = _r2(gains[1] - gains[0])
        finally:
            if split:
                self._push(self._empty(100), "the Empty patch back at patch volume 100", only_on_scratch=True)
            else:
                self._marker(False)
        checks.append(_mute_check(mute_db) if split else _marker_check("probe", marker_db))
        if split and loop_db is not None:
            checks.append(_dial_check("probe", gain_db, loop_db))
        passed = all(c["passed"] for c in checks)
        now = time.time()
        with self._lock:
            self.session["rig"]["probed_at"] = now if passed else None     # a failed probe locks Record again
            self._checked("probe", checks, now)
            self._changed(None)
        return {"delay_ms": delay_ms, "noise_db": noise_db, "hum": sound.tones(silence),
                "levels": [level for level, _ in played], "marker_db": marker_db, "mute_db": mute_db,
                "checks": checks, "passed": passed}

    def _hiz(self, job, loop):
        import numpy as np

        from . import sound
        self._progress(job, "muting the pedal")
        self._push(self._empty(0), "the Empty patch at patch volume 0 for the Hi-Z gain")
        try:
            noise_db = sound.rms_db(self._silence(job, loop))
            played = self._chirps(job, loop, noise_db, "through the Hi-Z channel")
        finally:
            self._push(self._empty(100), "the Empty patch back at patch volume 100", only_on_scratch=True)
        back = [(level, lag) for level, lag in played if level["snr_db"] >= BACK_DB]
        if not back:
            raise ValueError(NOTHING_HIZ)
        gain_db = _r2(np.median([level["gain_db"] for level, _ in back]))
        _gain_in_range(-gain_db, "the Hi-Z channel")
        top = played[-1][0]["snr_db"]
        checks = [_gain_check("hiz", [level["gain_db"] for level, _ in back]),
                  _clip_check("hiz", sum(level["clipped"] for level, _ in played)),
                  _check("hiz", "snr", top > SNR_DB, "the top level plays %.0f dB over the noise" % top,
                         "the top level plays only %.0f dB over the noise: turn the Hi-Z channel up, or find the "
                         "noise" % top)]
        passed = all(c["passed"] for c in checks)
        now = time.time()
        with self._lock:
            rig = self.session["rig"]
            if passed:
                moved = rig["hiz_gain_db"] is not None and abs(gain_db - rig["hiz_gain_db"]) > SAME_DB
                rig.update(hiz_gain_db=gain_db, playback_gain_db=-gain_db, hiz_at=now, gain_at=None, calibrated_at=None,
                           loop_db=None, dial_at=None, probed_at=None)     # the aux moves back: probe again
                if moved:
                    self._flag("split", lambda at: at < now)
            self._checked("hiz", checks, now)
            self._changed(None)
        return {"delay_ms": _r2(np.median([lag for _, lag in back]) / RATE * 1000), "gain_db": gain_db,
                "levels": [level for level, _ in played], "checks": checks, "passed": passed}

    def _tone(self, job, loop):
        """The silence first, for the noise and the 60 Hz hum, then 2 s of 440 Hz at -20 dBFS peak. The return is
        read on its steady part, as the 440 Hz sine in it, so noise and hum barely move it. The verdict names the
        first thing wrong: nothing came back, then too loud (or clipped), then noise. Nothing is stored."""
        from . import sound
        with self._lock:
            split = self.session["rig"]["setup"] == "split"
        self._progress(job, "putting the %s on the scratch slot" % ("Empty patch" if split else "DI patch"))
        self._push(self._empty(100) if split else self._di_patch(), "the patch the test tone plays through")
        silence = self._silence(job, loop)
        self._progress(job, "playing the test tone")
        rec = loop.playrec(_tone(), lead=LEAD, tail=TAIL, stop=self._halt)
        self._halted()
        steady, quiet = rec[int(TONE_FROM * RATE):int(TONE_TO * RATE)], silence[:int((TONE_TO - TONE_FROM) * RATE)]
        back_db, noise_db = _r2(sound.sine_db(steady, TONE_HZ)), _r2(sound.rms_db(silence))
        gain_db, clipped, passed = _r2(back_db - TONE_DB), sound.clipped(rec), False
        if back_db - sound.sine_db(quiet, TONE_HZ) < BACK_DB:
            verdict = TONE_NOTHING
        elif gain_db > LOUD_DB or clipped:
            verdict = TONE_LOUD % gain_db
        elif noise_db > NOISE_DB:
            verdict = TONE_NOISE % noise_db
        else:
            verdict, passed = TONE_WORKS % gain_db, True
        return {"sent_db": TONE_DB, "back_db": back_db, "gain_db": gain_db, "noise_db": noise_db,
                "hum_db": _r2(sound.sine_db(silence, HUM_HZ) - SINE_RMS_DB), "clipped": clipped, "verdict": verdict,
                "passed": passed}

    def _calibrate(self, job, loop, clip, di, sent, solve):
        import numpy as np

        from . import sound
        with self._lock:
            rig = copy.deepcopy(self.session["rig"])
        split, name = rig["setup"] == "split", clip["name"]
        gain, c = rig["playback_gain_db"], clip["offset_db"]
        self._progress(job, "putting the %s on the scratch slot" % ("Empty patch" if split else "DI patch"))
        self._push(self._empty(100) if split else self._di_patch(), "the patch calibrate plays through")
        clipped = 0
        try:
            if solve == "gain":
                rec = self._play(job, loop, sent, "playing %s to solve the gain" % name)[0]
                _whole(loop, "calibrate")
                # Split: the take already carries the Hi-Z boost, so a first pass at the old gain goes through the
                # pedal channel's boost too and can clip. Play it again 12 dB lower, at most three times.
                for _ in range(SPLIT_STEPS if split else 0):
                    if not sound.clipped(rec):
                        break
                    gain -= SPLIT_STEP_DB
                    sent = _gained(di, gain + c)
                    rec = self._play(job, loop, sent, "playing %s %.0f dB lower: it clipped" % (name, SPLIT_STEP_DB))[0]
                    _whole(loop, "calibrate")
                clipped += sound.clipped(rec)
                gain = _r2(gain + c - (sound.rms_db(_line_up(sent, rec)[0]) - sound.rms_db(di)))
                _gain_in_range(gain - clip["offset_db"], "the return")
                c, sent = 0.0, _gained(di, gain)
            half = len(di) / RATE / 2
            rec, landed, _ = self._play(job, loop, sent, "playing %s through the %s" % (
                name, "pedal channel" if split else "DI patch"), [] if split else [(half, 0, True)])
            _whole(loop, "calibrate")
        finally:
            if not split:
                self._marker(False)
        take, lag, _ = _line_up(sent, rec)
        clipped += sound.clipped(rec)
        rel = sound.rms_db(take) - sound.rms_db(di)     # the return against the bare DI
        offset = 0.0 if solve == "gain" else _r2(c - rel)
        after = rel + offset - c                         # the return against the DI on its scale, after the solve
        marker_db = None
        if not split and landed[0] is not None:
            switch, margin = int(landed[0] * RATE), int(MARGIN_SECONDS * RATE)
            halves = [(0, switch - margin), (switch + margin, len(di))]
            first, second = (sound.rms_db(take[a:b]) - sound.rms_db(di[a:b]) for a, b in halves)
            marker_db = _r2(second - first)
        response = sound.response(di, take)
        band = [r for r in response if FLAT_FROM <= r["hz"] <= FLAT_TO]
        middle = float(np.median([r["db"] for r in band])) if band else 0.0
        flat = bool(band) and all(abs(r["db"] - middle) <= FLAT_DB and r["coherence"] > COHERENT for r in band)
        null = _r2(sound.null_db(di, take))
        squash = sound.squash(sent, take)
        checks = [_check("calibrate", "level", abs(after) <= SAME_DB, "the return is %+.2f dB from the DI" % after,
                         "the return is %+.2f dB from the DI: calibrate again" % after),
                  _clip_check("calibrate", clipped),
                  _check("calibrate", "response", flat, "the loop is flat from 80 Hz to 4 kHz",
                         SPLIT_RESPONSE if split else
                         "the loop is not flat from 80 Hz to 4 kHz: check the PC output and the mixer EQ are flat"),
                  _check("calibrate", "null", null < NULL_DB, "the take nulls to %.0f dB against the DI" % null,
                         "the take nulls only to %.0f dB against the DI: something in the loop changes the sound"
                         % null)]
        if not split:
            checks.append(_marker_check("calibrate", marker_db))
        loop_gain = rel - gain - c                       # the return against the sent signal
        if split and rig["loop_db"] is not None and solve == "offset":    # a gain solve sets the level, and loop_db
            checks.append(_dial_check("calibrate", loop_gain, rig["loop_db"]))
        passed = all(ch["passed"] for ch in checks)
        take_path = self._path("takes", "calibrate", time.strftime(STAMP) + ".wav")
        audio.write_wav(take_path, take)
        eq_path = self._path("plots", "calibrate-eq.png")
        base = sound.spectrum(di)
        sound.eq_picture(eq_path, [(base, DI_COLOUR), (_shift(sound.spectrum(take), _power_db(base)), COLOURS[0])])
        if solve == "gain":
            # Keep the DI scale the clips and the stored measures are on: a clip recorded at offset c plays at
            # gain + c, so the solved gain less c is the playback gain, and c is the recorder offset now.
            gain, offset = _r2(gain - clip["offset_db"]), clip["offset_db"]
        result = {"clip": name, "solve": solve, "playback_gain_db": gain, "offset_db": offset,
                  "delay_ms": _r2(lag / RATE * 1000), "baseline_slope": squash["slope"] if squash else None,
                  "null_db": null, "marker_db": marker_db, "response": response, "checks": checks, "passed": passed,
                  "take": take_path, "plots": {"eq": eq_path}}
        now = time.time()
        with self._lock:
            live = self.session["rig"]
            if passed:                   # a failed calibrate keeps the last good numbers, and only its checks
                if solve == "offset" and not split and not DI_VIA_HIZ and abs(offset - live["offset_db"]) > SAME_DB:
                    previous = live["calibrated_at"]
                    self._flag("swap", lambda at: at > previous)
                if split and solve == "gain" and live["gain_at"] is not None \
                        and abs(gain - live["playback_gain_db"]) > SAME_DB:
                    self._flag("split", lambda at: at < now)      # the level moved: every take so far is off it
                live.update(playback_gain_db=gain, offset_db=offset, delay_ms=result["delay_ms"],
                            baseline_slope=result["baseline_slope"], calibrated_at=now)
                if split and solve == "gain":
                    live["gain_at"] = now
                if split and (live["loop_db"] is None or solve == "gain"):
                    live.update(loop_db=_r2(loop_gain), dial_at=now)
            self._checked("calibrate", checks, now)
            self._changed(None)
        return result

    def _record(self, job, loop, gate, name, pid, patch, info, stored=None):
        """stored: the split rig's version as stored, which goes back on the scratch slot at its own volume
        once the take ends, so the pedal never stays muted."""
        self._progress(job, "putting %s on the scratch slot" % patch.name)
        self._push(patch, "%s, to record the DI %s" % (patch.name, name))
        try:
            self._halted()
            marks = _Marks(patch, self.model.scratch, info["setup"] == "split")
            self.gate = gate
            self._take(job, loop, gate, marks)
        finally:
            if stored is not None:
                self._push(stored, "%s at its own volume again" % stored.name, only_on_scratch=True)
        if self._halt.is_set() and not self._keep:
            raise _Stopped()
        return self._keep_take(gate, marks, name, pid, info)

    def _keep_take(self, gate, marks, name, pid, info):
        """Keep the gate's take as the DI clip `name` (an LmClip), cut where the watcher `marks` cut it, with
        its marks; with pid, it becomes that patch's DI. ValueError when nothing was recorded."""
        take, cut, problems = gate.take(), marks.cut, []
        if cut:
            at = max(0.0, (cut[0] - gate.started) / RATE) if gate.started is not None else 0.0
            take = take[:max(0, int(round((at - CUT_SECONDS) * RATE)))]
            said = (LEFT if cut[1] == "left" else CHANGED) % at
        if not len(take):
            if cut:
                raise ValueError(said + ": nothing was recorded")
            if self._halt.is_set():
                raise _Stopped()
            raise ValueError(NOTHING_HEARD)
        numbers = clip_numbers(take)
        if numbers["clipped"]:
            problems.append(DI_CLIPPED % numbers["clipped"])
        if cut:
            problems.append(said + ": the clip ends there")
        if numbers["noise_db"] > NOISE_DB:
            problems.append(DI_NOISE % numbers["noise_db"])
        audio.write_wav(self._path("di", name + ".wav"), take)
        with self._lock:
            self._write_clip(name, dict(numbers, marks=marks.found(gate.started, len(take)), recorded_at=time.time(),
                                        problems=problems, **info))
            if pid:
                self._use_clip(self._find(pid), name)
            self._changed(None, *([pid] if pid else []))
            return self._clip(name)

    def _measure(self, job, loop, playing, clip, start_s, di, sent, stomps):
        from . import sound
        pid, n, patch = playing["pid"], playing["n"], playing["patch"]
        length = len(di) / RATE
        played = [s for s in stomps if start_s < s["at_s"] <= start_s + length]
        label = "v%d" % n
        self._progress(job, "putting %s on the scratch slot" % label)
        self._push(_stomped(patch, stomps, start_s), "%s %s" % (pid, label))
        left = _Left(self.model.scratch, loop)
        try:
            with self._watching(left):
                rec, landed, refused = self._play(
                    job, loop, sent, "playing %s through the pedal" % label,
                    [(s["at_s"] - start_s, service.effect_in(patch.chain, s["effect"]).position, s["on"])
                     for s in played])
                dropped = getattr(loop, "dropped", 0)
            slot, buffer = self._pedal("level match: reading the scratch slot",
                                       lambda pedal: (pedal.current(), pedal.edit_buffer()))
        finally:
            self._push(patch, "%s %s as stored" % (pid, label), only_on_scratch=True)
        take, lag, drift = _line_up(sent, rec)
        with self._lock:
            rig = copy.deepcopy(self.session["rig"])
        offset, c = rig["offset_db"], clip["offset_db"]
        levels = dict(sound.levels(take, offset), **_raw_clipping(rec, lag, len(sent), drift))
        squash = (None if levels["clipped"] else
                  sound.squash(di * 10 ** (c / 20), take * 10 ** (offset / 20), rig["baseline_slope"]))
        metrics = dict(levels, vs_di={"level_db": _r2(sound.rms_db(take) + offset - sound.rms_db(di) - c),
                                      "loudness_lu": _r2(levels["loudness_lufs"] - sound.loudness(di) - c)},
                       squash=squash, delay_ms=_r2(lag / RATE * 1000), drift_ms=_r2(drift / RATE * 1000),
                       null_db=_r2(sound.null_db(di, take)), eq_vs_di=sound.eq_bands(di, take))
        replayed = [dict(s, landed_s=None if at is None else _r2(start_s + at)) for s, at in zip(played, landed)]
        problems = []
        if levels["clipped"]:
            problems.append(TAKE_CLIPPED % levels["clipped"])
        if dropped:
            problems.append(DROPPED % (dropped, "measure"))
        if squash and squash["vs_empty"] > HEAVY_SQUASH:
            problems.append(HEAVY % squash["vs_empty"])
        if rig["baseline_slope"] is None:
            problems.append(NO_BASELINE)
        for s in replayed:
            if s["landed_s"] is not None and s["landed_s"] - s["at_s"] > LATE_SECONDS:
                problems.append(LATE % (s["effect"], "on" if s["on"] else "off", s["landed_s"] - s["at_s"]))
        if slot != self.model.scratch:
            when = left.at if left.at is not None else refused if refused is not None else length
            problems.append(LEFT % (start_s + when))
        elif not same_sound(buffer, _stomped(patch, stomps, start_s + length)):
            problems.append(CHANGED_TAKE)
        if slot == self.model.scratch:
            problems += [MISSED % (s["effect"], "on" if s["on"] else "off", s["at_s"]) for s in replayed
                         if s["landed_s"] is None]
        spectrum = sound.spectrum(take)
        take_path = self._path("takes", pid, "v%d.wav" % n)
        audio.write_wav(take_path, take)
        wave_path = self._path("plots", "%s-v%d-wave.png" % (pid, n))
        sound.wave_picture(wave_path, [(di, DI_COLOUR), (take, COLOURS[0])],
                           [((s["at_s"] if s["landed_s"] is None else s["landed_s"]) - start_s, s["on"])
                            for s in replayed])
        eq_path = self._path("plots", "%s-eq.png" % pid)
        base = sound.spectrum(di)
        with self._lock:
            earlier = [(v["n"], v["measure"]["spectrum"]) for v in self._find(pid)["versions"]
                       if v["measure"] and v["n"] != n]
            curves = self._curves(sorted(earlier + [(n, spectrum)]), base)
        sound.eq_picture(eq_path, [(curve["db"], _colour(curve)) for curve in curves])
        with self._lock:
            p = self._find(pid)
            if playing["changed"] is not None:
                self._write_version(pid, n, patch.encode())
                p["versions"].append(_new_version(n, label, patch, playing["changed"], playing["why"],
                                                  playing["source"]))
            before = [v["measure"] for v in p["versions"] if v["measure"] and v["n"] < n]
            previous = before[-1] if before and self._clip_setup(before[-1]["clip"]) == clip["setup"] else None
            if playing.get("tag") and self._version(p, n).get("tag") == playing.get("tag_was"):
                _put_tag(p, self._version(p, n), playing["tag"])   # a label Cameron changed meanwhile stays
            self._version(p, n)["measure"] = {
                "clip": clip["name"], "start_s": start_s, "seconds": _r2(length), "measured_at": time.time(),
                "take": take_path, "metrics": metrics,
                "deltas": {"vs_previous": delta(metrics, previous["metrics"]) if previous else None},
                "stomps": replayed, "spectrum": spectrum, "plots": {"wave": wave_path, "eq": eq_path},
                "problems": problems}
            self._changed(pid)
            return next(v for v in self.patch(pid)["versions"] if v["n"] == n)

    def _listen(self, job, loop, pid, n, patch, gate):
        from . import sound
        self._progress(job, "putting v%d on the scratch slot" % n)
        self._push(patch, "%s v%d, to listen" % (pid, n))
        self._halted()
        self.gate = gate
        self._take(job, loop, gate)
        if self._halt.is_set() and not self._keep:
            raise _Stopped()
        take = gate.take()
        if not len(take):
            if self._halt.is_set():
                raise _Stopped()
            raise ValueError(NOTHING_HEARD)
        with self._lock:
            offset, k = self.session["rig"]["offset_db"], len(self._find(pid)["listens"]) + 1
        levels = sound.levels(take, offset)
        path = self._path("takes", pid, "listen-%d.wav" % k)
        audio.write_wav(path, take)
        listen = {"n": k, "version": n, "seconds": _r2(len(take) / RATE), "measured_at": time.time(), "take": path,
                  "levels": levels, "spectrum": sound.spectrum(take),
                  "problems": [TAKE_CLIPPED % levels["clipped"]] if levels["clipped"] else []}
        with self._lock:
            self._find(pid)["listens"].append(listen)
            self._changed(pid)
            return self.patch(pid)["listens"][-1]

    def _record_all(self, job, loop, control, pids, seconds, lead, info):
        """Record all's work. rows holds one finished row per song before song k, so a redo in song k's
        lead-in drops rows[-1] and goes back to k - 1. A row this job kept a clip for carries the patch's DI
        fields as they were before it (its `before`), so a redo puts them back."""
        rows, k, stopped = [], 0, False
        while k < len(pids):
            pid = pids[k]
            with self._lock:
                p = self._find(pid)
                song = p["song"] or p["name"]
                patch = self._record_patch(p)
            self._song(job, pids, k, rows, "lead", lead, "next: %s, get ready" % _by(song, p["artist"]))
            self._push(patch, "%s, to record the DI for %s" % (patch.name, song))
            command = self._lead_in(job, control, pids, k, rows, lead, song, p["artist"])
            if command is None and not self._halt.is_set():
                gate = audio.TakeGate(min_seconds=seconds, max_seconds=seconds)
                marks = _Marks(patch, self.model.scratch, info["setup"] == "split")
                self.gate = gate
                self._song(job, pids, k, rows, "recording", seconds, "waiting for you to play")
                self._take(job, loop, gate, marks, cut=control["poke"],
                           fields=lambda: {"seconds_left": _r1(max(0.0, seconds - gate.seconds)),
                                           "progress": round(self._overall(k, gate.seconds / seconds, len(pids)), 2)})
                cut_short = gate.state != "done" and not marks.cut
                command = self._command(control, k)
                if command is None and cut_short and not self._halt.is_set():
                    continue                    # a stale skip or redo ended the take: record the song again
            if self._halt.is_set():
                if not self._keep:
                    raise _Stopped()
                stopped = True
                break
            if command == ("redo", k - 1):
                self._discard(rows.pop())
                k -= 1
                continue
            if command == ("redo", k):
                continue
            if command == ("skip", k):
                rows.append(_row(pid, song, p["artist"], skipped=True, problems=[SKIPPED]))
            else:
                rows.append(self._kept_take(gate, marks, pid, song, p["artist"], info))
            k += 1
        public = [_public(r) for r in rows]
        return {"songs": public, "total": len(pids), "recorded": sum(r["clip"] is not None for r in public),
                "skipped": sum(r["skipped"] for r in public), "too_hot": sum(bool(r["too_hot"]) for r in public),
                "stopped": stopped}

    def _lead_in(self, job, control, pids, k, rows, lead, song, artist):
        """Count down `lead` seconds before song k. The command that ended it early (None: none did)."""
        end = time.monotonic() + lead
        while not self._halt.is_set():
            left = end - time.monotonic()
            if left <= 0:
                return None
            self._progress(job, "next: %s, get ready" % _by(song, artist), self._overall(k, 0.0, len(pids)),
                           fields={"seconds_left": _r1(left)})
            if control["poke"].wait(min(0.1, left)):
                command = self._command(control, k)
                if command:
                    return command
        return None

    def _command(self, control, k):
        """Take the skip or redo waiting for song k, as (command, index). One for another song is stale and
        dropped: it was meant for a song that has moved on."""
        with self._lock:
            command, control["command"] = control["command"], None
            control["poke"].clear()
        if command in (("skip", k), ("redo", k), ("redo", k - 1)):
            return command
        return None

    def _kept_take(self, gate, marks, pid, song, artist, info):
        """Keep song's take as a fresh clip for pid. A take with nothing in it is a row with no clip."""
        with self._lock:
            p = self._find(pid)
            before = {key: copy.deepcopy(p[key]) for key in ("clip", "start_s", "seconds", "stomps")}
            name = self._fresh_clip(song)
        try:
            clip = self._keep_take(gate, marks, name, pid, dict(info, song=song))
        except ValueError as err:
            return _row(pid, song, artist, problems=[str(err)])
        row = _row(pid, song, artist, clip=name, peak_db=clip["peak_db"], too_hot=clip["peak_db"] > notify.HOT_DB,
                   seconds=clip["seconds"], problems=list(clip["problems"]))
        row["before"] = before
        return row

    def _discard(self, row):
        """Undo a finished row for a redo: delete the clip it kept, and give its patch the DI fields it had.
        A WAV that Windows won't delete stays a whole clip, its .json kept: a phone playing that DI holds it
        open, and the redo must go on. The new take then gets the next free clip name."""
        if row["clip"] is None:
            return
        wav = self._path("di", row["clip"] + ".wav")
        try:
            os.remove(wav)
        except FileNotFoundError:
            pass
        except OSError as err:
            log.warning("the redo left the clip %s in place: %s", row["clip"], err)
        if not os.path.exists(wav):
            with contextlib.suppress(FileNotFoundError):
                os.remove(wav[:-4] + ".json")
        with self._lock:
            self._find(row["pid"]).update(row["before"])
            self._changed(None, row["pid"])

    def _song(self, job, pids, k, rows, phase, seconds_left, doing):
        """Record all moves to song k's lead-in or take: the job event goes out at once."""
        last = rows[-1] if rows else None
        with self._lock:
            job.update(self._song_fields(pids, k), patch=pids[k], phase=phase, seconds_left=_r1(seconds_left),
                       peak_db=last["peak_db"] if last else None, too_hot=last["too_hot"] if last else None,
                       takes=[_public(r) for r in rows])
        self._progress(job, doing, self._overall(k, 0.0, len(pids)), force=True)

    def _song_fields(self, pids, k):
        """The job fields that name song k and the one after it. Hold the lock."""
        def about(pid):
            p = self._find(pid)
            return {"pid": pid, "song": p["song"] or p["name"], "artist": p["artist"]}
        now = about(pids[k])
        return dict(now, index=k, total=len(pids), next=about(pids[k + 1]) if k + 1 < len(pids) else None)

    @staticmethod
    def _overall(k, part, total):
        return (k + part) / total

    def _record_patch(self, p):
        """What a DI for p records through: the swap rig's DI patch, or on the split rig p's newest version
        (for ref its approved one) at patch volume 0. Hold the lock."""
        if self.session["rig"]["setup"] != "split":
            return self._di_patch()
        patch = self._version_patch(p["id"], self._split_version(p))
        patch.volume = 0
        return patch

    def _has_di(self, p):
        return bool(p["clip"]) and os.path.isfile(self._path("di", p["clip"] + ".wav"))

    def _fresh_clip(self, song):
        """A clip name from the song, as the Levels screen makes one: lowercase words joined by dashes, then
        -2, -3 and so on while di/ holds that name."""
        plain = unicodedata.normalize("NFKD", song.lower())
        base = re.sub(r"[^a-z0-9]+", "-", plain).lstrip("-")[:56].rstrip("-") or "di"
        name, n = base, 1
        while os.path.isfile(self._path("di", name + ".wav")):
            n += 1
            name = "%s-%d" % (base, n)
        return name

    # --- job plumbing ---

    def _start(self, kind, pid, step, loop, work, fields=None, control=None):
        """Run work(job, loop) as job `kind` on the engine's own thread, and return the LmJob. step: the plan
        step it works on. fields: more job fields from the start, and control: what steers the job (Record
        all's). A second job is refused, and its loop closed."""
        with self._lock:
            if self._job or self._saving:
                loop.close()
                raise PedalError(BUSY % (self._job["kind"] if self._job else self._saving))
            self._jobs += 1
            job = dict({"id": self._jobs, "kind": kind, "patch": pid, "doing": "starting", "progress": None,
                        "started_at": time.time()}, **(fields or {}))
            if control is not None:
                control["job"], self._control = job, control
            self._job, self._step, self._keep, self._halt = job, step, True, threading.Event()
            self._thread = threading.Thread(target=self._run, args=(job, loop, work), name="level match " + kind,
                                            daemon=True)
            self._told = time.time()
            self._emit("job", job=dict(job))
            self._thread.start()
            return dict(job)

    def _run(self, job, loop, work):
        """The job thread: run the work, then always end with job null and done. The done event and
        job()["last"] carry `notice`, the one line that says how it ended (notify.message), and notice()
        gets the same line."""
        result = error = None
        try:
            result = work(job, loop)
        except _Stopped:
            error = "stopped"
        except Exception as err:            # every failure ends the job, in plain words
            error = str(err) or type(err).__name__
        finally:
            loop.close()
        with self._lock:
            if error and error != "stopped" and job["kind"] in RAISED:
                self._raised(job["kind"], error)
            self._job = self._step = None
            if self._control and self._control["job"] is job:
                self._control = None
            about = next(({"name": p["name"], "song": p["song"]} for p in self.session["queue"]
                          if p["id"] == job["patch"]), None)
            self._last = {"job": dict(job, doing="", progress=1), "result": result, "error": error}
            self._last["notice"] = notify.message(self._last, about)
            self._emit("job", job=None)
            self._emit("done", **copy.deepcopy(self._last))
            notice = self._last["notice"]
        if self.notice:
            try:
                self.notice(notice)
            except Exception:               # a notice never breaks the engine
                log.exception("the job notice failed")

    def _progress(self, job, doing, progress=None, fields=None, force=False):
        """Say what the job does now, with any other job fields. job() always reads the latest; the event goes
        out at most twice a second, or at once with force."""
        with self._lock:
            job.update(doing=doing, progress=None if progress is None else round(min(max(progress, 0.0), 1.0), 2))
            job.update(fields or {})
            if self._job is job and (force or time.time() - self._told >= JOB_EVERY):
                self._told = time.time()
                self._emit("job", job=dict(job))

    def _halted(self):
        """End the job here once stop() asked for it."""
        if self._halt.is_set():
            raise _Stopped()

    def _ready(self, queue=False):
        """The first checks of every job, holding the lock: level match can run here, the queue exists when
        the job needs it, and no job runs."""
        problem = self._problem()
        if problem:
            raise ValueError(problem)
        if queue and not self.session["queue"]:
            raise PedalError(NO_QUEUE)
        self._not_busy()

    def _not_busy(self):
        if self._job or self._saving:
            raise PedalError(BUSY % (self._job["kind"] if self._job else self._saving))

    def _cable_is(self, want):
        """The swap rig's cable is `want`. The split rig has no cable to move."""
        if self.session["rig"]["setup"] == "split" or self._cable == want:
            return
        if self._cable is None:
            raise PedalError(SAY_CABLE)
        raise PedalError(GUITAR_IS_IN if self._cable == "guitar" else AUX_IS_IN)

    def _loop(self):
        """A new loop on the rig's devices: ValueError when one is missing. Call it without the lock."""
        with self._lock:
            output, input = self.session["rig"]["output"], self.session["rig"]["input"]
        return self.sound(output, input)

    def _playable(self, name):
        """The LmClip `name`, fit to play: it exists, comes from the rig's setup and did not clip."""
        clip = self._existing_clip(name)
        if clip["setup"] != self.session["rig"]["setup"]:
            raise PedalError(OTHER_RIG % (name, clip["setup"]))
        if clip["clipped"]:
            raise PedalError(CLIPPED_DI % name)
        return clip

    def _excerpt(self, clip, start_s, seconds):
        """The clip's samples from start_s for `seconds` (0: to the end), as float64."""
        x = audio.read_wav(self._path("di", clip["name"] + ".wav")).astype("float64")
        start = int(round(start_s * RATE))
        if start >= len(x):
            raise ValueError("start_s is past the end of %s (%.1f s)" % (clip["name"], len(x) / RATE))
        return x[start:start + int(round(seconds * RATE))] if seconds else x[start:]

    def _next_version(self, p, version, from_version, changes, volume, tone):
        """What a measure plays: (n, patch, changed). An existing version has changed None. A new one is made
        from tone, or from from_version's bytes (default: the newest), then changes and volume apply.
        changed then lists what differs from the version it came from."""
        newest = p["versions"][-1]["n"]
        if version is not None or (from_version is None and tone is None and not changes and volume is None):
            n = newest if version is None else self._version(p, version)["n"]
            return n, self._version_patch(p["id"], n), None
        old = self._version_patch(p["id"], newest if from_version is None else self._version(p, from_version)["n"])
        try:
            patch = old.copy() if tone is None else Patch.from_dict(tone, self.model)
        except KeyError as err:             # an effect the catalog does not have
            raise ValueError(str(err.args[0])) from None
        for change in changes or []:
            _apply(patch, change)
        if volume is not None:
            patch.volume = volume
        problems = patch.problems()
        if problems:
            raise ValueError("; ".join(problems))
        return newest + 1, patch, _changes(old, patch)

    def _push(self, patch, reason, only_on_scratch=False):
        """Put patch on the scratch slot in one pedal job: pedal.push, then a read-back of the edit buffer,
        and the whole patch written when a live edit did not land. only_on_scratch: a reset in finally,
        skipped when the pedal left the scratch slot, because a push there switches slots. heard() then
        learns what plays."""
        def push(pedal):
            if only_on_scratch and pedal.current() != pedal.scratch:
                return False, None
            pedal.push(patch)
            if not same_sound(pedal.edit_buffer(), patch):
                pedal.audition(patch)
            return True, service.live_view(pedal) if self.heard else None
        pushed, view = self._pedal("level match: " + reason, push)
        if pushed and self.heard:
            self.heard(view, "level match: " + reason)

    def _marker(self, on):
        """Switch the swap rig's marker. Off is a reset, skipped when the pedal left the scratch slot."""
        def switch(pedal):
            if on or pedal.current() == pedal.scratch:
                pedal.set_enabled(0, on)
        self._pedal("level match: the marker %s" % ("on" if on else "off"), switch)

    def _di_patch(self):
        """The swap rig's DI patch: an Empty patch named LM DI with the marker at chain position 1, then
        two flat ParaEQs, all off. The three sit on the three footswitches, so a song with three stomps
        logs each one apart: marker k stands for the patch's stomp effect k."""
        patch = Patch.blank(DI_NAME, self.model)
        patch.add(MARKER, enabled=False)
        for name in EXTRA_MARKERS:
            patch.add(name, enabled=False)
        return patch

    def _empty(self, volume):
        """The Empty patch the split rig plays through, at patch volume `volume`."""
        patch = Patch.blank(DI_NAME, self.model)
        patch.volume = volume
        return patch

    @contextlib.contextmanager
    def _watching(self, fn):
        """fn watches the pedal worker's idle passes while the block runs (none: nothing watches)."""
        if fn and self.watch:
            self.watch(fn)
        try:
            yield
        finally:
            if fn and self.unwatch:
                self.unwatch(fn)

    def _silence(self, job, loop):
        """SILENCE_SECONDS recorded with nothing playing: the noise and the hum."""
        import numpy as np
        self._progress(job, "listening to the silence")
        rec = loop.playrec(np.zeros(int(SILENCE_SECONDS * RATE)), lead=0, tail=0, stop=self._halt)
        self._halted()
        return rec

    def _ping(self, loop, level_db):
        """Play one chirp at level_db and read its return: (level, lag in samples). level holds sent_db,
        back_db (the return's peak), gain_db (its least-squares gain against the chirp), echo_db and
        clipped."""
        import numpy as np

        from . import sound
        chirp = _chirp(level_db)
        rec = loop.playrec(chirp, lead=LEAD, tail=CHIRP_TAIL, stop=self._halt)
        self._halted()
        lead = int(LEAD * RATE)
        lag = sound.align(np.concatenate([np.zeros(lead), chirp]), rec)
        back = np.asarray(rec[lead + lag:lead + lag + len(chirp)], "float64")
        gain = float(np.dot(back, chirp[:len(back)]) / np.dot(chirp, chirp))
        return {"sent_db": float(level_db), "back_db": _r2(sound.db(np.max(np.abs(back)))),
                "gain_db": _r2(sound.db(abs(gain))), "echo_db": sound.echo_db(chirp, rec),
                "clipped": sound.clipped(rec)}, lag

    def _chirps(self, job, loop, noise_db, where):
        """Play the chirp levels from the lowest up, and stop after a return peaks over CHIRP_TOP_DB.
        [(level, lag)] for each level played, each level with its snr_db over noise_db."""
        played = []
        for k, level_db in enumerate(CHIRP_LEVELS):
            self._progress(job, "playing test chirps " + where, k / len(CHIRP_LEVELS))
            level, lag = self._ping(loop, level_db)
            level["snr_db"] = _r2(level["back_db"] - noise_db)
            played.append((level, lag))
            if level["back_db"] > CHIRP_TOP_DB:
                break
        return played

    def _play(self, job, loop, sent, doing, stomps=()):
        """Play sent between LEAD s and TAIL s of silence, and record the return. A stomp thread follows the
        play position: each stomp (seconds into sent, chain position, on) goes to the pedal worker
        EARLY_SECONDS before it is due. When the pedal refuses one (it left the scratch slot), that stomp and
        every later one are skipped. (recording, landed, refused): when each stomp's job returned, in seconds
        into sent (None when skipped), and when the first refused one was due (None when none was)."""
        landed, refused = [None] * len(stomps), []
        done = threading.Event()
        total = LEAD + len(sent) / RATE + TAIL

        def stomper():
            k = 0
            while not done.wait(0.005):
                at = loop.position()
                if at is None:
                    continue
                self._progress(job, doing, at / total)
                while k < len(stomps) and not refused and at - LEAD >= stomps[k][0] - EARLY_SECONDS:
                    due, position, on = stomps[k]
                    try:
                        self._pedal("level match: a stomp",
                                    lambda pedal, position=position, on=on: pedal.set_enabled(position, on))
                    except Exception:          # off the scratch slot, a missed reply, a stall: never kill the thread
                        refused.append(due)
                        break
                    landed[k] = (loop.position() or at) - LEAD
                    k += 1

        thread = threading.Thread(target=stomper, name="level match stomps", daemon=True)
        thread.start()
        try:
            rec = loop.playrec(sent, lead=LEAD, tail=TAIL, stop=self._halt)
        finally:
            done.set()
            thread.join()
        self._halted()
        return rec, landed, refused[0] if refused else None

    def _take(self, job, loop, gate, marks=None, cut=None, fields=None):
        """Record through the gate until it closes, stop() is pressed, the record watcher `marks` cuts the
        take, or the event `cut` is set. Emits a level event 4 times a second from the last 250 ms of raw
        input. fields: () -> more job fields to say with each block's progress."""
        import numpy as np

        from . import sound
        recent = collections.deque(maxlen=round(LEVEL_EVERY * RATE / audio.BLOCK))
        told = [0.0]

        def on_block(block, stamp):
            if marks:
                marks.stamp(stamp, gate.fed + len(block))
            state = gate.feed(block)
            recent.append(block)
            if stamp - told[0] >= LEVEL_EVERY:
                told[0] = stamp
                x = np.concatenate(recent)
                self._emit("level", db=_r2(sound.rms_db(x)), peak_db=_r2(sound.db(np.max(np.abs(x)))),
                           recording=state == "recording", seconds=_r2(gate.seconds),
                           marks=marks.found(gate.started) if marks else [])
            more = fields() if fields else None
            if state == "recording":
                self._progress(job, "recording", gate.seconds * RATE / gate.max, more)
            else:
                self._progress(job, "waiting for you to play", None, more)
            return state != "done" and not (marks and marks.cut) and not (cut and cut.is_set())
        with self._watching(marks):
            loop.record(on_block, stop=self._halt)

    def _checked(self, kind, checks, now):
        """Keep a job's checks in rig.checks in place of the last ones of their kind. A dial check among them
        sets rig.dial_at when it passed, and calls _dial_failed() when it did not. Hold the lock."""
        rig = self.session["rig"]
        rig["checks"] = [c for c in rig["checks"] if c["kind"] != kind] + checks
        for c in checks:
            if c["name"] == "dial" and c["passed"]:
                rig["dial_at"] = now
            elif c["name"] == "dial":
                self._dial_failed()

    def _raised(self, kind, error):
        """A probe, Hi-Z gain or calibrate that ended with an error: its checks become one failed check that
        says why, so the rig bar never shows an older pass. A probe that did not pass clears probed_at, so
        Record waits for a probe that passes. Hold the lock."""
        self._checked(kind, [_check(kind, RAISED[kind], False, "", error)], time.time())
        if kind == "probe":
            self.session["rig"]["probed_at"] = None
        self._changed(None)

    def _dial_failed(self):
        """A failed dial check: Measure waits for a passed calibrate, Record for a passed probe, and every
        split clip recorded since the last passed dial check gets the unknown dial problem. Hold the lock."""
        rig = self.session["rig"]
        since = rig["dial_at"]
        rig.update(calibrated_at=None, probed_at=None)
        self._flag("split", lambda at: at > since)

    def _flag(self, setup, when):
        """Give each clip of `setup` whose recorded_at passes when() the unknown dial problem. Hold the lock."""
        for clip in self._clips():
            if clip["setup"] == setup and when(clip["recorded_at"]) and UNKNOWN_DIAL not in clip["problems"]:
                self._update_clip(clip["name"], problems=clip["problems"] + [UNKNOWN_DIAL])

    def _update_clip(self, name, **fields):
        """Change fields in a clip's .json."""
        info = {k: v for k, v in self._clip(name).items() if k != "name"}
        self._write_clip(name, dict(info, **fields))

    def _write_clip(self, name, info):
        with open(self._path("di", name + ".json"), "w", encoding="utf-8") as f:
            json.dump(info, f, indent=1)

    def _curves(self, versions, base):
        """LmSpectrum curves: the DI (its spectrum `base`), each (n, spectrum) in versions, then the reference
        when there is one. Each is shifted so its total power equals the DI's. Hold the lock."""
        curves = [("DI", None, base)] + [("v%d" % n, n, values) for n, values in versions]
        ref = self._reference_measure()
        if ref is not None:
            curves.append(("Reference", self._find("ref")["approved"], ref["spectrum"]))
        total = _power_db(base)
        return [{"label": label, "version": n, "db": _shift(values, total)} for label, n, values in curves]

    # --- worked out on read ---

    def _summary(self, p):
        """LmPatchSummary: the stored patch with its plan steps, status and loudness gap worked out."""
        steps = self._steps(p)
        measured = [v for v in p["versions"] if v["measure"]]
        ref = self._reference_measure()
        gap = (self._against(measured[-1]["measure"], measured[-1]["tone"]["volume"], ref)["metrics"]["vs_reference_lu"]
               if measured else None)
        return {"id": p["id"], "name": p["name"], "song": p["song"], "artist": p["artist"],
                "from_slot": p["from_slot"], "origin": p["origin"], "status": _status(p, steps), "steps": steps,
                "version_count": len(p["versions"]), "approved": p["approved"], "target_slot": p["target_slot"],
                "saved_slot": p["saved_slot"], "saved_version": p["saved_version"], "loudness_gap_lu": gap}

    def _steps(self, p):
        """The seven plan steps. A step is doing while a job works on it, else done when its data says so,
        else skipped when it cannot apply, else todo. probe, hiz and calibrate work on every patch's
        calibrate step."""
        removed = _removed(p)
        measured = {v["n"] for v in p["versions"] if v["measure"]}
        doing = self._step if self._job and (self._step == "calibrate" or self._job["patch"] == p["id"]) else None
        done = {"di": bool(p["clip"]) and os.path.isfile(self._path("di", p["clip"] + ".wav")),
                "calibrate": self._is_calibrated(), "baseline": 1 in measured,
                "propose": any(n["kind"] == "proposal" for n in p["notes"]),
                "versions": any(n >= 2 for n in measured), "approve": p["approved"] is not None or removed,
                "save": p["approved"] is not None and p["saved_version"] == p["approved"]}
        skipped = {"di": removed, "calibrate": False, "baseline": removed, "propose": p["id"] == "ref" or removed,
                   "versions": p["id"] == "ref" or p["approved"] == 1 or removed, "approve": False, "save": removed}
        return [{"key": key, "label": label,
                 "status": "doing" if key == doing else "done" if done[key] else "skipped" if skipped[key] else "todo"}
                for key, label in STEPS]

    def _is_calibrated(self):
        """The calibrate step is done: rig.calibrated_at is set, every calibrate check passed, and the
        playback gain is solved on this rig (_has_level)."""
        rig = self.session["rig"]
        return (rig["calibrated_at"] is not None and self._has_level()
                and all(c["passed"] for c in rig["checks"] if c["kind"] == "calibrate"))

    def _has_level(self):
        """The playback gain is solved on this rig. Swap: a calibrate passed (calibrated_at). Split: a Hi-Z gain
        (hiz_at) or a calibrate with solve gain (gain_at) passed. Either one sets the split playback level."""
        rig = self.session["rig"]
        if rig["setup"] == "split":
            return rig["hiz_at"] is not None or rig["gain_at"] is not None
        return rig["calibrated_at"] is not None

    def _reference_measure(self):
        """The measure of ref's approved version, while its clip is from the rig's setup. Else None."""
        ref = next((p for p in self.session["queue"] if p["id"] == "ref"), None)
        if ref is None or ref["approved"] is None:
            return None
        measure = self._version(ref, ref["approved"])["measure"]
        if measure is None or self._clip_setup(measure["clip"]) != self.session["rig"]["setup"]:
            return None
        return measure

    def _reference(self):
        """LmReference, or None."""
        m = self._reference_measure()
        if m is None:
            return None
        return {"patch": "ref", "version": self._find("ref")["approved"], "clip": m["clip"],
                "loudness_lufs": m["metrics"]["loudness_lufs"], "vu_db": m["metrics"]["vu_db"],
                "measured_at": m["measured_at"]}

    def _against(self, measure, volume, ref):
        """A stored measure with the numbers against the reference (`ref`, its measure) filled in:
        metrics.vs_reference_lu, deltas.vs_reference and problem 3. A measure whose clip is from the
        other rig reads on another scale, so it has none."""
        m = copy.deepcopy(measure)
        same = ref is not None and self._clip_setup(m["clip"]) == self.session["rig"]["setup"]
        gap = _r2(m["metrics"]["loudness_lufs"] - ref["metrics"]["loudness_lufs"]) if same else None
        m["metrics"]["vs_reference_lu"] = gap
        m["deltas"]["vs_reference"] = delta(m["metrics"], ref["metrics"]) if same else None
        if gap is not None and volume >= MAX_VOLUME and gap < QUIET_LU:
            m["problems"].append(OUT_OF_VOLUME % -gap)
        return m

    def _listen_gap(self, listen, ref):
        """A listen against the reference. Listens run on the swap rig only."""
        if ref is None or self.session["rig"]["setup"] != "swap":
            return None
        return _r2(listen["levels"]["loudness_lufs"] - ref["metrics"]["loudness_lufs"])

    def _problem(self):
        """Why level match cannot run here, or "" when it can."""
        if self.model.key != "g3xn":
            return "level match is for the G3Xn for now"
        if self.sound is None:
            return NO_SOUND + "this virtual pedal has no sound"
        try:
            import numpy  # noqa: F401
        except ImportError:
            return NO_SOUND + audio.NEEDS
        return ""

    # --- DI clips ---

    def _clips(self):
        """Every DI clip in di/ (LmClip), oldest first."""
        folder = self._path("di")
        names = sorted(f[:-4] for f in os.listdir(folder) if f.endswith(".wav")) if os.path.isdir(folder) else []
        return sorted(filter(None, map(self._clip, names)), key=lambda c: c["recorded_at"])

    def _clip(self, name):
        """The LmClip of di/<name>.wav, or None when there is no such clip. A WAV without a .json, or with
        one that does not load, gets its numbers worked out and kept in a new .json, as a swap clip at
        offset 0."""
        wav = self._path("di", name + ".wav")
        if not CLIP_NAME.match(name) or not os.path.isfile(wav):
            return None
        try:
            with open(wav[:-4] + ".json", encoding="utf-8") as f:
                info = json.load(f)
        except (FileNotFoundError, ValueError):
            info = _describe(wav)
        if info is None:
            return None
        return dict(info, name=name, setup=info.get("setup") or "swap", offset_db=info.get("offset_db") or 0.0)

    def _existing_clip(self, name):
        """The LmClip `name`: ValueError when di/ has no such clip."""
        clip = self._clip(name)
        if clip is None:
            raise ValueError("there's no DI called %r" % name)
        return clip

    def _clip_setup(self, name):
        clip = self._clip(name)
        return clip["setup"] if clip else "swap"

    # --- plumbing ---

    def _find(self, pid):
        for p in self.session["queue"]:
            if p["id"] == pid:
                return p
        raise ValueError("no patch %r in the walk-through" % pid)

    @staticmethod
    def _version(p, n):
        for v in p["versions"]:
            if v["n"] == n:
                return v
        raise ValueError("%s has no version %d" % (p["id"], n))

    def _version_patch(self, pid, n):
        """Version n of a patch, from its .zptc bytes."""
        with open(self._path("versions", pid, "v%d.zptc" % n), "rb") as f:
            return Patch.decode(f.read(), self.model)

    def _write_version(self, pid, n, data):
        os.makedirs(self._path("versions", pid), exist_ok=True)
        with open(self._path("versions", pid, "v%d.zptc" % n), "wb") as f:
            f.write(data)

    def _pedal(self, label, fn, touches=()):
        """Run fn(pedal) as one short pedal job and wait for it. Never call it holding the lock. A job that does not
        end within PEDAL_SECONDS ends in a PedalError. A job still queued then is cancelled, so it never runs late.
        A job the worker already started runs to its end, and its answer is dropped."""
        import concurrent.futures
        future = self.submit(label, fn, touches)
        try:
            return future.result(timeout=PEDAL_SECONDS)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise PedalError("the pedal did not finish %s within %g s" % (label, PEDAL_SECONDS)) from None
        except ScratchTaken as err:                   # a leftover patch: say the screen's way out, not the CLI's
            raise PedalError(SCRATCH_TAKEN % (err.slot, err.name)) from None

    def _stamp(self):
        """The time now, always later than the last stamp, so a decision never shares `now` with a read."""
        with self._lock:
            self._stamped = max(time.time(), self._stamped + 0.001)
            return self._stamped

    def _changed(self, *pids):
        """Keep the session, then tell the clients. Patch None: the rig, cable, queue, clips or reference."""
        self._save()
        for pid in pids:
            self._emit("changed", patch=pid)

    def _emit(self, kind, **fields):
        self.emit(dict({"type": "levelmatch", "kind": kind}, **fields))

    def _load(self):
        """The session in session.json, or a fresh one. A file that does not load or does not hold a session is
        moved aside to session.json.bad-<time>, so one damaged file never stops the daemon from starting."""
        path = self._path("session.json")
        try:
            with open(path, encoding="utf-8") as f:
                session = json.load(f)
            if not isinstance(session, dict) or not isinstance(session.get("queue", []), list):
                raise ValueError("not a session")
            session["rig"] = dict(fresh_rig(), **session.get("rig", {}))
        except FileNotFoundError:
            session = {"rig": fresh_rig()}
        except (OSError, ValueError, TypeError):
            with contextlib.suppress(OSError):
                os.replace(path, "%s.bad-%s" % (path, time.strftime(STAMP)))
            session = {"rig": fresh_rig()}
        for key, empty in (("source", None), ("queue", []), ("current", None)):
            session.setdefault(key, empty)
        for p in session["queue"]:                  # a session from before labels: no label and no pick
            if isinstance(p, dict):
                p.setdefault("picked", None)
                for v in p.get("versions", []):
                    if isinstance(v, dict):
                        v.setdefault("tag", None)
        return session

    def _save(self):
        """Write session.json through a temporary file, so a crash never leaves half of one."""
        os.makedirs(self.folder, exist_ok=True)
        path = self._path("session.json")
        tmp = "%s.%d.tmp" % (path, threading.get_ident())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.session, f, indent=1)
        os.replace(tmp, path)

    def _path(self, *parts):
        return os.path.join(self.folder, *parts)


# --- helpers ---

def clip_numbers(x):
    """A DI's own numbers, raw dBFS with no offset: seconds, peak_db, loudness_lufs, clipped, and
    noise_db, the 10th percentile of its 50 ms block RMS."""
    import numpy as np

    from . import sound
    levels = sound.levels(x)
    blocks = [sound.rms_db(x[at:at + audio.BLOCK]) for at in range(0, len(x) - audio.BLOCK + 1, audio.BLOCK)]
    noise = max(float(np.percentile(blocks, 10)), sound.SILENT) if blocks else sound.SILENT
    return {"seconds": round(len(x) / audio.RATE, 2), "peak_db": levels["peak_raw_db"],
            "loudness_lufs": levels["loudness_lufs"], "clipped": levels["clipped"], "noise_db": _r2(noise)}


def delta(a, b):
    """LmDelta: metrics a against metrics b."""
    squash = _r2(a["squash"]["vs_empty"] - b["squash"]["vs_empty"]) if a["squash"] and b["squash"] else None
    return {"loudness_lu": _r2(a["loudness_lufs"] - b["loudness_lufs"]), "vu_db": _r2(a["vu_db"] - b["vu_db"]),
            "peak_db": _r2(a["peak_db"] - b["peak_db"]), "crest_db": _r2(a["crest_db"] - b["crest_db"]),
            "squash_vs_empty": squash}


def _describe(wav):
    """Work out a WAV's clip numbers and keep them in its .json. None when numpy or the WAV does not load."""
    try:
        numbers = clip_numbers(audio.read_wav(wav))
    except (ImportError, OSError, ValueError):
        return None
    info = dict(numbers, song="", marks=[], recorded_at=os.path.getmtime(wav), offset_db=0.0, problems=[],
                setup="swap")
    with open(wav[:-4] + ".json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    return info


def _new_version(n, label, patch, changed, why, source):
    """LmVersion for a patch, not measured yet. Its tone is for showing: the .zptc holds the truth."""
    return {"n": n, "label": label, "tag": None, "tone": service.tone(patch), "changed": changed, "why": why,
            "source": source, "made_at": time.time(), "measure": None}


def _tag(text):
    """Cameron's label for a version, trimmed: 1 to TAG_LENGTH characters."""
    text = text.strip() if isinstance(text, str) else ""
    if not 1 <= len(text) <= TAG_LENGTH:
        raise ValueError(BAD_TAG)
    return text


def _put_tag(p, v, tag):
    """Give version v of patch p the label `tag` (None: no label). A label is one version's per patch: the
    version that had it (case ignored) loses it, so a patch keeps one Softer and one Bolder."""
    if tag is not None:
        for other in p["versions"]:
            if other is not v and (other.get("tag") or "").casefold() == tag.casefold():
                other["tag"] = None
    v["tag"] = tag


def _read_backup(folder):
    """{slot: raw bytes} from a backup folder's NNN_NAME.zptc files."""
    if not os.path.isdir(folder):
        raise ValueError("there's no backup folder %r" % folder)
    found = {}
    for name in sorted(os.listdir(folder)):
        m = BACKUP_FILE.match(name)
        if m and int(m.group(1)) not in found:
            with open(os.path.join(folder, name), "rb") as f:
                found[int(m.group(1))] = f.read()
    return found


def _is_empty(data):
    return Patch.decode(data).name == "Empty"


def _has_work(p):
    """Work that a rebuild of the queue would set aside: a version from v2 up, a measure, a label, a pick,
    or a decision (beyond ref's first approve)."""
    return (len(p["versions"]) > 1 or any(v["measure"] or v.get("tag") for v in p["versions"])
            or p.get("picked") is not None or len(p["decisions"]) > (1 if p["id"] == "ref" else 0))


def _removed(p):
    """The newest approve or remove decision is a remove."""
    last = [d["decision"] for d in p["decisions"] if d["decision"] in ("approve", "remove")]
    return bool(last) and last[-1] == "remove"


def _status(p, steps):
    if _removed(p):
        return "removed"
    if steps[-1]["status"] == "done":
        return "saved"
    if p["approved"] is not None:
        return "approved"
    if p["clip"] or any(v["measure"] for v in p["versions"]):
        return "working"
    return "todo"


def _swap_stomps(marks, effects):
    """A swap clip's marks as stomps. A mark from footswitch k switches stomp effect k (none when the
    patch names fewer). A mark from before the three markers switches every stomp effect."""
    out = []
    for m in marks:
        k = m.get("marker")
        for effect in (effects if k is None else effects[k:k + 1]):
            out.append({"at_s": m["at_s"], "effect": effect, "on": m["on"]})
    return out


def _stomp(chain, s):
    """A typed stomp, checked: {at_s, effect, on}, with the effect's name as the chain has it."""
    try:
        at_s, effect, on = float(s["at_s"]), s["effect"], s["on"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("a stomp is {at_s, effect, on}: %r" % (s,)) from None
    if at_s < 0 or not isinstance(on, bool):
        raise ValueError("a stomp is {at_s, effect, on}: %r" % (s,))
    return {"at_s": at_s, "effect": service.effect_in(chain, effect).name, "on": on}


def _seconds(value):
    value = float(value)
    if value < 0:
        raise ValueError("start_s and seconds are 0 or more")
    return value


def _write_and_select(pedal, patch, slot, replace):
    """Write patch into slot and switch to it, as save_to_slot does. A slot cannot be written while
    the pedal sits on it, so the pedal hops to the scratch slot first. It hops only when write_patch
    will not refuse, so a refused save leaves the pedal where it was."""
    if pedal.current() == slot and not patch.problems() and (replace or pedal.read(slot).name == "Empty"):
        pedal.select(pedal.scratch)
    written = service.write_patch(pedal, patch, slot, replace)
    pedal.select(slot)
    return written


def _r2(value):
    return round(float(value), 2)


def _r1(value):
    return round(float(value), 1)


def _by(song, artist):
    """"Sultans of Swing by Dire Straits", or the song alone."""
    return "%s by %s" % (song, artist) if artist else song


def _row(pid, song, artist, clip=None, peak_db=None, too_hot=None, seconds=None, skipped=False, problems=()):
    """One song of Record all (LmRecordAllSong)."""
    return {"pid": pid, "song": song, "artist": artist, "clip": clip, "peak_db": peak_db, "too_hot": too_hot,
            "seconds": seconds, "skipped": skipped, "problems": list(problems)}


def _public(row):
    """A Record all row without what the job keeps for a redo."""
    return {k: copy.deepcopy(v) for k, v in row.items() if k != "before"}


def _check(kind, name, passed, good, bad):
    """LmCheck: `good` says what passed, `bad` what to do when it did not."""
    return {"kind": kind, "name": name, "passed": bool(passed), "text": good if passed else bad}


def _loop_checks(played):
    """The probe's delay, gain, echo and clipping checks, over the chirp levels that came back (BACK_DB over
    the noise). (checks, gain_db, delay_ms): the medians over those levels. ValueError when none came back."""
    import numpy as np
    back = [(level, lag) for level, lag in played if level["snr_db"] >= BACK_DB]
    if not back:
        raise ValueError(NOTHING_BACK)
    delays = [lag / RATE * 1000 for _, lag in back]
    delay = float(np.median(delays))
    moved = max(abs(d - delay) for d in delays)
    echo = max(level["echo_db"] for level, _ in back)
    gains = [level["gain_db"] for level, _ in back]
    checks = [_check("probe", "delay", moved <= SAME_MS, "the delay is %.1f ms on every level" % delay,
                     "the delay moves by %.1f ms between levels: something else plays into the loop" % moved),
              _gain_check("probe", gains),
              _check("probe", "echo", echo <= ECHO_DB, "no echo comes back",
                     "an echo comes back at %.0f dB: turn off anything that plays the PC sound back into the loop"
                     % echo),
              _clip_check("probe", sum(level["clipped"] for level, _ in played))]
    return checks, _r2(np.median(gains)), _r2(delay)


def _gain_check(kind, gains):
    spread = max(gains) - min(gains)
    return _check(kind, "gain", spread <= SAME_DB, "the gain is the same on every level, within %.2f dB" % spread,
                  "the gain moves by %.1f dB between levels: something in the loop squashes or gates the sound"
                  % spread)


def _clip_check(kind, clipped):
    return _check(kind, "clipping", not clipped, "no sample clipped",
                  "%d samples clipped: turn the monitor dial down" % clipped)


def _marker_check(kind, marker_db):
    if marker_db is None:
        return _check(kind, "marker", False, "", "the marker is not checked: no chirp level came back clean, or "
                                                 "the pedal left the scratch slot")
    return _check(kind, "marker", abs(marker_db) <= MARKER_DB, "the marker is silent (%+.2f dB)" % marker_db,
                  "the marker changes the level by %+.2f dB: it is not a silent stomp" % marker_db)


def _mute_check(mute_db):
    if mute_db is None:
        return _check("probe", "mute", False, "", "the mute is not checked: no chirp level came back clean")
    return _check("probe", "mute", mute_db < MUTE_DB, "patch volume 0 mutes the pedal (%.0f dB)" % mute_db,
                  "patch volume 0 leaves the pedal at %.0f dB: it does not mute it" % mute_db)


def _dial_check(kind, loop_db, kept_db):
    """The split rig's dial check: the loop gain now against rig.loop_db."""
    moved = loop_db - kept_db
    return _check(kind, "dial", abs(moved) <= SAME_DB, "the monitor dial is where the playback level left it",
                  DIAL_MOVED % moved)


def _chirp(level_db):
    """The probe's test signal: a CHIRP_SECONDS log sweep from 150 Hz to 5 kHz in a Hann window, peaking at
    level_db dBFS."""
    import numpy as np
    t = np.arange(int(CHIRP_SECONDS * RATE)) / RATE
    rate = np.log(5000 / 150) / t[-1]
    x = np.sin(2 * np.pi * 150 * (np.exp(rate * t) - 1) / rate) * np.hanning(len(t))
    return x / np.max(np.abs(x)) * 10 ** (level_db / 20)


def _tone():
    """The test tone: TONE_SECONDS of TONE_HZ peaking at TONE_DB dBFS, faded in and out over TONE_FADE s."""
    import numpy as np
    n, fade = int(TONE_SECONDS * RATE), int(TONE_FADE * RATE)
    x = np.sin(2 * np.pi * TONE_HZ * np.arange(n) / RATE) * 10 ** (TONE_DB / 20)
    ramp = np.linspace(0.0, 1.0, fade)
    x[:fade] *= ramp
    x[-fade:] *= ramp[::-1]
    return x


def _gained(x, gain_db):
    """x at gain_db more, as it goes out. ValueError when its peak passes audio.HOT."""
    import numpy as np
    y = np.asarray(x, "float64") * 10 ** (gain_db / 20)
    peak = float(np.max(np.abs(y))) if len(y) else 0.0
    if peak > audio.HOT:
        over = int(np.count_nonzero(np.abs(y) > audio.HOT))
        if over > PEAK_CUT_SHARE * len(y):      # more than a few pick attacks: the level is wrong
            raise ValueError(audio.TOO_HOT % (20 * np.log10(peak)))
        y = np.clip(y, -audio.HOT, audio.HOT)   # a hot humbucker's rare pick attacks: cut at HOT,
                                                # which moves the loudness by thousandths of a dB
    return y


def _whole(loop, kind):
    """The take the loop just played and recorded lost no audio: ValueError when the sound devices dropped blocks,
    because a lost block leaves a step in the take that reads as drift."""
    if getattr(loop, "dropped", 0):
        raise ValueError(DROPPED % (loop.dropped, kind))


def _gain_in_range(gain_db, what):
    """A solved playback gain the loop can use: ValueError in plain words when it is past MAX_GAIN_DB either way,
    because a monitor send or channel gain sits far from where the loop needs it."""
    if gain_db > MAX_GAIN_DB:
        raise ValueError(GAIN_RANGE % (what, -gain_db, "up"))
    if gain_db < -MAX_GAIN_DB:
        raise ValueError(GAIN_RANGE % (what, -gain_db, "down"))


def _line_up(sent, rec):
    """The take: rec read at the positions where each sample of sent landed, so the recorder's clock drift is
    taken out to a fraction of a sample. (take, lag, drift): lag is where sent's sample 0 sits after the lead,
    drift how many samples rec runs long over sent, both in samples with their fractions. ValueError when the
    take plays no louder than the noise before it: nothing came back."""
    import numpy as np

    from . import sound
    sent, rec = np.asarray(sent, "float64"), np.asarray(rec, "float64")
    lead, head = int(LEAD * RATE), int(ALIGN_SECONDS * RATE)
    lag = sound.align(np.concatenate([np.zeros(lead), sent[:head]]), rec[:lead + head + int(LEAD * RATE)])
    start = lead + lag
    take = rec[start:start + len(sent)]
    if sound.rms_db(take) < sound.rms_db(rec[:lead]) + TAKE_BACK_DB:
        raise ValueError(NOTHING_BACK)
    # The head's lag is the centre of a peak that drift smears: it belongs to the head's loudness-weighted middle,
    # not to sample 0. Each window's own lag, fitted to a line, gives where sample 0 sits and how fast rec drifts.
    power = np.square(sent[:head])
    centre = float(np.dot(np.arange(len(power)), power) / max(float(np.sum(power)), 1e-30))
    line = sound.clock_line(sent, rec, start + centre, centre)
    if line is None:                    # too few windows matched (a heavy patch): the first and last 3 s only
        drift = sound.drift(sent, rec[start:])
        if abs(drift) > 0.0005 * RATE:
            take = sound.stretch(rec[start:start + len(sent) + int(round(drift))], -drift)[:len(sent)]
        return np.asarray(take, "float64"), lag, drift
    a, b = line
    take = np.interp(a + np.arange(len(sent)) * (1 + b), np.arange(len(rec)), rec, right=0.0)
    return take, a - lead, b * len(sent)


def _raw_clipping(rec, lag, length, drift):
    """{clipped, peak_raw_db} of the recording itself, where the take was cut from it. The take is read between
    samples to take the drift out, and that pulls a peak that only just touches full scale under it."""
    import numpy as np

    from . import sound
    start = max(0, int(np.floor(LEAD * RATE + lag)))
    raw = rec[start:start + length + int(np.ceil(abs(drift))) + 2]
    return {"clipped": sound.clipped(raw), "peak_raw_db": _r2(sound.db(np.max(np.abs(raw)))) if len(raw) else -240.0}


def _stomped(patch, stomps, until):
    """patch with every stomp up to `until` (clip seconds) applied: the state it plays in at that time."""
    p = patch.copy()
    for s in stomps:
        if s["at_s"] <= until:
            service.effect_in(p.chain, s["effect"]).enabled = s["on"]
    return p


def _apply(patch, change):
    """One LmChange on patch, as /api/tweak takes it: {effect, knob, value} or {effect, on}, where effect is
    a name or a 1-based chain number."""
    fx = service.effect_in(patch.chain, change["effect"])
    if "knob" in change:
        if "value" not in change:
            raise ValueError("a knob change needs a value: %r" % (change,))
        try:
            fx[change["knob"]] = int(change["value"])
        except KeyError as err:             # a knob the effect does not have
            raise ValueError(str(err.args[0])) from None
    if "on" in change:
        fx.enabled = bool(change["on"])


def _changes(old, new):
    """What a new version changes, in the pedal's knob names: "Comp ATTCK 1 → 0", "AnalogCho on → off",
    "Patch volume 109 → 104". A knob reads as the pedal's screen shows it when the catalog knows how."""
    lines, before, after = [], old.chain, new.chain
    if [c.name for c in before] != [c.name for c in after]:
        lines.append("chain %s → %s" % (" > ".join(c.name for c in before) or "empty",
                                         " > ".join(c.name for c in after) or "empty"))
    for a, b in zip(before, after):
        if a.name != b.name:
            continue
        if a.enabled != b.enabled:
            lines.append("%s %s → %s" % (b.name, "on" if a.enabled else "off", "on" if b.enabled else "off"))
        for param in b.effect.params if b.effect else []:
            x, y = a.slot.knobs[param.index], b.slot.knobs[param.index]
            if x != y:
                lines.append("%s %s %s → %s" % (b.name, param.name, param.shown(x) or x, param.shown(y) or y))
    if old.volume != new.volume:
        lines.append("Patch volume %d → %d" % (old.volume, new.volume))
    return lines


def _colour(curve):
    """An LmSpectrum curve's colour in the eq plot: the DI grey, the reference gold, each version its own."""
    if curve["label"] == "DI":
        return DI_COLOUR
    if curve["label"] == "Reference":
        return REF_COLOUR
    return COLOURS[(curve["version"] - 1) % len(COLOURS)]


def _power_db(values):
    """A spectrum's total power, in dB."""
    return 10 * math.log10(sum(10 ** (v / 10) for v in values) or 1e-30)


def _shift(values, total_db):
    """A spectrum moved so its total power is total_db."""
    move = total_db - _power_db(values)
    return [_r2(v + move) for v in values]


class _Stopped(Exception):
    """stop() ended the job: it ends with the error "stopped"."""


class _Marks:
    """The record watcher. On each idle pass of the pedal worker (about every 50 ms) it reads the pedal's
    edit echoes, and every POLL_SECONDS the edit buffer. It logs a mark for each footswitch it watches, and
    cuts the take when the pedal leaves the scratch slot or the scratch slot changes, footswitches aside.
    Swap: the marker only. Split: every effect, each mark with its name. A mark sits at the end of the last
    block recorded before the watcher saw the change."""

    def __init__(self, patch, scratch, split):
        self.scratch, self.split = scratch, split
        self.names = {c.position: c.name for c in patch.chain}     # swap: the DI patch's markers
        self.index = {at: k for k, at in enumerate(sorted(self.names))}
        self.on = {at: patch.slots[at].enabled for at in self.names}
        self.marks = []                         # (stream sample, chain position, on)
        self.cut = None                         # (stream sample, "left" or "changed")
        self._base = self._alike(patch)
        self._samples, self._stamps = [], []    # each block's last stream sample, and when it arrived
        self._next = 0.0

    def stamp(self, stamp, sample):
        """A block ending on stream sample `sample` arrived at `stamp` (time.perf_counter())."""
        self._samples.append(sample)
        self._stamps.append(stamp)

    def __call__(self, pedal, events):
        now = time.perf_counter()
        if self.cut:
            return
        for ev in events:
            if ev["type"] == "patch" and ev["slot"] != self.scratch:
                self.cut = (self._sample(now), "left")
                return
            if ev["type"] == "edit" and ev["param"] == P.PARAM_ON_OFF and ev["target"] in self.on:
                self._switch(ev["target"], bool(ev["value"]), now)
        if now < self._next:
            return
        self._next = now + POLL_SECONDS
        buffer = pedal.edit_buffer()
        if not same_sound(self._alike(buffer), self._base):
            self.cut = (self._sample(now), "changed" if pedal.current() == self.scratch else "left")
            return
        for at in self.on:
            self._switch(at, buffer.slots[at].enabled, now)

    def found(self, started, length=None):
        """The marks so far, in clip seconds: from the take's first kept sample `started` (every mark at 0
        while it is None), clamped to 0, and with length (samples) none past the clip's end."""
        out = []
        for sample, at, on in list(self.marks):
            offset = 0 if started is None else max(0, sample - started)
            if length is None or offset <= length:
                out.append(dict({"at_s": _r2(offset / RATE), "on": on}, **({"effect": self.names[at]} if self.split
                                                                            else {"marker": self.index[at]})))
        return out

    def _switch(self, at, on, now):
        if self.on[at] != on:
            self.on[at] = on
            self.marks.append((self._sample(now), at, on))

    def _alike(self, patch):
        """patch with every watched footswitch off, so only the rest of its sound compares."""
        alike = patch.copy()
        for at in self.on:
            alike.slots[at].enabled = False
        return alike

    def _sample(self, now):
        """The last stream sample recorded before `now`."""
        k = bisect.bisect_right(self._stamps, now)
        return self._samples[k - 1] if k else 0


class _Left:
    """The measure watcher: the play position, in seconds into the excerpt, when the pedal first said it
    left the scratch slot."""

    def __init__(self, scratch, loop):
        self.scratch, self.loop, self.at = scratch, loop, None

    def __call__(self, pedal, events):
        if self.at is None and any(ev["type"] == "patch" and ev["slot"] != self.scratch for ev in events):
            position = self.loop.position()
            self.at = None if position is None else max(0.0, position - LEAD)
