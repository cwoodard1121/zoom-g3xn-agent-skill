"""Check a pedal backup: 150 files, slots 1..150 once each, every file 736 bytes and decodes.

    check_backup.py <backup folder>

Prints the file and slot counts, any missing slot, any bad file, and every non-Empty slot from 76 up.

Prototype from the 2026-12-02 level match trial (docs/research/level-match-trial.md).
The level match engine (issue #9) replaces it.
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))   # repo root
from g3xn.patch import Patch  # noqa: E402

folder = sys.argv[1]
files = sorted(glob.glob(os.path.join(folder, "*.zptc")))
slots = {}
bad = []
for f in files:
    m = re.match(r"^(\d{3})_", os.path.basename(f))
    if not m:
        bad.append(("name", f))
        continue
    data = open(f, "rb").read()
    if len(data) != 736:
        bad.append(("size %d" % len(data), f))
    try:
        p = Patch.decode(data)
    except Exception as err:
        bad.append(("decode: %s" % err, f))
        continue
    slots[int(m.group(1))] = (p.name, p.volume, len(p.chain))

print("files", len(files), "slots", len(slots), "missing", sorted(set(range(1, 151)) - set(slots)))
print("bad", bad)
used = {n: v for n, v in slots.items() if v[0].strip() != "Empty"}
print("non-empty", len(used))
for n, (name, vol, k) in sorted(used.items()):
    if n >= 76:
        print(n, repr(name), "vol", vol, "effects", k)
