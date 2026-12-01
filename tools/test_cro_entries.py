"""Indirect ARM function entry discovery in CROs."""
from pathlib import Path
import struct
import tempfile
from unittest.mock import patch

from cro_entries import arm_entries, cro, main
from test_cro_modules import module


base = 0x1c010000
move, push = 0xe1a0c00d, 0xe92d5900
for previous in (0xeaffffc0, 0xeb026ef7, 0x0200045a, 0xe1a00000):
    assert arm_entries([previous, move, push], base) == {base + 4, base + 8}
assert arm_entries([0xeaffffc0, move, 0xe92d4900], base) == {base + 8}
assert arm_entries([0xeaffffc0, 0xe1a0c004, push], base) == {base + 8}
assert arm_entries([move, push], base) == {base, base + 4}
veneer = (0xe59fc008, 0xe79f800c, 0xe59fc004, 0xe79ff00c, 0, 0)
slots = {base + 16, base + 20}
assert arm_entries(veneer, base, slots) == {base}
assert arm_entries(veneer, base, {base + 16}) == set()
assert arm_entries(veneer[:-1], base, slots) == set()
assert arm_entries((veneer[0], 0xe79ff00c, *veneer[2:]), base, slots) == set()

data = bytearray(module('fixture')) + bytes(0x40)
struct.pack_into('<II', data, 0xC8, 0x150, 2)
struct.pack_into('<II', data, 0x128, 0x198, 2)
struct.pack_into('<6I', data, 0x150, 0x180, 24, 0, 0, 32, 3)
struct.pack_into('<6I', data, 0x180, *veneer)
struct.pack_into('<IBBBBI', data, 0x198, 16 << 4, 3, 1, 0, 0, 8)
with tempfile.TemporaryDirectory(prefix='3dii-cro-entry-') as directory:
    entries = Path(directory) / 'functions.txt'
    for relocation_type in (3, 2):
        struct.pack_into('<IBBBBI', data, 0x1A4, 20 << 4, relocation_type, 1, 0, 0, 8)
        modules = cro.CroSet({'fixture.cro': data})
        with patch.object(cro, 'load', return_value=modules):
            main(directory)
        expected = f'0x{modules.mods[0].seg_addr[0]:08x}\n' if relocation_type == 3 else ''
        assert entries.read_text() == expected
        entries.unlink()
print('CRO ARM function entry discovery passed')
