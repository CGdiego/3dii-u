#!/usr/bin/env python3
"""Export sampled Wii U fragment-state keys for fallbackgen."""
import argparse
from pathlib import Path
import re
import struct

from analyze_fallback_materials import describe, fnv64


def extract(log):
    states = {}
    for match in re.finditer(rb'\[material-key\] ([0-9a-f]{16}) ([0-9a-f]+)(?=\s|$)', log):
        expected, payload = match.groups()
        key = bytes.fromhex(payload.decode('ascii'))
        if not 4 <= len(key) <= 256 or len(key) % 4 or fnv64(key).encode() != expected:
            raise ValueError(f'Corrupt material record {expected.decode()}')
        if describe(key) is not None:
            states.setdefault(key, None)
    if not states:
        raise ValueError('No complete shaded material records found')
    return b''.join(struct.pack('<I', len(key)) + key for key in states), len(states)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    payload, count = extract(args.log.read_bytes())
    args.output.write_bytes(payload)
    print(f'Exported {count} unique fragment states')
