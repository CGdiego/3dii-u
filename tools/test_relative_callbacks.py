"""Synthetic self-relative callback records: callable boundaries, Thumb leaves, and look-alike data."""
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'third_party/3dsrecomp'))
from tools.recomp import gen, image

BASE, RECORD = 0x100000, 0x101000
FIRST, SECOND = BASE + 0x41, BASE + 0x81


def program(targets=(FIRST, SECOND), *, writable=False, slots=None, text_size=0x200):
    text = bytearray(text_size)
    struct.pack_into('<I', text, 0, 0xE12FFF1E)  # ARM entry: bx lr
    struct.pack_into('<3H', text, 0x40, 0xB500, 0x2007, 0xBD00)  # Thumb push {lr}; movs r0,#7; pop {pc}
    struct.pack_into('<5H', text, 0x80, 0x297F, 0xD800, 0x7001, 0x2001, 0x4770)  # Thumb leaf without a prologue
    record = bytearray(0x40)
    for i, target in enumerate(targets):
        offset = slots[i] if slots else i * 4
        struct.pack_into('<I', record, offset, (target - (RECORD + offset)) & 0xffffffff)
    img = image.Image.__new__(image.Image)
    img.text = image.Segment('text', BASE, bytes(text), len(text), False)
    data = image.Segment('record', RECORD, bytes(record), len(record), writable)
    img.segments = [img.text, data]
    img.texts = [img.text]
    img.entry, img.extra_entries, img.volatile, img.cros = BASE, [], set(), None
    img.cro_switches = {}
    img.cro_imt_entries = set()
    img.cro_finally_returns = set()
    img.index()
    return img


def analyzer(img):
    return gen.Analyzer(img, log=lambda *args: None)


class RelativeCallbacks(unittest.TestCase):
    def test_exception_frames_and_trampolines_keep_incoming_registers(self):
        for snapshot in (False, True):
            with self.subTest(snapshot=snapshot):
                img = program()
                text = bytearray(img.text.data)
                struct.pack_into('<3I', text, 0, 0xe92d4100, 0xeb00000d, 0xe8bd8100)
                struct.pack_into('<5I', text, 0x40, 0xe92d5ff0, 0xe28d2028, 0xe1a0100e,
                                 0xe1a0300d if snapshot else 0xe1a03000, 0xe12fff1e)
                struct.pack_into('<5I', text, 0x80, 0xe92d5fff, 0xe59f1004 if snapshot else 0xe59f1008,
                                 0xe79f1001, 0xe12fff31, 0xe12fff1e)
                img.text.data = bytes(text)
                an = analyzer(img)
                an.funcs = dict.fromkeys((BASE, BASE + 0x40, BASE + 0x80), True)
                em = gen.Emitter(an, None)
                em.abi = True
                em.find_flag_returning(list(an.funcs))
                reg = 'r8 = c->r[8]' if snapshot else 'r8 = 0'
                for addr in (BASE, BASE + 0x40):
                    self.assertIn(reg, em.emit_function(addr).splitlines()[1])
                bridge = em.emit_function(BASE + 0x80)
                call = next(line for line in bridge.splitlines() if '10008c:' in line)
                self.assertIn(('SO' if snapshot else 'SOC') + '(); c->pc = tpc;', call)

    def test_arm_linkage_veneer_forwards_locals_to_the_runtime_target(self):
        cases = [
            ((0xE59FC000, 0xE79FF00C, 0), True),
            ((0xE59FC008, 0xE79F800C, 0xE59FC004, 0xE79FF00C, 0, 0), True),
            ((0xE59FC000, 0xE12FFF1E, 0), False),
        ]
        for code, indirect in cases:
            with self.subTest(code=code):
                img = program()
                text = bytearray(0x80)
                struct.pack_into('<4I', text, 0, 0xE92D4100, 0xE3A08007, 0xEB00000C, 0xE8BD8100)
                struct.pack_into(f'<{len(code)}I', text, 0x40, *code)
                img.text = image.Segment('text', BASE, bytes(text), len(text), False)
                img.texts = img.segments = [img.text]
                img.index()
                an = analyzer(img)
                an.funcs = dict.fromkeys((BASE, BASE + 0x40), True)
                em = gen.Emitter(an, None)
                em.abi = True
                rendered = em.emit_function(BASE)
                call = next(line for line in rendered.splitlines() if 'f_00100040(c, 0)' in line)
                self.assertIn(('SO' if indirect else 'SOC') + '();', call)
                self.assertIn('c->r[8] = r8;', next(line for line in rendered.splitlines() if line.startswith('#define SO()')))
                # A saved register is also an argument if this caller leaves it untouched.
                struct.pack_into('<I', text, 4, 0xE1A00000)
                img.text.data = bytes(text)
                an = analyzer(img)
                an.funcs = dict.fromkeys((BASE, BASE + 0x40), True)
                em = gen.Emitter(an, None)
                em.abi = True
                em.find_flag_returning(list(an.funcs))
                self.assertIn('r8 = c->r[8]' if indirect else 'r8 = 0', em.emit_function(BASE).splitlines()[1])

    def test_computed_arm_call_over_inline_data_forwards_saved_arguments(self):
        for inline in (False, True):
            for write_arg in (False, True):
                with self.subTest(inline=inline, write_arg=write_arg):
                    img = program()
                    link = 0xE28FE004 if inline else 0xE1A0E00F
                    code = [0xE92D4100, 0xE3A08007 if write_arg else 0xE1A00000, link, 0xE512F044]
                    if inline:
                        code.append(0)
                    code.append(0xE8BD8100)
                    text = struct.pack(f'<{len(code)}I', *code)
                    img.text = image.Segment('text', BASE, text, len(text), False)
                    img.texts = img.segments = [img.text]
                    img.index()
                    an = analyzer(img)
                    an.funcs = {BASE: True}
                    for safe_ranges in ([], [(BASE + 0x40, BASE + 0x80)]):
                        em = gen.Emitter(an, None)
                        em.abi = True
                        em.safe_ranges = safe_ranges
                        em.find_flag_returning(list(an.funcs))
                        rendered = em.emit_function(BASE)
                        call = next(line for line in rendered.splitlines() if '10000c:' in line)
                        sync = ('SO' if inline else 'SOC') + '(); c->pc = tpc;'
                        if safe_ranges:
                            self.assertIn('else { ' + sync, call)
                        else:
                            self.assertIn(sync, call)
                        if not write_arg:
                            self.assertIn('r8 = c->r[8]' if inline else 'r8 = 0', rendered.splitlines()[1])

    def test_direct_calls_keep_inherited_arguments_for_a_computed_arm_call(self):
        img = program()
        text = bytearray(0x60)
        for offset, branch in ((0, 0xEB000004), (0x20, 0xEB000004)):
            struct.pack_into('<4I', text, offset, 0xE92D4100, 0xE1A00000, branch, 0xE8BD8100)
        struct.pack_into('<6I', text, 0x40, 0xE92D4100, 0xE1A00000, 0xE28FE004, 0xE512F044, 0, 0xE8BD8100)
        img.text = image.Segment('text', BASE, bytes(text), len(text), False)
        img.texts = img.segments = [img.text]
        img.index()
        an = analyzer(img)
        an.funcs = dict.fromkeys((BASE, BASE + 0x20, BASE + 0x40), True)
        em = gen.Emitter(an, None)
        em.abi = True
        em.find_flag_returning(list(an.funcs))
        for start in (BASE, BASE + 0x20):
            rendered = em.emit_function(start)
            self.assertIn('r8 = c->r[8]', rendered.splitlines()[1])
            call = next(line for line in rendered.splitlines() if 'bl 1000' in line)
            self.assertIn('SOC();', call)
            self.assertIn('c->r[8] = r8;', call)

    def test_executable_fallthrough_faults_or_continues_in_each_mode(self):
        for width, word in ((4, 0xE1A00000), (2, 0x2000)):
            for mode in ('safe', 'abi', 'mixed', 'resumable'):
                for adjacent in (False, True):
                    with self.subTest(width=width, mode=mode, adjacent=adjacent):
                        th = int(width == 2)
                        tail = 0x4770 if th else 0xE12FFF1E  # bx lr
                        text = word.to_bytes(width, 'little')
                        if adjacent:
                            text += tail.to_bytes(width, 'little')
                        img = program()
                        img.text = image.Segment('text', BASE, text, len(text), False)
                        img.texts = img.segments = [img.text]
                        img.entry = BASE | th
                        next_pc = (BASE + width) | th
                        img.extra_entries = [next_pc] if adjacent else []
                        img.index()
                        an = analyzer(img)
                        self.assertEqual(set(an.discover()), {img.entry, *img.extra_entries})
                        emitter = gen.Emitter(an, None)
                        emitter.abi = mode in ('abi', 'mixed')
                        emitter.resumable = mode == 'resumable'
                        if mode == 'mixed':
                            emitter.safe_ranges = [(BASE, BASE + width)]
                        rendered = emitter.emit_function(img.entry)
                        callee = gen.fname(next_pc) + '(c, 0)'
                        fault = f'c->pc = 0x{next_pc:x}u; rt_undefined(c, c->pc, 0); return;'
                        if not adjacent:
                            self.assertIn(fault, rendered)
                            self.assertNotIn(callee, rendered)
                        elif emitter.resumable:
                            self.assertIn(f'c->pc = 0x{next_pc:x}u; return;', rendered)
                            self.assertNotIn(fault, rendered)
                        else:
                            self.assertIn(callee, rendered)
                            self.assertNotIn(fault, rendered)

    def test_read_after_saving_register_across_a_prologue_split(self):
        img = program()
        text = bytearray(0x70)
        # Caller puts a value in r8 and calls a function whose first instruction is a separate entry.
        struct.pack_into('<4I', text, 0, 0xE92D4100, 0xE3A08007, 0xEB00000C, 0xE8BD8100)
        # mov ip,sp; push {r8,lr}; mov r0,r8; pop {r8,pc}
        struct.pack_into('<4I', text, 0x40, 0xE1A0C00D, 0xE92D4100, 0xE1A00008, 0xE8BD8100)
        # A save followed only by restore does not need an incoming r8.
        struct.pack_into('<2I', text, 0x60, 0xE92D4100, 0xE8BD8100)
        img.text = image.Segment('text', BASE, bytes(text), len(text), False)
        img.texts = img.segments = [img.text]
        img.index()
        an = analyzer(img)
        keys = [BASE, BASE + 0x40, BASE + 0x44, BASE + 0x60]
        an.funcs = dict.fromkeys(keys, True)
        em = gen.Emitter(an, None)
        em.abi = True
        em.find_flag_returning(keys)
        for key in (BASE + 0x40, BASE + 0x44):
            self.assertTrue(em.custom_in[key] & (1 << 8))
        self.assertIn('r8 = c->r[8]', em.emit_function(BASE + 0x44))
        self.assertIn('r8 = 0', em.emit_function(BASE + 0x60))
        call = next(line for line in em.emit_function(BASE).splitlines() if 'f_00100040(c, 0)' in line)
        self.assertIn('c->r[8] = r8;', call)

    def test_conditional_definition_and_tail_paths_preserve_saved_inputs(self):
        img = program()
        text = bytearray(0x80)
        # A taken branch needs r8. The pop in the other branch does not define r8 here.
        struct.pack_into('<4I', text, 0x40, 0xE92D4100, 0xE3500000, 0x0A000001, 0xE8BD8100)
        struct.pack_into('<2I', text, 0x54, 0xE1A00008, 0xE8BD8100)
        # Conditional MOV only defines r8 if its predicate succeeds.
        struct.pack_into('<5I', text, 0x60, 0xE92D4100, 0xE3500000, 0x03A08000, 0xE1A00008, 0xE8BD8100)
        img.text = image.Segment('text', BASE, bytes(text), len(text), False)
        img.texts = img.segments = [img.text]
        img.index()
        an = analyzer(img)
        keys = [BASE + offset for offset in (0x40, 0x54, 0x60)]
        an.funcs = dict.fromkeys(keys, True)
        em = gen.Emitter(an, None)
        em.abi = True
        em.find_flag_returning(keys)
        for offset in (0x40, 0x60):
            self.assertTrue(em.custom_in[BASE + offset] & (1 << 8))
            self.assertIn('r8 = c->r[8]', em.emit_function(BASE + offset))

    def test_pair_discovers_thumb_prologue_and_leaf_as_callable_entries(self):
        an = analyzer(program())
        self.assertEqual(set(an.discover()), {BASE, FIRST, SECOND})
        self.assertTrue({FIRST, SECOND} <= an.pointed)
        self.assertEqual(an.img.read32(RECORD), (FIRST - RECORD) & 0xffffffff)

    def test_mixed_arm_thumb_and_duplicate_callbacks(self):
        for targets in ((FIRST, BASE), (SECOND, SECOND)):
            an = analyzer(program(targets))
            self.assertTrue(set(targets) <= set(an.discover()))
            self.assertTrue(set(targets) <= an.pointed)

    def test_positive_offsets_to_another_text_segment(self):
        img = program((0x102001, 0x102009))
        code = struct.pack('<2H', 0x2001, 0x4770) + bytes(4) + struct.pack('<2H', 0x2002, 0x4770)
        segment = image.Segment('module.text', 0x102000, code, len(code), False)
        img.segments.append(segment)
        img.texts.append(segment)
        img.index()
        self.assertTrue({0x102001, 0x102009} <= set(analyzer(img).discover()))

    def test_nonadjacent_writable_text_and_volatile_records_are_not_seeds(self):
        examples = [program(slots=(0, 8)), program(writable=True)]
        volatile = program()
        volatile.volatile.add(RECORD + 4)
        examples.append(volatile)
        embedded = program()
        embedded.texts.append(embedded.segments[1])
        examples.append(embedded)
        for img in examples:
            an = analyzer(img)
            an.funcs[BASE] = True
            self.assertEqual(an.relative_callbacks(), set())

    def test_invalid_or_misaligned_partner_rejects_whole_pair(self):
        for partner in (0, BASE + 0x82, RECORD, BASE + 0x201):
            self.assertEqual(set(analyzer(program((FIRST, partner))).discover()), {BASE})
        img = program()
        text = bytearray(img.text.data)
        struct.pack_into('<H', text, 0x80, 0xDE00)  # undefined instruction, not a callback entry
        img.text.data = bytes(text)
        self.assertEqual(set(analyzer(img).discover()), {BASE})

    def test_common_base_offsets_cannot_split_an_existing_function(self):
        img = program((BASE + 0xc0, BASE + 0xd0))
        text = bytearray(img.text.data)
        struct.pack_into('<4I', text, 0xc0, 0xE92D4000, 0xE3A00001, 0xE2800001, 0xE8BD8000)
        struct.pack_into('<4I', text, 0xd0, 0xE92D4000, 0xE3A00002, 0xE2800001, 0xE8BD8000)
        img.text.data = bytes(text)
        # A common-base table's second word resolves four bytes inside its real target if misread as self-relative.
        record = bytearray(img.segments[1].data)
        struct.pack_into('<I', record, 4, (BASE + 0xd0 - RECORD) & 0xffffffff)
        img.segments[1].data = bytes(record)
        for known in (False, True):
            an = analyzer(img)
            if known:
                an.extra.update((BASE + 0xc0, BASE + 0xd0))
            self.assertNotIn(BASE + 0xd4, an.discover())
            self.assertEqual(an.relative_callbacks(), set())

    def test_unknown_partner_inside_new_callback_is_not_a_separate_entry(self):
        an = analyzer(program((FIRST, FIRST + 2)))
        self.assertEqual(set(an.discover()), {BASE})

    def test_different_records_cannot_seed_an_interior_of_another_new_callback(self):
        for stack_free in (False, True):
            img = program((FIRST, SECOND, FIRST + 2, SECOND), slots=(0, 4, 16, 20))
            if stack_free:
                text = bytearray(img.text.data)
                struct.pack_into('<3H', text, 0x40, 0x2007, 0x2102, 0x4770)  # two leaf entries could otherwise share a body
                img.text.data = bytes(text)
            an = analyzer(img)
            self.assertEqual(set(an.discover()), {BASE, FIRST, SECOND})
            self.assertNotIn(FIRST + 2, an.pointed)

    def test_incomplete_and_over_limit_bodies_are_rejected(self):
        img = program((FIRST, BASE + 0x1ff))
        text = bytearray(img.text.data)
        struct.pack_into('<H', text, 0x1fe, 0x2001)  # falls outside text without returning
        img.text.data = bytes(text)
        self.assertEqual(set(analyzer(img).discover()), {BASE})
        img = program((BASE + 0xc0, SECOND), text_size=0xc0 + 20002 * 4)
        text = bytearray(img.text.data)
        for offset in range(0xc0, len(text) - 4, 4):
            struct.pack_into('<I', text, offset, 0xE1A00000)  # valid ARM instructions, but more than the exploration bound
        struct.pack_into('<I', text, len(text) - 4, 0xE12FFF1E)
        img.text.data = bytes(text)
        img.segments[1].addr = BASE + len(text) + 0x1000
        record = bytearray(img.segments[1].data)
        for i, target in enumerate((BASE + 0xc0, SECOND)):
            struct.pack_into('<I', record, i * 4, (target - (img.segments[1].addr + i * 4)) & 0xffffffff)
        img.segments[1].data = bytes(record)
        img.index()
        an = analyzer(img)
        an.funcs[BASE] = True
        self.assertEqual(an.relative_callbacks(), set())


if __name__ == '__main__':
    unittest.main()
