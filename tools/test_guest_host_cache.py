"""Exercise the Wii U thread-block reuse policy using the production callbacks."""
from pathlib import Path
import subprocess
import sys
import tempfile

from test_vertex_cache import function

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/win'))
import build3ds


def main():
    source = (ROOT / 'third_party/3dsrecomp/runtime/kernel.cpp').read_text()
    cached = source[source.index('static std::atomic<GuestHost *> idle_guest_host'):
                    source.index('static int guest_entry', source.index('idle_guest_host'))]
    acquire = function(source, 'static GuestHost *acquire_guest_host()')
    fixture = r'''
#include <atomic>
#include <cassert>
#include <cstdlib>
struct OSThread {};
struct GuestHost { OSThread os; };
int allocated, freed;
namespace mem {
void *host_alloc(unsigned, unsigned n) { ++allocated; return std::malloc(n); }
void host_free(void *p) { ++freed; std::free(p); }
}
''' + cached + acquire + r'''
int main() {
    auto *first = acquire_guest_host();
    auto *second = acquire_guest_host();
    assert(first && second && first != second && allocated == 2);
    release_guest_host(&first->os, nullptr);
    release_guest_host(&second->os, nullptr);
    assert(freed == 1);
    for (int i = 0; i < 100; ++i) {
        auto *reused = acquire_guest_host();
        assert(reused == first && allocated == 2);
        release_guest_host(&reused->os, nullptr);
    }
    mem::host_free(acquire_guest_host());
    assert(freed == allocated);
}
'''
    with tempfile.TemporaryDirectory() as folder:
        cpp, exe = Path(folder) / 'cache.cpp', Path(folder) / 'cache.exe'
        cpp.write_text(fixture)
        subprocess.run([*build3ds.HOST_CXX, '-std=c++20', '-static', str(cpp), '-lpthread', '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    main()
