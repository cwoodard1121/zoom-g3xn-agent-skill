"""Put a backed-up patch into an Empty slot and read it back (default: UTB, slot 94 of backup
2026-12-02_194655, into slot 1).

    restore_utb.py [<backup .zptc file> <slot>]

Refuses unless the target slot is Empty. Never writes the slot the pedal is on.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))   # repo root
from g3xn.patch import Patch  # noqa: E402
from g3xn.pedal import Pedal, same_patch_bytes  # noqa: E402

if len(sys.argv) > 2:
    path, slot, want = sys.argv[1], int(sys.argv[2]), None
else:
    path, slot, want = os.path.expanduser(r"~\g3xn-backups\2026-12-02_194655\094_utb.zptc"), 1, "utb"
data = open(path, "rb").read()
patch = Patch.decode(data)
if want:
    assert patch.name.strip() == want, patch.name
with Pedal(model="g3xn") as p:
    assert p.read(slot).name.strip() == "Empty", "slot %d is not Empty" % slot
    if p.current() == slot:
        p.select(slot + 1 if slot < p.patch_count else slot - 1)
    p.write(slot, data)                    # write() reads it back and compares the bytes
    back = p.read_raw(slot)
    print("slot %d:" % slot, Patch.decode(back), "same bytes:", same_patch_bytes(back, data), "pedal on", p.current())
