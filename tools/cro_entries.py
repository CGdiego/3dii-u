#!/usr/bin/env python3
"""find_entries.py's "saves lr" scan, for a game's CRO modules: functions reached only through pointers, which the console can't compile on
the spot, so a miss there is a crash. Run it in the contained environment with the slots the game was generated for.
RECOMP_CRO_BASE=0x1C000000 cro_entries.py <game dir>. Adds what it finds to the game's functions.txt."""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'third_party', '3dsrecomp'))
from tools.recomp import cro  # noqa: E402

def arm_entries(words, base, relative_slots=None):
    found = set()
    for i, w in enumerate(words):
        if w & 0xFFFF4000 == 0xE92D4000 or w == 0xE52DE004:  # push {..., lr}, str lr, [sp, #-4]!
            found.add(base + i * 4)
            # The frame saves the incoming SP via IP even after a nonreturning call.
            if i and w & 0xFFFF5000 == 0xE92D5000 and words[i - 1] == 0xE1A0C00D:
                found.add(base + (i - 1) * 4)
        elif w & 0xFFFF0000 == 0xE92D0000 and i and words[i - 1] & 0xFFFF8000 == 0xE8BD8000:
            found.add(base + i * 4)
        elif w == 0xE59FC008 and relative_slots and i + 5 < len(words):
            # A relocated indirect-call veneer can be reached without a reference to its text address.
            first, second = base + (i + 4) * 4, base + (i + 5) * 4
            if (first in relative_slots and second in relative_slots
                    and words[i + 1] & 0xFFFF0FFF == 0xE79F000C
                    and ((words[i + 1] >> 12) & 15) < 13
                    and words[i + 2] == 0xE59FC004 and words[i + 3] == 0xE79FF00C):
                found.add(base + i * 4)
    return found


def main(game):
    cs = cro.load(game)
    found = set()
    for m in cs.mods if cs else []:
        relative_slots = set()
        relocations = m.h(0x128)
        for i in range(m.h(0x12C)):
            tag, typ, seg = struct.unpack_from('<IBB', m.d, relocations + 12 * i)
            if typ == 3 and seg < len(m.segs) and m.segs[seg][2] in (2, 3):
                relative_slots.add(m.tag_addr(tag))
        for k, (off, size, typ) in enumerate(m.segs):
            if typ == 0 and size:
                words = struct.unpack_from(f'<{size // 4}I', m.d, off)
                found.update(arm_entries(words, m.seg_addr[k], relative_slots))
    path = os.path.join(game, 'functions.txt')
    known = set()
    if os.path.exists(path):
        with open(path) as f:
            known = {int(line, 16) for line in f if line.strip()}
    with open(path, 'w', newline='\n') as f:
        for a in sorted(known | found):
            f.write(f'0x{a:08x}\n')
    print(f'{len(found)} in {len(cs.mods) if cs else 0} modules, {len(found - known)} new; functions.txt: {len(known | found)} entries')


if __name__ == '__main__':
    main(sys.argv[1])
