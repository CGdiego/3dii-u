"""The save editor behind the window's Saves tab: a 3DS save the player brought (saves.py) is copied once into the builder's own folder for the
game, and every change is made to that copy, never to the player's Checkpoint or JKSM backup. Before each change the copy is backed up whole,
so any change can be undone. A file can be replaced or taken out; a number at an offset read and written as an 8-, 16- or 32-bit
little-endian value (what a 3DS game stores); its bytes shown a page of hex at a time, and searched for text or bytes."""
import os
import re
import shutil
import time

import saves

PAGE = 512  # bytes of hex the window shows at once
BACKUPS = 20  # kept per game: the oldest go


class EditError(Exception):
    """what to tell the player"""


def working_copy(source, folder):
    """the builder's copy of a save at folder/current, made from source (the player's save folder) if it isn't there yet"""
    current = os.path.join(folder, 'current')
    if not os.path.isdir(current):
        inner = saves.the_save(source)
        files = saves.files_in(inner)
        if not files:
            raise EditError('That folder holds no save files.')
        os.makedirs(folder, exist_ok=True)
        part = current + '.part'
        shutil.rmtree(part, ignore_errors=True)
        for name, _ in files:
            os.makedirs(os.path.dirname(os.path.join(part, name)), exist_ok=True)
            shutil.copyfile(os.path.join(inner, name), os.path.join(part, name))
        os.replace(part, current)
    return current


def inside(folder, name):
    """the path of a file in the save, refusing one that would lead out of it"""
    path = os.path.normpath(os.path.join(folder, name))
    if os.path.commonpath([os.path.abspath(path), os.path.abspath(folder)]) != os.path.abspath(folder):
        raise EditError('That file isn\'t in the save.')
    return path


def back_up(folder):
    """the whole copy kept in folder/../backups/<when>, the oldest beyond BACKUPS dropped; its name"""
    root = os.path.join(os.path.dirname(folder), 'backups')
    os.makedirs(root, exist_ok=True)
    name = time.strftime('%Y-%m-%d %H.%M.%S')
    n, base = 1, name
    while os.path.exists(os.path.join(root, name)):
        n += 1
        name = f'{base} ({n})'
    shutil.copytree(folder, os.path.join(root, name))
    for old in sorted(os.listdir(root))[:-BACKUPS]:
        shutil.rmtree(os.path.join(root, old), ignore_errors=True)
    return name


def backups(folder):
    root = os.path.join(os.path.dirname(folder), 'backups')
    return sorted(os.listdir(root), reverse=True) if os.path.isdir(root) else []


def restore(folder, name):
    """the copy as it was in that backup; what it is now is backed up first"""
    root = os.path.join(os.path.dirname(folder), 'backups')
    src = inside(root, name)
    if not os.path.isdir(src):
        raise EditError('That backup is gone.')
    back_up(folder)
    part = folder + '.part'
    shutil.rmtree(part, ignore_errors=True)
    shutil.copytree(src, part)
    shutil.rmtree(folder)
    os.replace(part, folder)


def read(folder, name):
    with open(inside(folder, name), 'rb') as f:
        return f.read()


def write(folder, name, data):
    """a file's new bytes, after a backup of the whole save; the file keeps its size unless it is replaced whole"""
    back_up(folder)
    path = inside(folder, name)
    with open(path + '.part', 'wb') as f:
        f.write(data)
    os.replace(path + '.part', path)


def parse_offset(text, size):
    text = text.strip().lower()
    try:
        off = int(text, 16) if text.startswith('0x') or re.search('[a-f]', text) else int(text)
    except ValueError:
        raise EditError('The offset is a number: 0x1A0 or 416.') from None
    if not 0 <= off < size:
        raise EditError(f'The offset is past the end of the file ({size} bytes).')
    return off


def value_at(data, off, bits):
    width = bits // 8
    if off + width > len(data):
        raise EditError('That value runs past the end of the file.')
    return int.from_bytes(data[off:off + width], 'little')


def with_value(data, off, bits, text):
    """data with a number written at off, little-endian; a negative number is stored as the game would (two's complement)"""
    width = bits // 8
    try:
        value = int(text.strip(), 0)
    except ValueError:
        raise EditError('The value is a whole number.') from None
    if not -(1 << (bits - 1)) <= value < (1 << bits):
        raise EditError(f'A {bits}-bit value goes from {-(1 << (bits - 1))} to {(1 << bits) - 1}.')
    if off + width > len(data):
        raise EditError('That value runs past the end of the file.')
    return data[:off] + (value & ((1 << bits) - 1)).to_bytes(width, 'little') + data[off + width:]


def hex_page(data, page):
    """PAGE bytes from page * PAGE as lines of an offset, 16 bytes in hex, and what of them is text"""
    start = page * PAGE
    lines = []
    for at in range(start, min(len(data), start + PAGE), 16):
        row = data[at:at + 16]
        lines.append(f'{at:08X}  {" ".join(f"{b:02X}" for b in row):<47}  {"".join(chr(b) if 32 <= b < 127 else "." for b in row)}')
    return '\n'.join(lines)


def pages(data):
    return max(1, (len(data) + PAGE - 1) // PAGE)


def find(data, text, start=0):
    """the offset of text in data from start (and around again from 0): as hex bytes (\"1F 00 A2\"), or as text in ASCII or the 3DS's
    UTF-16 (names are kept so); -1 if it isn't there"""
    text = text.strip()
    wanted = []
    if text and re.fullmatch(r'(?:[0-9a-fA-F]{2}\s*)+', text):
        wanted.append(bytes.fromhex(text))
    if text:
        wanted += [text.encode('utf-8'), text.encode('utf-16-le')]
    hits = [h for w in wanted for h in (data.find(w, start), data.find(w)) if h >= 0]
    after = [h for h in hits if h >= start]
    return min(after) if after else min(hits) if hits else -1
