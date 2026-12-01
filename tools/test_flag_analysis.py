"""A late flag read flows through split entries, direct calls and fallthroughs."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'third_party/3dsrecomp'))
from tools.recomp import gen
from tools.recomp.ins import B, CALL, JMP, OP, Ins


def main():
    bodies = {}

    def function(start, *ops):
        body = {}
        for n, (kind, target, cond) in enumerate(ops):
            addr = start + 4 * n
            ins = Ins(addr, 4, 0, 0)
            ins.kind, ins.target, ins.cond = kind, target, cond
            ins.link = addr + 4
            body[addr] = ins
        bodies[start] = body

    neutral, ret = (OP, 0, 14), (JMP, 0, 14)
    function(0x100, (CALL, 0x120, 14), *([neutral] * 5), (B, 0x160, 14))
    function(0x120, (B, 0x140, 14))
    function(0x140, neutral)
    function(0x144, ret)
    function(0x160, (B, 0x180, 14))
    function(0x180, *([neutral] * 5), (OP, 0, 0), ret)
    for addr in range(0x1000, 0x1100, 4):
        function(addr, ret)

    class Analyzer:
        funcs = dict.fromkeys(bodies, True)

        def __init__(self):
            self.explored = Counter()
            self.decoded = {addr: ins for body in bodies.values() for addr, ins in body.items()}

        def explore(self, key):
            self.explored[key] += 1
            return bodies[key], True

        def decode(self, addr, th):
            assert not th
            return self.decoded.get(addr)

    analyzer = Analyzer()
    emitter = gen.Emitter(analyzer, None)
    with redirect_stdout(StringIO()):
        emitter.find_flag_returning(sorted(bodies))
    assert emitter.flag_returning == {0x120, 0x140, 0x144}, emitter.flag_returning
    assert emitter.flag_reading_entries == {0x120, 0x140, 0x144, 0x160, 0x180}, emitter.flag_reading_entries
    assert all(analyzer.explored[addr] == 2 for addr in range(0x1000, 0x1100, 4)), analyzer.explored
    print('flag analysis propagates through calls and tails without rescanning unrelated functions')


if __name__ == '__main__':
    main()
