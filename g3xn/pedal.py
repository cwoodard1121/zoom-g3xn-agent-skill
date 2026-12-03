"""Talk to a Zoom G3n / G3Xn, or a B1X FOUR bass pedal, over USB-MIDI.

    from g3xn import Pedal, Patch

    with Pedal() as pedal:                  # ToneLib / Guitar Lab must be closed
        print(pedal.current())              # 73
        tone = pedal.read(73)               # Patch
        tone.effect("FD TWNR")["Gain"] = 45
        pedal.push(tone)                    # hear it now (on the scratch slot)
        pedal.save_scratch(73)              # keep it

Safety model. These pedals usually run with AUTOSAVE on: any live edit is
written into whatever slot is selected. So:
  * every live edit goes to the scratch slot (default 150), never a real patch;
  * the scratch slot must be Empty the first time it is claimed;
  * a slot cannot be written while the pedal is sitting on it (the pedal's
    edit buffer would overwrite it).

Which pedal: the mode (g3xn.models) says which one to drive. Both pedals
show up as "ZOOM G Series", so open() asks each Zoom port for its patch
storage and takes the one that matches; it refuses, naming the fix, when only
the other pedal is plugged in. The scratch slot and state file are per pedal
(150 on the G3Xn, 50 on the B1X FOUR).
"""
import json
import os
import time

import mido

from . import models
from . import protocol as P
from .patch import Patch

STATE_FILE = os.path.join(os.path.expanduser("~"), ".g3xn", "state.json")


class PedalError(RuntimeError):
    pass


class ScratchTaken(PedalError):
    """The scratch slot holds a patch g3xn did not put there. slot and name say which; the text is the CLI's."""

    def __init__(self, slot, name):
        super().__init__("scratch slot %d holds %r, which g3xn did not put there. Pick an Empty slot with "
                         "--scratch N / Pedal(scratch=N), or clear it first." % (slot, name))
        self.slot, self.name = slot, name


class Pedal:
    def __init__(self, scratch=None, timeout=2.0, device=None, model=None):
        """device: something with connect() -> (inport, outport) to use instead of
        the USB-MIDI ports, e.g. g3xn.sim.VirtualPedal().
        model: the pedal to expect ("g3xn", "b1xfour"; default: the mode's, or the
        virtual pedal's own).
        scratch: the audition slot (default: the model's, 150 or 50)."""
        self.wanted = models.get(model) if model else None
        self.model = None
        self._scratch = scratch
        self.scratch = scratch
        self.timeout = timeout
        self.device = device
        self.state_file = getattr(device, "state_file", None)
        self.inport = self.outport = None
        self._bank, self._note = 0, None      # running state for events()

    # --- connection ---

    def open(self):
        if self.device:
            self.inport, self.outport = self.device.connect()
            self._start()
            # a virtual pedal is the model it was made as, unless one is asked for
            return self._expect(self.wanted or self.model or models.active())
        wanted = self.wanted or models.active()
        ins = sorted(p for p in mido.get_input_names() if p.startswith(P.PORT_PREFIX))
        outs = sorted(p for p in mido.get_output_names() if p.startswith(P.PORT_PREFIX))
        if not ins or not outs:
            raise PedalError("no Zoom pedal found. Is it plugged in over USB, and is ToneLib/Guitar Lab closed?")
        found, busy = [], []
        for i, o in zip(ins, outs):      # both pedals are "ZOOM G Series": ask each which it is
            try:
                self.inport, self.outport = mido.open_input(i), mido.open_output(o)
            except Exception as err:
                self._close_ports()
                busy.append("could not open %s (another program may be using it): %s" % (i, err))
                continue
            try:
                self._start()
            except PedalError:
                self._close_ports()
                continue
            if self.model is wanted:
                return self._expect(wanted)
            found.append(self.model)
            self.close()
        if found:
            self._wrong_pedal(wanted, found[0])
        if busy:
            raise PedalError(busy[0])
        raise PedalError("the Zoom pedal on USB did not answer. Unplug it and plug it back in.")

    def _start(self):
        self._drain()
        self._send(P.msg(P.EDITOR_ON))
        time.sleep(0.05)
        self._drain()
        info = self._request(P.msg(P.PATCH_INFO))
        self.patch_count = info[5] << 7 | info[4]
        self.patch_size = info[7] << 7 | info[6]
        self.bank_size = info[11] << 7 | info[10]
        found = models.detect(self.patch_count, self.patch_size, self.bank_size)
        if found is None and self.patch_count == 150:            # a G3n, or a G3Xn on other firmware
            found = models.MODELS["g3xn"]
        self.model = found
        return self

    def _expect(self, wanted):
        """Refuse a pedal other than the one the mode asks for; then take its scratch slot and state."""
        if self.model is not wanted:
            found = self.model
            self.close()
            self._wrong_pedal(wanted, found)
        if self._scratch is None:
            self.scratch = self.model.scratch
        self.state_file = self.state_file or (STATE_FILE if self.model.key == "g3xn" else self.model.state_file)
        return self

    @staticmethod
    def _wrong_pedal(wanted, found):
        if found is None:
            raise PedalError("the Zoom pedal on USB is not one g3xn knows (it knows the %s)"
                             % " and the ".join(m.name for m in models.MODELS.values()))
        raise PedalError("the pedal on USB is a %s, but g3xn is in %s mode. Switch with `g3xn mode %s`, "
                         "or ask Claude to switch to %s mode." % (found.name, wanted.name, found.key, found.kind))

    def _close_ports(self):
        """Let go of a port without the editor-off message (it never answered, or failed to open)."""
        for port in (self.inport, self.outport):
            if port:
                try:
                    port.close()
                except Exception:
                    pass
        self.inport = self.outport = None

    def close(self):
        if self.outport:
            self._send(P.msg(P.EDITOR_OFF))
            time.sleep(0.05)
            # input first: on Windows, closing the output while the input is
            # open can block forever inside midiOutClose
            self.inport.close()
            self.outport.close()
        self.inport = self.outport = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()

    # --- information ---

    def identity(self):
        r = self._request([0x7E, 0x00, 0x06, 0x01])
        return {"manufacturer": "Zoom", "model": self.model.name if self.model else None, "device_id": r[5],
                "firmware": bytes(r[-4:]).decode("ascii", "replace"),
                "patches": self.patch_count, "patch_size": self.patch_size, "bank_size": self.bank_size}

    def current(self):
        """The patch number (1-based) the pedal is on."""
        self._drain()
        self._send(P.msg(P.CURRENT_PROGRAM))
        bank, deadline = 0, time.time() + self.timeout
        while time.time() < deadline:
            for m in self.inport.iter_pending():
                if m.type == "control_change" and m.control == 32:
                    bank = m.value
                elif m.type == "program_change":
                    return bank * self.bank_size + m.program + 1
            time.sleep(0.003)
        raise PedalError("pedal did not report its current patch")

    def select(self, location):
        """Switch to patch `location` and wait for the pedal to confirm."""
        self._check_location(location)
        bank, index = P.location_to_bank(location, self.bank_size)
        for _ in range(5):
            self.outport.send(mido.Message("control_change", control=0, value=0))
            self.outport.send(mido.Message("control_change", control=32, value=bank))
            self.outport.send(mido.Message("program_change", program=index))
            time.sleep(0.08)
            if self.current() == location:
                return
        raise PedalError("pedal did not switch to patch %d" % location)

    # --- stored patches ---

    def read_raw(self, location):
        self._check_location(location)
        bank, index = P.location_to_bank(location, self.bank_size)
        r = self._request(P.msg(P.PATCH_READ, 0, 0, P.u14(bank), P.u14(index)))
        n = r[11] << 7 | r[10]
        data = P.unpack7(r[12:12 + n + n // 7 + 1])[:n]
        if not P.verify_checksum(data, r[-5:]):
            raise PedalError("checksum mismatch reading patch %d" % location)
        return data

    def read(self, location):
        return Patch.decode(self.read_raw(location), self.model)

    def read_all(self):
        return {n: self.read(n) for n in range(1, self.patch_count + 1)}

    def write(self, location, patch):
        """Store a patch (Patch or raw bytes) into slot `location`."""
        self._check_location(location)
        if isinstance(patch, Patch) and self.model and patch.model is not self.model:
            raise PedalError("that patch is for the %s; this pedal is a %s" % (patch.model.name, self.model.name))
        data = patch.encode() if isinstance(patch, Patch) else bytes(patch)
        if isinstance(patch, Patch) and patch.problems():
            raise PedalError("refusing to write: " + "; ".join(patch.problems()))
        if len(data) != self.patch_size:
            raise PedalError("patch is %d bytes; this pedal stores %d" % (len(data), self.patch_size))
        if self.current() == location:
            raise PedalError("the pedal is on patch %d; select another patch before overwriting it" % location)
        bank, index = P.location_to_bank(location, self.bank_size)
        self._request(P.msg(P.PATCH_WRITE, 0, 0, P.u14(bank), P.u14(index), P.u14(len(data)),
                            P.pack7(data), P.checksum(data)))
        if not same_patch_bytes(self.read_raw(location), data):
            raise PedalError("patch %d did not read back as written" % location)

    def backup(self, folder):
        """Save every slot as NNN_NAME.zptc. Returns the folder path."""
        os.makedirs(folder, exist_ok=True)
        for n in range(1, self.patch_count + 1):
            data = self.read_raw(n)
            name = "".join(c if c.isalnum() or c in " -_" else "_" for c in Patch.decode(data).name) or "blank"
            with open(os.path.join(folder, "%03d_%s.zptc" % (n, name.strip())), "wb") as f:
                f.write(data)
        return folder

    # --- the edit buffer ---

    def edit_buffer(self):
        """The patch as currently loaded (including unsaved live edits)."""
        r = self._request(P.msg(P.EDIT, P.EDIT_READ_BUFFER), expect=P.msg(P.EDIT, P.EDIT_BUFFER_DUMP, 0x01))
        n = r[7] << 7 | r[6]
        data = P.unpack7(r[8:8 + n + n // 7 + 1])[:n]
        if not P.verify_checksum(data, r[-5:]):
            raise PedalError("checksum mismatch reading the edit buffer")
        return Patch.decode(data, self.model)

    # --- auditioning on the scratch slot ---

    def audition(self, patch):
        """Load a patch onto the scratch slot and switch to it, so you hear it now."""
        self._claim_scratch()
        if self.current() == self.scratch:
            self.select(self.scratch - 1 if self.scratch > 1 else self.scratch + 1)
        self._remember_scratch(pending=patch.name)     # ours while the write runs, even if it fails half way
        self.write(self.scratch, patch)
        self._remember_scratch(written=patch.name)
        self.select(self.scratch)

    def push(self, patch):
        """Make the pedal sound like `patch`, as fast as possible.
        If the scratch slot already holds the same chain, only changed knobs,
        on/off states, volume and name are sent as live edits; otherwise the
        whole patch is auditioned."""
        if self.current() != self.scratch:
            return self.audition(patch)
        live = self.edit_buffer()
        if [s.id for s in live.slots] != [s.id for s in patch.slots]:
            return self.audition(patch)
        for pos, (old, new) in enumerate(zip(live.slots, patch.slots)):
            if new.is_empty or new.is_continuation:
                continue
            for k, (a, b) in enumerate(zip(old.knobs, new.knobs)):
                if a != b:
                    self.set_knob(pos, k, b)
            if old.enabled != new.enabled:
                self.set_enabled(pos, new.enabled)
        if live.volume != patch.volume:
            self.set_volume(patch.volume)
        if live.name != patch.name:
            self.set_name(patch.name)
        if self.model and self.model.check_live_edits and not self._landed(patch):
            self.audition(patch)        # an edit did not land: rewrite the slot

    def _landed(self, patch, tries=3, wait=0.1):
        """The live edits are in the edit buffer. The B1X FOUR's buffer can read up to 45 ms behind
        just after a patch change, so a miss is read again before it counts."""
        for n in range(tries):
            if same_sound(self.edit_buffer(), patch):
                return True
            if n < tries - 1:
                time.sleep(wait)
        return False

    def save_scratch(self, location):
        """Store what you are hearing on the scratch slot into a real slot, then
        switch to it. Reads the live edit buffer: autosave can lag behind live edits."""
        if location == self.scratch:
            raise PedalError("that is the scratch slot")
        if self.current() != self.scratch:
            raise PedalError("the pedal is not on the scratch slot; nothing is being auditioned")
        patch = self.edit_buffer()
        patch.size = self.patch_size
        self.write(location, patch)
        self.select(location)

    # --- live edits (scratch slot only) ---

    def set_knob(self, position, knob, value):
        """Knob `knob` (0-based) of the effect at chain position `position` (0..6)."""
        self._live(position, P.PARAM_FIRST_KNOB + knob, value)

    def set_enabled(self, position, on):
        self._live(position, P.PARAM_ON_OFF, int(bool(on)))

    def set_effect(self, position, effect_id):
        """Load an effect into a chain position (it starts with default knobs)."""
        self._live(position, P.PARAM_EFFECT, effect_id)

    def set_volume(self, value):
        self._live(P.TARGET_SETTINGS, P.SETTING_VOLUME, value)

    def set_tempo(self, bpm):
        self._live(P.TARGET_SETTINGS, P.SETTING_TEMPO, bpm)

    def set_name(self, name):
        for i, ch in enumerate(name[:10].ljust(10)):
            self._live(P.TARGET_NAME, i, ord(ch))
        self._remember_scratch(live=name[:10].rstrip())

    def stomp(self, position, on):
        """Turn the effect at chain position `position` on or off in whatever patch is playing,
        the way the pedal's own footswitches do (with autosave on, the slot keeps it). This is
        for a player's footswitch; everything that shapes tones works on the scratch slot."""
        self._live(position, P.PARAM_ON_OFF, int(bool(on)), any_slot=True)

    def _live(self, target, param, value, any_slot=False):
        if not any_slot and self.current() != self.scratch:
            raise PedalError("live edits only run on the scratch slot (%d); audition a patch first" % self.scratch)
        self._send(P.msg(P.EDIT, P.EDIT_PARAM, 0, target, param, P.u35(value)))
        if target == P.TARGET_SETTINGS:
            # settings apply ~0.4 s later; the pedal confirms with 64 03 01 0A <param>
            self._wait(P.msg(P.EDIT, P.EDIT_PARAM, 1, target, param), 1.0)
        else:
            time.sleep(0.015)
        self._drain()

    # --- tuner ---

    def tuner(self, on=True):
        self._send(P.msg(P.EDIT, P.TUNER_ON if on else P.TUNER_OFF))
        time.sleep(0.05)
        self._drain()

    def tuner_readings(self, seconds=5.0):
        """Yield {"note": "E", "cents": int} while the tuner is on.
        Cents is the pedal's raw 0..15 meter value re-centred on 0 (8 = in tune)."""
        note = None
        end = time.time() + seconds
        while time.time() < end:
            for m in self.inport.iter_pending():
                if m.type != "control_change":
                    continue
                if m.control == P.TUNER_NOTE_CC:
                    note = P.tuner_note(m.value)
                elif m.control == P.TUNER_CENTS_CC:
                    yield {"note": note, "meter": m.value - 8}
            time.sleep(0.005)

    # --- what the pedal says on its own ---

    def events(self):
        """Messages the pedal sent unprompted since the last request: patch changes
        made on the pedal, edit echoes, tuner readings. A list of dicts with a "type".
        (Requests drain the input first, so read these between requests.)"""
        out = []
        edit_echo = bytes(P.msg(P.EDIT, P.EDIT_PARAM))       # then 1 for an edit echo, 0 for a setting (a tap tempo)
        held, self._unheard = getattr(self, "_unheard", []), []
        for m in held + list(self.inport.iter_pending()):
            if os.environ.get("G3XN_LOG_MIDI"):                 # finding out what the pedal says, e.g. on a tap
                with open(os.environ["G3XN_LOG_MIDI"], "a") as f:
                    f.write("%.3f %s\n" % (time.time(), m.hex() if m.type == "sysex" else m))
            if m.type == "control_change" and m.control == 32:
                self._bank = m.value
            elif m.type == "program_change":
                out.append({"type": "patch", "slot": self._bank * self.bank_size + m.program + 1})
            elif m.type == "control_change" and m.control == P.TUNER_NOTE_CC:
                self._note = P.tuner_note(m.value)
            elif m.type == "control_change" and m.control == P.TUNER_CENTS_CC:
                out.append({"type": "tuner", "note": self._note, "meter": m.value - 8})
            elif m.type == "sysex" and bytes(m.data).startswith(edit_echo) and len(m.data) >= 13 and m.data[5] in (0, 1):
                d = m.data
                out.append({"type": "edit", "target": d[6], "param": d[7], "value": P.from_u35(d[8:13])})
        return out

    def present(self):
        """Is the pedal still plugged in? (Cheap: lists ports, sends nothing.)"""
        if self.device:
            return True
        return any(p.startswith(P.PORT_PREFIX) for p in mido.get_input_names())

    # --- screen text ---

    def screen(self, position):
        """One display screen (one per chain position): six cells, each
        {"label", "text"}: on/off, effect name, then four knobs as shown."""
        r = self._request(P.msg(P.EDIT, P.EDIT_SCREEN, position, position, 0),
                          expect=P.msg(P.EDIT, P.EDIT_SCREEN_REPLY, position))
        body = r[5:]
        cells = [{"label": "", "text": ""} for _ in range(6)]
        for i in range(0, len(body) - 13, 14):
            param, kind = body[i + 1], body[i + 2]
            text = bytes(body[i + 4:i + 14]).split(b"\x00")[0].decode("ascii", "replace")
            if param < 6:
                cells[param]["text" if kind == 0 else "label"] = text
        return cells

    def display(self):
        """Every effect's knobs as the pedal shows them (e.g. delay time in ms):
        [{"position", "effect", "on", "knobs": {label: text}}]."""
        if self.model and not self.model.has_screen:
            return []                   # this pedal has no screen text
        out = []
        for pos, slot in enumerate(self.edit_buffer().slots):
            if slot.is_empty:
                continue
            cells = self.screen(pos)
            knobs = {c["label"]: c["text"] for c in cells[2:] if c["label"] and c["label"] != "Dummy"}
            if slot.is_continuation and out:
                out[-1]["knobs"].update(knobs)       # second screen of a two-position effect
            else:
                out.append({"position": pos, "effect": cells[1]["text"], "on": slot.enabled, "knobs": knobs})
        return out

    # --- pedal file system (effect .ZD2 files) ---

    def list_files(self):
        names, first = [], True
        while True:
            r = self._request(P.msg(0x60, 0x25 if first else 0x26, 0, 0, _cstr("*")))
            first = False
            if r[4] != 4:
                break
            name = bytes(r[14:]).split(b"\x00")[0].decode("ascii", "replace")
            if not name or name in names:
                break
            names.append(name)
        self._request(P.msg(0x60, 0x27))
        return names

    def read_file(self, name):
        self._request(P.msg(0x60, 0x25, 0, 0, _cstr(name)))
        found = self._request(P.msg(0x60, 0x05, 0))[-5:] == bytes(5)
        self._request(P.msg(0x60, 0x27))
        if not found:
            raise FileNotFoundError(name)
        self._request(P.msg(0x60, 0x20, 0x02, [0] * 9, _cstr(name)))
        data = bytearray()
        while True:
            self._request(P.msg(0x60, 0x05, 0))
            self._request(P.msg(0x60, 0x22, 0x14, 0x2F, 0x60, 0, 0x0C, 0, 0x04, 0, 0, 0))
            r = self._request(P.msg(0x60, 0x05, 0))
            n = r[9] << 7 | r[8]
            if r[4] != 4 or n == 0:
                break
            block = P.unpack7(r[10:10 + n + n // 7 + 1])[:n]
            if not P.verify_checksum(block, r[-5:]):
                raise PedalError("checksum mismatch reading " + name)
            data += block
        self._request(P.msg(0x60, 0x21, 0x40, 0, 0, 0, 0))
        self._request(P.msg(0x60, 0x09))
        return bytes(data)

    # --- plumbing ---

    def _send(self, data):
        self.outport.send(mido.Message("sysex", data=data))

    def _request(self, data, expect=None):
        self._drain()
        self._send(data)
        reply = self._wait(expect, self.timeout)
        if reply is None:
            raise PedalError("no reply to %s" % " ".join("%02X" % b for b in data[3:10]))
        return reply

    def _wait(self, expect, timeout):
        """The next SysEx starting with `expect` (any SysEx if None), or None.
        The pedal also sends late confirmations of earlier edits; those are skipped."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            m = self.inport.poll()
            if m is None:
                time.sleep(0.002)
            elif m.type == "sysex" and (expect is None or bytes(m.data).startswith(bytes(expect))):
                return bytes(m.data)
            else:
                self._keep(m)
        return None

    def _drain(self):
        for m in self.inport.iter_pending():
            self._keep(m)

    def _keep(self, m):
        """Hold on to what the pedal said unasked during a request (a stomp, a tap tempo), for events()."""
        unheard = self.__dict__.setdefault("_unheard", [])
        if len(unheard) < 200:
            unheard.append(m)

    def _check_location(self, location):
        if not isinstance(location, int) or not 1 <= location <= self.patch_count:
            raise PedalError("patch number must be 1..%d" % self.patch_count)

    def _claim_scratch(self):
        """The scratch slot may be overwritten only if it is Empty or still holds
        the last patch g3xn put there (so a tone saved into it by hand is safe). That is the
        name g3xn last wrote, the name it last gave by live edit (autosave keeps it in the
        slot), or the name of a write that failed half way."""
        state = _load_state(self.state_file)
        name = self.read(self.scratch).name
        names = {state.get(key) for key in ("scratch_name", "scratch_live", "scratch_pending")} - {None}
        ours = state.get("scratch") == self.scratch and name in names
        if name != "Empty" and not ours:
            raise ScratchTaken(self.scratch, name)

    def _remember_scratch(self, written=None, live=None, pending=None):
        """Keep the scratch slot's names in the state file. written: the slot now stores this name (the
        live and pending names go). live: a live edit gave the edit buffer this name; with autosave off
        the slot keeps the written one. pending: a write of this name starts."""
        state = _load_state(self.state_file)
        if state.get("scratch") != self.scratch:
            state = {k: v for k, v in state.items() if not k.startswith("scratch_")}
        state["scratch"] = self.scratch
        if written is not None:
            state.update(scratch_name=written)
            state.pop("scratch_live", None)
            state.pop("scratch_pending", None)
        if live is not None:
            state["scratch_live"] = live
        if pending is not None:
            state["scratch_pending"] = pending
        _save_state(self.state_file, state)


def same_patch_bytes(a, b):
    """Two stored patch images hold the same patch. Only the PTCF length counts: past it the
    B1X FOUR keeps leftover bytes in a slot, and the G3Xn's edit buffer holds stale ones."""
    n = int.from_bytes(bytes(b[4:8]), "little") if bytes(b[:4]) == b"PTCF" else len(b)
    return bytes(a[:n]) == bytes(b[:n])


def same_sound(a, b):
    """Two patches play the same: effects, on/off, knobs, volume and name (not the bits the pedal keeps)."""
    def key(p):
        return ([(s.id, s.enabled, s.knobs) for s in p.slots], p.volume, p.name)
    return key(a) == key(b)


def _cstr(s):
    return [ord(c) for c in s] + [0]


def _load_state(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(state, f, indent=1)
