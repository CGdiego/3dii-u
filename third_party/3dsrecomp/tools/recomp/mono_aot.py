"""ARM entry points and switch targets from Mono AOT v67 metadata in CRO modules."""

from bisect import bisect_right
import struct


def compact(data, at):
    """Decode a Mono AOT compact integer, including signed deltas."""
    if not 0 <= at < len(data):
        raise ValueError('compact integer is outside its table')
    first = data[at]
    size = 1 if first < 0x80 else 2 if first < 0xc0 else 5 if first == 0xff else 4
    end = at + size
    if end > len(data):
        raise ValueError('truncated compact integer')
    if size == 5:
        return int.from_bytes(data[at + 1:end], 'big', signed=True), end
    mask = {1: 0x7f, 2: 0x3fff, 4: 0x1fffffff}[size]
    return int.from_bytes(data[at:end], 'big') & mask, end


def offset_at(data, slot, total, group, groups, width):
    if not 0 <= slot < total:
        raise ValueError('slot is outside its table')
    block, index = divmod(slot, group)
    at = offset_block(data, block, groups, width)
    offset, at = compact(data, at)
    for _ in range(index):
        delta, at = compact(data, at)
        offset += delta
    return offset


def offset_block(data, block, groups, width):
    header = 16 + block * width
    return 16 + groups * width + int.from_bytes(data[header:header + width], 'little')


def offset_layout(data):
    total, group, groups, width = struct.unpack_from('<4I', data)
    if (not total or not group or groups != (total + group - 1) // group or width not in (2, 4)
            or 16 + groups * width > len(data)):
        raise ValueError('invalid offset table')
    return total, group, groups, width


def exception_clauses(record, method_span, image_count):
    at = 0

    def read():
        nonlocal at
        value, at = compact(record, at)
        return value

    if read() not in (6, 7):  # DWARF unwind info and native exception clauses, optionally generic
        return []
    read()  # unwind info offset
    count = read()
    if not 0 < count <= (len(record) - at) // 6:
        raise ValueError('invalid clause count')
    targets = []
    for _ in range(count):
        kind = read()
        read()  # exception variable stack offset
        detail = read()
        if kind == 0 and detail == 1:
            if not 0 < read() < 0x1000000 or not 0 <= read() < image_count:
                raise ValueError('unsupported catch type')
        elif kind not in (1, 2) and (kind != 0 or detail != 0):
            raise ValueError('unsupported exception clause')
        start, end, handler = read(), read(), read()
        if not 0 <= start <= end <= method_span:
            raise ValueError('exception region is outside the method')
        for target in (handler, detail) if kind == 1 else (handler,):
            if not 0 <= target < method_span or target & 3:
                raise ValueError('invalid exception entry')
            targets.append((target, kind == 2))
    return targets


def exception_entries(img, exported_bytes, code_offsets, methods, start, blob):
    try:
        offsets = exported_bytes('ex_info_offsets')
        layout = offset_layout(offsets)
        if layout[0] != len(code_offsets):
            return [], []
        image_count = struct.unpack_from('<I', exported_bytes('mono_image_table'))[0]
        total, group, groups, width = layout
        records = []
        for block in range(groups):
            at = offset_block(offsets, block, groups, width)
            record = 0
            for _ in range(min(group, total - block * group)):
                delta, at = compact(offsets, at)
                record += delta
                records.append(record)
        if any(not 0 <= at < len(blob) for at in records):
            return [], []
    except (KeyError, ValueError, struct.error):
        return [], []
    bounds = sorted(set(records)) + [len(blob)]
    limits = dict(zip(bounds, bounds[1:]))
    method_ends = dict(zip(methods, methods[1:]))
    targets, returns = [], []
    for off, at in zip(code_offsets, records):
        method = start + off
        if not at or method not in method_ends:
            continue
        try:
            end = method_ends[method]
            clauses = exception_clauses(blob[at:limits[at]], end - method, image_count)
        except ValueError:
            continue
        for target, finally_clause in clauses:
            target += method
            targets.append(target)
            if finally_clause:
                limit = min((method + off for off, _ in clauses if method + off > target), default=end)
                returns.extend(finally_returns(img, target, limit))
    return targets, returns


def finally_returns(img, start, end):
    saved = img.read32(start)
    if saved is None or saved & 0xfffff000 != 0xe58be000:
        return []
    # A finally callback can return via the LR copied to its frame before a nested call.
    load = 0xe59bc000 | (saved & 0xfff)
    return [at + 4 for at in range(start + 4, end - 4, 4)
            if img.read32(at) == load and img.read32(at + 4) == 0xe1a0f00c]


def imt_entries(img, pool, info):
    if pool & 3 or len(info) < 0x3c:
        return []
    count = struct.unpack_from('<I', info, 0x20)[0]
    stride = struct.unpack_from('<I', info, 0x38)[0]
    end = pool + count * stride
    if (stride != 0x40 or not count or not img.in_text(pool)
            or img.seg_of(pool) is not img.seg_of(end - 1)):
        return []
    # These fixed-size interface dispatch thunks are exposed by pool base alone.
    template = bytes.fromhex('07002de930009fe500009fe7001090e5080051e10300000a'
                             '000051e30500000a080080e2f8ffffea040090e5000090e5'
                             '08008de50380bde8100000e6')
    seg = img.seg_of(pool)
    return [addr for addr in range(pool, end, stride)
            if seg.data[addr - seg.addr:addr - seg.addr + len(template)] == template]


def decode(img, module):
    exports = {name: addr for name, tag in module.named_exports().items()
               if (addr := module.tag_addr(tag)) is not None}
    suffix = 'mono_aot_version'
    versions = [name for name in exports if name.endswith('_' + suffix)]
    if len(versions) != 1:
        return [], [], [], {}
    prefix = versions[0][:-len(suffix)]

    def exported_bytes(name):
        addr = exports[prefix + name]
        seg = img.seg_of(addr)
        if seg is None or not seg.name.startswith(module.name + '.'):
            raise ValueError('export is outside the module')
        limit = min((other for other in exports.values() if addr < other < seg.addr + len(seg.data)),
                    default=seg.addr + len(seg.data))
        return memoryview(seg.data)[addr - seg.addr:limit - seg.addr]

    try:
        if exported_bytes(suffix)[:3] != b'67\0':
            return [], [], [], {}
        info = exported_bytes('mono_aot_file_info')
    except (KeyError, ValueError):
        return [], [], [], {}
    thunks = imt_entries(img, exports.get('imt_thunks', 0), info)
    try:
        start = exports[prefix + 'methods']
        end = exports[prefix + 'methods_end']
        if (start & 3 or end & 3 or not start < end or not img.in_text(start)
                or img.seg_of(start) is not img.seg_of(end - 1)):
            return thunks, [], [], {}
        count = struct.unpack_from('<I', info, 12)[0]
        method_offsets = exported_bytes('code_offsets')
        if not count or count > len(method_offsets) // 4:
            return thunks, [], [], {}
        code_offsets = [offset for offset, in struct.iter_unpack('<I', method_offsets[:count * 4])]
        methods = sorted({start + offset for offset in code_offsets if offset < end - start and not offset & 3}) + [end]
        blob = exported_bytes('blob')
    except (KeyError, ValueError, struct.error):
        return thunks, [], [], {}
    handlers, returns = exception_entries(img, exported_bytes, code_offsets, methods, start, blob)
    return thunks, handlers, returns, switch_targets(img, module, exported_bytes, methods, blob)


def switch_targets(img, module, exported_bytes, methods, blob):
    try:
        got = struct.unpack_from('<I', exported_bytes('mono_aot_got_addr'))[0]
        offsets = exported_bytes('got_info_offsets')
        layout = offset_layout(offsets)
    except (KeyError, ValueError, struct.error):
        return {}

    targets = {}
    for index in range(module.h(0x12c)):
        tag, kind, seg, _, _, _ = struct.unpack_from('<IBBBBI', module.d, module.h(0x128) + index * 12)
        if kind != 3 or seg >= len(module.segs) or module.segs[seg][2] != 3:
            continue
        lit = module.tag_addr(tag)
        if lit is None or lit & 3 or not methods[0] <= lit < methods[-1]:
            continue
        # Load the GOT displacement over an inline literal, then index the table and jump through r0.
        if any(img.read32(lit + off) != instruction for off, instruction in (
                (-8, 0xe59f0000), (-4, 0xea000000), (4, 0xe79f0000), (8, 0xe0800001),
                (12, 0xe5900000), (16, 0xe1a0f000))):
            continue
        owner = bisect_right(methods, lit) - 1
        lo, hi = methods[owner:owner + 2]
        if lit - 8 < lo or lit + 16 >= hi:
            continue
        displacement = ((lit + 12 + img.read32(lit)) & 0xffffffff) - got
        if displacement & 3:
            continue
        try:
            at = offset_at(offsets, displacement // 4, *layout)
            kind, at = compact(blob, at)
            if kind != 8:  # MONO_PATCH_INFO_SWITCH
                continue
            count, at = compact(blob, at)
            if not 0 < count <= len(blob) - at:
                continue
            cases = set()
            for _ in range(count):
                delta, at = compact(blob, at)
                if delta & 3 or not 0 <= delta < hi - lo or img.read32(lo + delta) is None:
                    break
                cases.add(lo + delta)
            else:
                targets[lit + 16] = sorted(cases)
        except ValueError:
            continue
    return targets
