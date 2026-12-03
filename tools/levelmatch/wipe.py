"""Wipe every G3Xn slot to the pedal's own Empty patch, then read every slot back.

    wipe.py [backup folder]        (default: the 2026-12-02_194655 backup)

Cameron asked for this on 2026-12-02 after backup 2026-12-02_194655 (checked: 150 slots, all decode).
Only run it right after a fresh backup that check_backup.py passed. Before each write it checks the
slot still holds what the backup says, and stops at the first difference.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))   # repo root
from g3xn.patch import Patch  # noqa: E402
from g3xn.pedal import Pedal  # noqa: E402

BACKUP = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(r"~\g3xn-backups\2026-12-02_194655")

names = {}
for f in glob.glob(os.path.join(BACKUP, "*.zptc")):
    names[int(os.path.basename(f)[:3])] = Patch.decode(open(f, "rb").read()).name.strip()
assert len(names) == 150, len(names)
empty_slot = next(n for n in sorted(names) if names[n] == "Empty")
empty = open(glob.glob(os.path.join(BACKUP, "%03d_*.zptc" % empty_slot))[0], "rb").read()
assert Patch.decode(empty).name.strip() == "Empty" and not Patch.decode(empty).chain

with Pedal(model="g3xn") as p:
    assert p.model.name == "G3Xn", p.model.name
    on = p.current()
    todo = [n for n in range(1, 151) if names[n] != "Empty"]
    if on in todo:                                   # never write the slot the pedal is on
        p.select(empty_slot)
        on = empty_slot
    for i, n in enumerate(todo, 1):
        live = p.read(n).name.strip()
        if live != names[n]:
            raise SystemExit("slot %d holds %r now, the backup says %r: stopping" % (n, live, names[n]))
        p.write(n, empty)                            # write() reads it back and checks the bytes
        print("%3d/%d  slot %3d  %-10s -> Empty" % (i, len(todo), n, names[n]), flush=True)
    left = [(n, p.read(n).name.strip()) for n in range(1, 151)]
    not_empty = [(n, name) for n, name in left if name != "Empty"]
    print("done. slots read back:", len(left), "not Empty:", not_empty, "pedal on slot", p.current())
