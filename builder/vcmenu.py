"""The Wii U's DS Virtual Console menu, from the player's own copy, as a pack the game reads (port/wiiu/vcmenu.cpp).

Every DS Virtual Console title on a Wii U carries its menu in its content folder (content/0010/): a scene of sprites and labels as JSON,
its animations as JSON, its behaviour as Lua scripts, its pictures as PNG atlases with a JSON index of their parts, its fonts in BMFont's
binary format, its words per language as JSON, its sounds as WAV. None of that is ours to give out: like the 3DS system archives, it comes
from the player's own console (a DS Virtual Console game's content folder, dumped with dumpling or copied over FTP), is converted here into
the work folder once, and goes into each title built after. Nothing of it is in the repository.

The pack, content/vcmenu/ in the title:
    data.lua      return { version, files = { [original path] = data }, textures = { [original path] = {file, w, h, format} }, sounds = ... }
                  every JSON file as a Lua table (JSON null as the sentinel NULL), and every font as {info, common, pages, chars, kernings}
    scripts/      the menu's own Lua scripts, as they are
    tex/*.tex     the pictures, for GX2 as they are: 'VCT1', then big-endian u32s width, height, format, stored width, stored height,
                  bytes; then the data, rows top first. Formats: 0 RGBA, four bytes a pixel (pictures of 64x64 or less), 1 BC1 (no
                  alpha), 3 BC3, 8 two bytes a pixel (luminance, alpha: fonts)
    snd/*.wav     the sounds, as they are
The DS game itself (rom.zip) and the shaders are left out.

    python builder/vcmenu.py <content folder> <out folder>     convert by hand (the pipeline does it with --vc-menu, or finds the folder)
"""
import hashlib
import io
import json
import os
import shutil
import struct
import sys

VERSION = 1
MARK = os.path.join('data', 'scripts', 'vcmenus.lua')  # a DS Virtual Console menu's folder has this
FMT_RGBA8, FMT_BC1, FMT_BC3, FMT_LA8 = 0, 1, 3, 8


class VcMenuError(Exception):
    pass


def menu_root(folder):
    """the folder holding data/ and assets/ (content/0010) for any of: it, its content folder, the title's folder; None if none of them"""
    for f in (folder, os.path.join(folder, '0010'), os.path.join(folder, 'content', '0010')):
        if os.path.isfile(os.path.join(f, MARK)):
            return f
    return None


def find(places=None, depth=4):
    """a DS Virtual Console menu among the player's folders (Downloads, Documents, Desktop), as the system archives are found; None if none"""
    home = os.path.expanduser('~')
    for top in places or [os.path.join(home, d) for d in ('Downloads', 'Documents', 'Desktop')]:
        if not os.path.isdir(top):
            continue
        for d, dirs, _ in os.walk(top):
            if d[len(top):].count(os.sep) >= depth:
                dirs[:] = []
                continue
            dirs[:] = [x for x in dirs if not x.startswith('.') and x.lower() not in ('node_modules', 'appdata', '$recycle.bin')]
            if os.path.basename(d) == '0010' and os.path.isfile(os.path.join(d, MARK)):
                return d
    return None


def fingerprint(root):
    """what the source is, by its files' names and sizes: a pack made from it before is reused"""
    h = hashlib.sha1(str(VERSION).encode())
    for d, _, files in sorted(os.walk(root)):
        for f in sorted(files):
            if f == 'rom.zip':
                continue
            p = os.path.join(d, f)
            h.update(os.path.relpath(p, root).replace(os.sep, '/').encode() + b'\0' + str(os.path.getsize(p)).encode())
    return h.hexdigest()


# ---------------------------------------------------------------- JSON as Lua

def lua(v, out):
    if v is None:
        out.append('NULL')
    elif v is True:
        out.append('true')
    elif v is False:
        out.append('false')
    elif isinstance(v, int):
        out.append(str(v))
    elif isinstance(v, float):
        out.append(repr(v) if v == v and v not in (float('inf'), float('-inf')) else '0')
    elif isinstance(v, str):
        out.append(lua_string(v))
    elif isinstance(v, list):
        out.append('{')
        for x in v:
            lua(x, out)
            out.append(',')
        out.append('}')
    elif isinstance(v, dict):
        out.append('{')
        for k, x in v.items():
            out.append('[' + (str(k) if isinstance(k, int) else lua_string(str(k))) + ']=')
            lua(x, out)
            out.append(',')
        out.append('}')
    else:
        raise VcMenuError(f'no Lua for {type(v).__name__}')


def lua_string(s):
    b = s.encode('utf-8')
    return '"' + ''.join(chr(c) if 32 <= c < 127 and c not in (34, 92) else f'\\{c:03d}' for c in b) + '"'


# ---------------------------------------------------------------- fonts

def bmfont(data):
    """BMFont's binary format, version 3: its blocks as a table"""
    if data[:4] != b'BMF\x03':
        raise VcMenuError('not a BMFont binary file of version 3')
    font = {'pages': [], 'chars': {}, 'kernings': []}
    p = 4
    while p + 5 <= len(data):
        kind, size = data[p], struct.unpack_from('<I', data, p + 1)[0]
        b = data[p + 5:p + 5 + size]
        p += 5 + size
        if kind == 1:
            fs, bits, charset, sw, aa, pu, pr, pd, pl, sx, sy, ol = struct.unpack_from('<hBBHBBBBBBBB', b)
            font['info'] = {'size': fs, 'bold': bool(bits & 0x10), 'italic': bool(bits & 0x20), 'stretchH': sw, 'aa': aa,
                            'padding': [pu, pr, pd, pl], 'spacing': [sx, sy], 'outline': ol, 'face': b[14:].split(b'\0')[0].decode('utf-8', 'replace')}
        elif kind == 2:
            lh, base, sw, sh, pages, bits, a, r, g, bl = struct.unpack_from('<HHHHHBBBBB', b)
            font['common'] = {'lineHeight': lh, 'base': base, 'scaleW': sw, 'scaleH': sh, 'pages': pages, 'packed': bool(bits & 0x80),
                              'channels': [a, r, g, bl]}
        elif kind == 3:
            font['pages'] = [n.decode('utf-8', 'replace') for n in b.split(b'\0') if n]
        elif kind == 4:
            for q in range(0, len(b) - 19, 20):
                cid, x, y, w, h, xo, yo, xa, page, chnl = struct.unpack_from('<IHHHHhhhBB', b, q)
                font['chars'][cid] = {'x': x, 'y': y, 'w': w, 'h': h, 'xo': xo, 'yo': yo, 'xa': xa, 'page': page, 'chnl': chnl}
        elif kind == 5:
            for q in range(0, len(b) - 9, 10):
                font['kernings'].append(list(struct.unpack_from('<IIh', b, q)))
    if 'common' not in font:
        raise VcMenuError('a font without its common block')
    return font


# ---------------------------------------------------------------- pictures

def texture(path, fmt=None):
    """a PNG as a .tex: BC3 where it has alpha, BC1 where not, two bytes a pixel for a font's page (fmt FMT_LA8), and a small one as it is
    (block compression smears a picture of a few pixels: a 16x9 test pattern came out a quarter wrong)"""
    from PIL import Image
    im = Image.open(path)
    w, h = im.size
    sw, sh = (w + 3) // 4 * 4, (h + 3) // 4 * 4
    if fmt == FMT_LA8:
        data = im.convert('LA').tobytes()
        sw, sh = w, h
    elif w * h <= 64 * 64:
        fmt, data, sw, sh = FMT_RGBA8, im.convert('RGBA').tobytes(), w, h
    else:
        alpha = im.mode in ('RGBA', 'LA', 'PA') or (im.mode == 'P' and 'transparency' in im.info)
        rgba = im.convert('RGBA')
        if (sw, sh) != (w, h):  # whole blocks: the edge's last row and column repeated
            pad = Image.new('RGBA', (sw, sh))
            pad.paste(rgba, (0, 0))
            if sw > w:
                pad.paste(rgba.crop((w - 1, 0, w, h)).resize((sw - w, h)), (w, 0))
            if sh > h:
                pad.paste(pad.crop((0, h - 1, sw, h)).resize((sw, sh - h)), (0, h))
            rgba = pad
        fmt = FMT_BC3 if alpha else FMT_BC1
        b = io.BytesIO()
        (rgba if alpha else rgba.convert('RGB')).save(b, 'DDS', pixel_format='DXT5' if alpha else 'DXT1')
        dds = b.getvalue()
        if dds[:4] != b'DDS ' or dds[84:88] != (b'DXT5' if alpha else b'DXT1'):
            raise VcMenuError(f'{path}: the DDS encoder made something else')
        data = dds[128:]
        if len(data) != (sw // 4) * (sh // 4) * (16 if alpha else 8):
            raise VcMenuError(f'{path}: {len(data)} bytes of blocks for {sw}x{sh}')
    return fmt, struct.pack('>4s6I', b'VCT1', w, h, fmt, sw, sh, len(data)) + data


def tex_name(path):
    return path.strip('/').replace('/', '__').rsplit('.', 1)[0] + '.tex'


# ---------------------------------------------------------------- the pack

def pack(source, out, log=print):
    """convert the menu in `source` (a content folder, or content/0010) into `out` (made anew); the fingerprint of what it came from"""
    root = menu_root(source)
    if not root:
        raise VcMenuError(f'no DS Virtual Console menu in {source}: it needs the content folder of a DS Virtual Console game ({MARK})')
    data_dir = os.path.join(root, 'data')
    tmp = out + '.new'
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(os.path.join(tmp, 'tex'))
    os.makedirs(os.path.join(tmp, 'snd'))
    files, textures, sounds, size = {}, {}, {}, 0

    def read_json(p):
        with open(p, encoding='utf-8-sig') as f:
            return json.load(f)

    fonts_pages = set()
    for d, _, names in os.walk(data_dir):
        for n in sorted(names):
            p = os.path.join(d, n)
            key = '/' + os.path.relpath(p, data_dir).replace(os.sep, '/')
            low = n.lower()
            if low.endswith(('.json', '.scene', '.sceneanim')):
                files[key] = read_json(p)
            elif low.endswith('.fnt'):
                with open(p, 'rb') as f:
                    font = bmfont(f.read())
                files[key] = font
                fonts_pages.update(os.path.normcase(os.path.normpath(os.path.join(d, page))) for page in font['pages'])  # their case as the font names them
    conf = os.path.join(root, 'configuration_cafe.json')
    if os.path.isfile(conf):
        files['/configuration_cafe.json'] = read_json(conf)
    pictures = []
    for base in ('data', 'assets'):
        for d, _, names in os.walk(os.path.join(root, base)):
            pictures += [os.path.join(d, n) for n in sorted(names) if n.lower().endswith('.png')]
    for p in pictures:
        in_data = p.startswith(data_dir + os.sep)  # /images/... as the scenes name them; /assets/textures/... for the engine's own
        key = '/' + os.path.relpath(p, data_dir if in_data else root).replace(os.sep, '/')
        fmt, blob = texture(p, FMT_LA8 if os.path.normcase(os.path.normpath(p)) in fonts_pages else None)
        name = tex_name(key)
        with open(os.path.join(tmp, 'tex', name), 'wb') as f:
            f.write(blob)
        w, h = struct.unpack_from('>2I', blob, 4)
        textures[key] = {'file': 'tex/' + name, 'w': w, 'h': h, 'format': fmt}
        size += len(blob)
    for d, _, names in os.walk(os.path.join(data_dir, 'sounds')):
        for n in sorted(names):
            if n.lower().endswith('.wav'):
                key = '/sounds/' + n
                shutil.copyfile(os.path.join(d, n), os.path.join(tmp, 'snd', n))
                sounds[key] = 'snd/' + n
                size += os.path.getsize(os.path.join(d, n))
    scripts = os.path.join(data_dir, 'scripts')
    shutil.copytree(scripts, os.path.join(tmp, 'scripts'))
    out_lua = ['-- DS Virtual Console menu data, converted by builder/vcmenu.py from the player\'s own copy\n',
               'local NULL = setmetatable({}, {__name = "null"})\nreturn ']
    body = []
    lua({'version': VERSION, 'files': files, 'textures': textures, 'sounds': sounds}, body)
    out_lua.append(''.join(body))
    out_lua.append('\n')
    with open(os.path.join(tmp, 'data.lua'), 'w', encoding='ascii', newline='\n') as f:
        f.write(''.join(out_lua))
    stamp = fingerprint(root)
    with open(os.path.join(tmp, 'source.txt'), 'w', encoding='ascii') as f:
        f.write(stamp + '\n')
    shutil.rmtree(out, ignore_errors=True)
    os.replace(tmp, out)
    total = sum(os.path.getsize(os.path.join(d, n)) for d, _, ns in os.walk(out) for n in ns)
    log(f'DS Virtual Console menu: {len(files)} data files, {len(textures)} pictures, {len(sounds)} sounds, '
        f'{len(os.listdir(os.path.join(out, "scripts")))} script folders and files, {total >> 10} KB')
    return stamp


def current(source, out):
    """the pack in `out` was made from `source` as it is now"""
    root = menu_root(source)
    try:
        with open(os.path.join(out, 'source.txt'), encoding='ascii') as f:
            return bool(root) and f.read().strip() == fingerprint(root)
    except OSError:
        return False


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        pack(sys.argv[1], sys.argv[2])
    except VcMenuError as e:
        sys.exit(str(e))
