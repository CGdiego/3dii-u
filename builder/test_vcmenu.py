#!/usr/bin/env python3
"""vcmenu.py on a made-up DS Virtual Console menu (nothing of Nintendo's): the folder found from the title's, content or 0010 folder, a
BMFont file read, JSON written as Lua that reads back the same, pictures in the format each kind gets, the game itself left out, and a
pack made again only when its source changes. test_vcmenu.py"""
import json
import os
import re
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vcmenu  # noqa: E402
from PIL import Image  # noqa: E402


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb' if isinstance(data, bytes) else 'w', **({} if isinstance(data, bytes) else {'encoding': 'utf-8'})) as f:
        f.write(data)


def block(kind, body):
    return bytes([kind]) + struct.pack('<I', len(body)) + body


def fnt(page):
    info = struct.pack('<hBBHBBBBBBBB', -24, 0, 0, 100, 1, 1, 1, 1, 1, 0, 0, 0) + b'Face\0'
    common = struct.pack('<HHHHHBBBBB', 30, 24, 64, 64, 1, 0, 0, 0, 0, 0)
    chars = struct.pack('<IHHHHhhhBB', 65, 1, 2, 10, 12, 0, 3, 11, 0, 15)
    kern = struct.pack('<IIh', 65, 66, -2)
    return b'BMF\x03' + block(1, info) + block(2, common) + block(3, page.encode() + b'\0') + block(4, chars) + block(5, kern)


def unlua(text):
    """data.lua's table back into Python, for its own small grammar"""
    body = text[text.index('return ') + 7:]
    tok = re.compile(r'\s*(?:(\{)|(\})|(,)|(\[)|(\])|(=)|("(?:[^"\\]|\\[0-9]{3})*")|(true|false|NULL)|(-?[0-9][0-9.eE+-]*))')
    pos = [0]

    def nxt():
        m = tok.match(body, pos[0])
        assert m, body[pos[0]:pos[0] + 30]
        pos[0] = m.end()
        return m

    def text_of(s):
        return re.sub(rb'\\([0-9]{3})', lambda m: bytes([int(m.group(1))]), s[1:-1].encode()).decode('utf-8')

    def value(m=None):
        m = m or nxt()
        if m.group(1):
            items, keyed = [], {}
            m = nxt()
            while not m.group(2):
                if m.group(4):
                    k = nxt()
                    key = text_of(k.group(7)) if k.group(7) else int(k.group(9))
                    nxt()
                    nxt()
                    keyed[key] = value()
                else:
                    items.append(value(m))
                nxt()
                m = nxt()
            return keyed or items
        if m.group(7):
            return text_of(m.group(7))
        if m.group(8):
            return {'true': True, 'false': False, 'NULL': None}[m.group(8)]
        t = m.group(9)
        return float(t) if any(c in t for c in '.eE') else int(t)
    return value()


with tempfile.TemporaryDirectory() as tmp:
    title = os.path.join(tmp, 'Downloads', 'my dump')
    root = os.path.join(title, 'content', '0010')
    scene = {'rootWorldNode': {'name': 'VCMenu', 'transform': [1, 0, 0, 0, 1, 0.5], 'enabled': True, 'link': None,
                               'components': [{'type': 'label', 'text': '@WORD "quoted" \\ é'}]}}
    put(os.path.join(root, 'data', 'defaultscene.scene'), '﻿' + json.dumps(scene))
    put(os.path.join(root, 'data', 'strings', 'nl', 'strings.json'), json.dumps({'WORD': 'Woord'}))
    put(os.path.join(root, 'data', 'scripts', 'vcmenus.lua'), '-- the main script\n')
    put(os.path.join(root, 'data', 'scripts', 'gui', 'gui.lua'), 'return {}\n')
    put(os.path.join(root, 'data', 'fonts', 'face_24.fnt'), fnt('FACE_24_0.png'))  # a page named in another case than the file
    put(os.path.join(root, 'data', 'sounds', 'select.wav'), b'RIFF....WAVE')
    put(os.path.join(root, 'data', 'sounds', 'select.dsp'), b'dsp')
    put(os.path.join(root, 'rom.zip'), b'the DS game')
    put(os.path.join(root, 'configuration_cafe.json'), json.dumps({'configuration': {'layouts': {}}}))
    os.makedirs(os.path.join(root, 'data', 'images'))
    Image.new('RGBA', (64, 64), (255, 255, 255, 128)).save(os.path.join(root, 'data', 'fonts', 'face_24_0.png'))
    Image.new('RGBA', (130, 70), (10, 200, 30, 255)).save(os.path.join(root, 'data', 'images', 'atlas.png'))
    Image.new('RGB', (128, 96), (90, 90, 90)).save(os.path.join(root, 'data', 'images', 'back.png'))
    Image.new('RGBA', (16, 9), (1, 2, 3, 4)).save(os.path.join(root, 'data', 'images', 'tiny.png'))

    for given in (title, os.path.join(title, 'content'), root):
        assert vcmenu.menu_root(given) == root, given
    assert vcmenu.menu_root(tmp) is None
    assert vcmenu.find([os.path.join(tmp, 'Downloads')]) == root

    out = os.path.join(tmp, 'pack')
    vcmenu.pack(title, out, lambda s: None)
    data = unlua(open(os.path.join(out, 'data.lua'), encoding='ascii').read())
    assert data['files']['/defaultscene.scene'] == scene, data['files']['/defaultscene.scene']
    assert data['files']['/strings/nl/strings.json'] == {'WORD': 'Woord'}
    assert data['files']['/configuration_cafe.json'] == {'configuration': {'layouts': []}}  # (an empty table is either, in Lua)
    font = data['files']['/fonts/face_24.fnt']
    assert font['common']['lineHeight'] == 30 and font['pages'] == ['FACE_24_0.png'] and font['info']['face'] == 'Face'
    assert font['chars'][65] == {'x': 1, 'y': 2, 'w': 10, 'h': 12, 'xo': 0, 'yo': 3, 'xa': 11, 'page': 0, 'chnl': 15}
    assert font['kernings'] == [[65, 66, -2]]

    def tex(key):
        t = data['textures'][key]
        with open(os.path.join(out, t['file']), 'rb') as f:
            magic, w, h, fmt, sw, sh, size = struct.unpack('>4s6I', f.read(28))
            rest = f.read()
        assert magic == b'VCT1' and len(rest) == size and (w, h, fmt) == (t['w'], t['h'], t['format']), key
        return w, h, fmt, sw, sh, size
    assert tex('/fonts/face_24_0.png') == (64, 64, vcmenu.FMT_LA8, 64, 64, 64 * 64 * 2)
    assert tex('/images/atlas.png') == (130, 70, vcmenu.FMT_BC3, 132, 72, 33 * 18 * 16)  # whole blocks
    assert tex('/images/back.png') == (128, 96, vcmenu.FMT_BC1, 128, 96, 32 * 24 * 8)
    assert tex('/images/tiny.png') == (16, 9, vcmenu.FMT_RGBA8, 16, 9, 16 * 9 * 4)
    assert data['sounds'] == {'/sounds/select.wav': 'snd/select.wav'} and os.listdir(os.path.join(out, 'snd')) == ['select.wav']
    assert sorted(os.listdir(os.path.join(out, 'scripts'))) == ['gui', 'vcmenus.lua']
    made = [n for d, _, ns in os.walk(out) for n in ns]
    assert 'rom.zip' not in made and not any(n.endswith('.dsp') for n in made)

    assert vcmenu.current(title, out)
    put(os.path.join(root, 'data', 'scripts', 'vcmenus.lua'), '-- the main script, changed\n')
    assert not vcmenu.current(title, out)

    try:
        vcmenu.pack(tmp, os.path.join(tmp, 'none'), lambda s: None)
        raise AssertionError('a folder with no menu packed')
    except vcmenu.VcMenuError:
        pass
print('vcmenu: ok')
