"""A 3DS game's own start-up jingle, the sound the HOME Menu plays when its banner opens, as the Wii U's start-up sound.

The ExeFS's "banner" is a CBMD: models, then at the offset in its header a CWAV, the sound. A CWAV holds 8- or 16-bit PCM or DSP-ADPCM (what
banners use), little-endian, a channel each. This decodes it to 16-bit samples, makes it stereo at 48 kHz, and hands it to
tools/make_boot_sound.py's btsnd(). python builder/jingle.py <dump> [out.btsnd]"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RATE = 48000
LONGEST = 12  # seconds: banner jingles last three


class JingleError(Exception):
    """what to tell the player"""


def cwav_of(banner):
    """the CWAV inside a CBMD banner"""
    if banner[:4] != b'CBMD' or len(banner) < 0x88:
        raise JingleError("The game's banner isn't one the builder can read.")
    off = struct.unpack_from('<I', banner, 0x84)[0]
    if not off or off + 0x40 > len(banner) or banner[off:off + 4] != b'CWAV':
        raise JingleError('This game has no start-up jingle.')
    return banner[off:]


def decode_cwav(cwav):
    """(sample rate, [channel samples]) of a CWAV: lists of 16-bit ints, LONGEST seconds at most"""
    if cwav[:4] != b'CWAV' or struct.unpack_from('<H', cwav, 4)[0] != 0xFEFF:
        raise JingleError('The jingle is in a form the builder can\'t read.')
    info = struct.unpack_from('<I', cwav, 0x18)[0]
    data = struct.unpack_from('<I', cwav, 0x24)[0]
    if cwav[info:info + 4] != b'INFO' or cwav[data:data + 4] != b'DATA':
        raise JingleError('The jingle is damaged.')
    encoding = cwav[info + 8]
    rate, _, end = struct.unpack_from('<III', cwav, info + 0xC)
    if not 1000 <= rate <= 96000 or not end:
        raise JingleError('The jingle is damaged.')
    end = min(end, rate * LONGEST)
    table = info + 0x1C
    count = struct.unpack_from('<I', cwav, table)[0]
    if not 1 <= count <= 8:
        raise JingleError('The jingle is damaged.')
    channels = []
    for c in range(count):
        kind, ref = struct.unpack_from('<Hxxi', cwav, table + 4 + c * 8)
        chan = table + ref
        skind, sref, akind, aref = struct.unpack_from('<HxxiHxxi', cwav, chan)
        start = data + 8 + sref
        if encoding == 1:  # PCM16
            raw = cwav[start:start + end * 2]
            channels.append(list(struct.unpack('<%dh' % (len(raw) // 2), raw[:len(raw) // 2 * 2])))
        elif encoding == 0:  # PCM8, signed
            channels.append([(b - 256 if b > 127 else b) << 8 for b in cwav[start:start + end]])
        elif encoding == 2:  # DSP-ADPCM
            coefs = struct.unpack_from('<16h', cwav, chan + aref)
            channels.append(dsp_adpcm(cwav, start, end, coefs))
        else:
            raise JingleError('The jingle uses a sound encoding the builder can\'t read (IMA-ADPCM).')
    return rate, channels


def dsp_adpcm(buf, start, samples, coefs):
    """samples of DSP-ADPCM from buf at start: frames of 8 bytes, a header (predictor, scale) then 14 four-bit samples"""
    out, h1, h2, at = [], 0, 0, start
    while len(out) < samples and at + 8 <= len(buf):
        head = buf[at]
        scale, pred = 1 << (head & 0xF), (head >> 4) & 7
        c1, c2 = coefs[pred * 2], coefs[pred * 2 + 1]
        for i in range(14):
            byte = buf[at + 1 + i // 2]
            n = byte >> 4 if i % 2 == 0 else byte & 0xF
            n = n - 16 if n >= 8 else n
            s = ((n * scale) << 11) + 1024 + c1 * h1 + c2 * h2 >> 11
            s = -32768 if s < -32768 else 32767 if s > 32767 else s
            h2, h1 = h1, s
            out.append(s)
            if len(out) >= samples:
                break
        at += 8
    return out


def stereo_48k(rate, channels):
    """little-endian 48 kHz stereo 16-bit bytes, by straight lines between samples"""
    left = channels[0]
    right = channels[1] if len(channels) > 1 else left
    frames = min(len(left), len(right))
    if not frames:
        raise JingleError('The jingle is empty.')
    out = bytearray()
    for i in range(frames * RATE // rate):
        at = i * rate / RATE
        a, t = int(at), at - int(at)
        b = min(a + 1, frames - 1)
        out += struct.pack('<hh', round(left[a] + (left[b] - left[a]) * t), round(right[a] + (right[b] - right[a]) * t))
    return bytes(out)


def banner_of(path, keys=None):
    """the ExeFS banner of a dump: read as it is, or decrypted on the fly with the keys from the player's 3DS"""
    import dumps
    d = dumps.Dump(path)
    if d.encrypted():
        import decrypt
        if keys:
            decrypt.use_keys(keys)
        try:
            r, ncch = decrypt._reader(path)
            with r:
                if not ncch.exefs or 'banner' not in ncch.exefs.entries:
                    raise JingleError('This game has no banner.')
                with ncch.exefs.open('banner') as f:
                    return f.read()
        except JingleError:
            raise
        except Exception as e:
            raise JingleError(f'The banner couldn\'t be decrypted: {e}') from None
    p = d.program()
    banner = dumps.exefs_files(p, p.pread(0, 0x200), only=('banner',)).get('banner')
    if not banner:
        raise JingleError('This game has no banner.')
    return banner


def boot_sound(path, keys=None, btsnd=None):
    """the game's jingle as a .btsnd's bytes; btsnd is tools/make_boot_sound.py's (pipeline.tool finds it in the app's engine)"""
    if btsnd is None:
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
        import make_boot_sound
        btsnd = make_boot_sound.btsnd
    return btsnd(stereo_48k(*decode_cwav(cwav_of(banner_of(path, keys)))))


def wav_bytes(pcm_le, rate=RATE):
    """a WAV file of 16-bit stereo samples, to listen to"""
    return (b'RIFF' + struct.pack('<I', 36 + len(pcm_le)) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 2, rate, rate * 4, 4, 16)
            + b'data' + struct.pack('<I', len(pcm_le)) + pcm_le)


def btsnd_to_wav(data, longest=LONGEST):
    """a .btsnd (two big-endian words, then 48 kHz stereo big-endian samples) as a WAV file's bytes, to preview it"""
    if len(data) < 8:
        raise JingleError('That sound is empty.')
    body = data[8:8 + RATE * 4 * longest]
    body = body[:len(body) // 2 * 2]
    samples = struct.unpack('>%dh' % (len(body) // 2), body)
    return wav_bytes(struct.pack('<%dh' % len(samples), *samples))


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.path.insert(0, HERE)
    snd = boot_sound(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else 'jingle.btsnd'
    with open(out, 'wb') as f:
        f.write(snd)
    print(out, len(snd), 'bytes')
