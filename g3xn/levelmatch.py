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

numpy and sounddevice load only inside functions, so the daemon loads without the levelmatch extra.
A refusal raises ValueError when the request is wrong (the daemon answers 400), and PedalError when
it cannot be done now (409).
"""
import copy
import json
import os
import re
import shutil
import threading
import time

from . import audio, models, service
from .backups import FILE as BACKUP_FILE, STAMP
from .patch import MAX_VOLUME, Patch
from .pedal import PedalError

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
SPLIT_GAIN = "the split rig takes its playback gain from the Hi-Z channel: measure the Hi-Z gain again"
WORK_IN_IT = "the walk-through already has work in it: send replace=true to start again (the old session is kept)"
ORDER = "save or remove %s first: slots follow the set order (or send slot)"
OUT_OF_VOLUME = ("patch volume is at 120 and it is still %.1f LU quiet: lower the set and raise a level effect "
                 "after the amp")


def fresh_rig():
    """The rig before anything is set or measured."""
    return {"setup": "swap", "output": "BenQ", "input": "Rocksmith", "playback_gain_db": 0.0, "offset_db": 0.0,
            "delay_ms": None, "baseline_slope": None, "calibrated_at": None, "probed_at": None, "hiz_gain_db": None,
            "hiz_at": None, "loop_db": None, "dial_at": None, "checks": []}


class LevelMatch:
    """The walk-through session. Every public method is thread-safe: one lock guards the session,
    and it is never held while the pedal works or sound plays."""

    def __init__(self, folder, model, submit, emit, watch=None, unwatch=None, sound=None, heard=None, names=None):
        """folder: the session folder. model: the pedal's models.Model or key. submit: the pedal worker's
        submit(label, fn, touches). emit: sends one event to every client. watch, unwatch: the worker's
        watcher hooks. sound: (output, input) -> a loop (audio.SoundCard or audio.SimLoop), None for no
        sound. heard: (view, reason) when a job changes what the scratch slot plays. names: () -> the
        name of every pedal slot, {slot: name}."""
        self.folder = os.path.abspath(folder)
        self.model = models.get(model)
        self.submit, self.emit, self.watch, self.unwatch = submit, emit, watch, unwatch
        self.sound, self.heard, self.names = sound, heard, names
        self._lock = threading.RLock()
        self._cable = None              # never kept: the cable can move while the app is closed
        self._job = self._last = None   # the job running now (LmJob), and how the last one ended (LmDone)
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
            return copy.deepcopy(dict(self._summary(p), clip=p["clip"], start_s=p["start_s"], seconds=p["seconds"],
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

    # --- the queue ---

    def build_queue(self, folder, gig=None, reference_from=94, first_own_slot=76, replace=False):
        """Start a walk-through. The queue is ref (UTB, read from pedal slot 1), then the gig's songs in
        set order, then the other non-Empty backup slots from first_own_slot up. folder: the backup
        folder. gig: a saved gig, or None. reference_from: the backup slot UTB came from, left out.
        A walk-through so far is kept in old/<time>/. One with work in it needs replace=True."""
        backup = _read_backup(folder)
        ref = self._pedal("reading slot 1 for the reference", lambda pedal: pedal.read_raw(1))
        with self._lock:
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
                "origin": origin, "approved": None, "target_slot": None, "saved_slot": None, "saved_version": None,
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
        and the cable."""
        with self._lock:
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
                rig.update(setup=setup, calibrated_at=None, probed_at=None, offset_db=0.0)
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
        changes nothing. Every effect named must be in v1's chain."""
        with self._lock:
            p = self._find(pid)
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
            clip = self._clip(name)
            if clip is None:
                raise ValueError("there's no DI called %r" % name)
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

    def save(self, pid, slot=None, replace=False):
        """Write pid's approved version into its slot (slot_for) and switch the pedal to it. The version's
        own bytes go in, never the edit buffer, so a replayed stomp is never kept. A slot that holds a
        patch needs replace=True and the slot named; the old patch is kept in <backups>/replaced/."""
        with self._lock:
            p = self._find(pid)
            n = p["approved"]
            if n is None:
                raise PedalError("approve a version of %s first" % pid)
            if replace and slot is None:
                raise ValueError("send the slot to replace")
            slot = self.slot_for(pid, slot)
            patch = self._version_patch(pid, n)
        written = self._pedal("saving %s v%d to slot %d" % (pid, n, slot),
                              lambda pedal: _write_and_select(pedal, patch, slot, replace), touches=[slot])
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
        """The seven plan steps. A step is done when its data says so, else skipped when it cannot
        apply, else todo."""
        rig, removed = self.session["rig"], _removed(p)
        measured = {v["n"] for v in p["versions"] if v["measure"]}
        calibrated = (rig["calibrated_at"] is not None and (rig["setup"] == "swap" or rig["hiz_at"] is not None)
                      and all(c["passed"] for c in rig["checks"] if c["kind"] == "calibrate"))
        done = {"di": bool(p["clip"]) and os.path.isfile(self._path("di", p["clip"] + ".wav")),
                "calibrate": calibrated, "baseline": 1 in measured,
                "propose": any(n["kind"] == "proposal" for n in p["notes"]),
                "versions": any(n >= 2 for n in measured), "approve": p["approved"] is not None or removed,
                "save": p["approved"] is not None and p["saved_version"] == p["approved"]}
        skipped = {"di": removed, "calibrate": False, "baseline": removed, "propose": p["id"] == "ref" or removed,
                   "versions": p["id"] == "ref" or p["approved"] == 1 or removed, "approve": False, "save": removed}
        return [{"key": key, "label": label, "status": "done" if done[key] else "skipped" if skipped[key] else "todo"}
                for key, label in STEPS]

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
        """Run fn(pedal) as one short pedal job and wait for it. Never call it holding the lock."""
        return self.submit(label, fn, touches).result(timeout=PEDAL_SECONDS)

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
        try:
            with open(self._path("session.json"), encoding="utf-8") as f:
                session = json.load(f)
        except FileNotFoundError:
            session = {}
        session["rig"] = dict(fresh_rig(), **session.get("rig", {}))
        for key, empty in (("source", None), ("queue", []), ("current", None)):
            session.setdefault(key, empty)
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
    return {"n": n, "label": label, "tone": service.tone(patch), "changed": changed, "why": why, "source": source,
            "made_at": time.time(), "measure": None}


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
    """Work that a rebuild of the queue would set aside: a version from v2 up, a measure, or a decision
    (beyond ref's first approve)."""
    return (len(p["versions"]) > 1 or any(v["measure"] for v in p["versions"])
            or len(p["decisions"]) > (1 if p["id"] == "ref" else 0))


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
    """A swap clip's marks as stomps: each mark switches every stomp effect at its time."""
    return [{"at_s": m["at_s"], "effect": effect, "on": m["on"]} for m in marks for effect in effects]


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
