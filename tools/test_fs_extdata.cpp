// Exercise the real filesystem service in an empty temporary directory, without game files.
#include <cassert>
#include <cstdarg>
#include <cstdlib>
#include <fstream>
#include "../third_party/3dsrecomp/runtime/services/fs.cpp"

u8 *g_mem;
int g_verbose;
u64 g_frame;
GameInfo g_game;
std::string g_save_base;
void rt_log(const char *, ...) {}
[[noreturn]] void rt_fatal(const char *, ...) { abort(); }
void cloud_save_written() {}
namespace stacks { void save_written(const std::string &) {} }
namespace kernel {
u64 g_missing_system_archive;
void gsp_cpu_wrote(u32, u32) { assert(false); }
const std::vector<std::array<u8, 0x60>> &console_miis(int *) { assert(false); static const std::vector<std::array<u8, 0x60>> empty; return empty; }
u16 mii_crc16(const u8 *, size_t) { assert(false); return 0; }
void run_blocked(Lock &, const std::function<void()> &) { assert(false); }
void sleep_current(u64, Lock &) { assert(false); }
void register_service(std::shared_ptr<Service>) {}
void Service::unimplemented(IPC &, bool) { assert(false && "unexpected unimplemented filesystem command"); }
Handle new_session(std::shared_ptr<Service>) { assert(false); return 0; }
int IPC::handles(int, std::initializer_list<ObjPtr>, bool) { assert(false); return 0; }
void IPC::static_desc(int, int, u32) { assert(false); }
u32 IPC::static_buffer(int, u32 *) const { assert(false); return 0; }
}

static void call(kernel::FsUser &service, u32 header, std::initializer_list<u32> words, u32 result = 0) {
    memset(gptr(0x1000), 0, 256);
    w32(0x1000, header);
    int i = 1;
    for (u32 word : words) w32(0x1000 + 4 * i++, word);
    kernel::IPC ipc(nullptr, 0x1000, nullptr);
    service.handle(ipc);
    assert(r32(0x1004) == result);
}

static void format(const std::string &dir, std::initializer_list<u32> expected) {
    assert(fsys::is_directory(dir));
    std::ifstream input(dir + ".format", std::ios::binary);
    assert(input);
    for (u32 value : expected) {
        u32 actual = 0;
        input.read((char *)&actual, sizeof actual);
        assert(input && actual == value);
    }
}

static void extdata(kernel::FsUser &service) {
    const std::string legacy = kernel::save_root() + "/extdata/0000000000000042";
    const std::string modern = kernel::save_root() + "/extdata/1234567800000042";
    const u32 descriptor = (0x40 << 4) | 0xA, pointer = 0x6000;
    call(service, 0x08300182, {1, 0x42, 0, 0x40, 2, 3, descriptor, pointer});
    format(legacy, {~0u, 2, 3, 0});
    assert(r32(0x1000) == 0x08300042 && r32(0x1008) == descriptor && r32(0x100c) == pointer);
    call(service, 0x08510242, {1, 0x42, 0x12345678, 0, 4, 5, 0x1000, 0, 0x40, descriptor, pointer});
    format(modern, {0, 4, 5, 0});
    // The legacy request has no high ID: a stale third word cannot select another archive.
    call(service, 0x08350080, {1, 0x42, 0x12345678});
    assert(!fsys::exists(legacy) && !fsys::exists(legacy + ".format"));
    assert(fsys::is_directory(modern));
    call(service, 0x08520100, {1, 0x42, 0x12345678, 0});
    assert(!fsys::exists(modern) && !fsys::exists(modern + ".format"));
    puts("filesystem extdata: legacy/modern creates, quotas, mapped reply and isolated deletes passed");
}

static constexpr u32 slot = 0x1000, lo = 0x01230a67, hi = 0x89abcdef;

static void get_value(kernel::FsUser &service, u32 slot, bool exists, u32 lo = 0, u32 hi = 0, u32 result = 0) {
    // Stale IPC words must be overwritten even on a missing value or a host error.
    call(service, 0x086f0040, {slot, ~0u, ~0u, ~0u, ~0u}, result);
    assert(r32(0x1000) == 0x086f0140 && r32(0x1008) == exists && r32(0x100c) == 0);
    assert(r32(0x1010) == lo && r32(0x1014) == hi);
}

static void set_value(kernel::FsUser &service, u32 slot, u32 lo, u32 hi, u32 result = 0) {
    call(service, 0x086e00c0, {slot, lo, hi}, result);
    assert(r32(0x1000) == 0x086e0040);
}

static void secure_values(kernel::FsUser &service, const std::string &phase) {
    const auto root = kernel::save_root();
    const auto data = root + "/savedata", dir = data + ".secure", value_file = dir + "/00001000";
    if (phase == "write") {
        // A save created before these commands were implemented has no metadata.
        assert(fsys::create_directories(data));
        std::ofstream(data + "/legacy.sav") << "save";
        get_value(service, slot, false);
        assert(!fsys::exists(dir));
        set_value(service, slot, 12, 34);
        set_value(service, slot, lo, hi);
        set_value(service, slot + 1, 0, 0);
        assert(fsys::file_size(data + "/legacy.sav") == 4);
        assert(std::distance(fsys::directory_iterator(data), fsys::directory_iterator{}) == 1);

        // Inspect the canonical bytes independently of the runtime's read path.
        std::ifstream input(value_file, std::ios::binary);
        const std::string bytes{std::istreambuf_iterator<char>(input), {}};
        assert(bytes == std::string("\x67\x0a\x23\x01\xef\xcd\xab\x89", 8));
        return;
    }

    assert(phase == "reopen");
    get_value(service, slot, true, lo, hi);
    get_value(service, slot + 1, true);
    get_value(service, slot + 2, false);
    call(service, 0x080c00c2, {4, 1, 0, 2, 0});
    const u32 archive = r32(0x1008);
    const char traversal[] = "/../savedata.secure/00001000";
    memcpy(gptr(0x6000), traversal, sizeof traversal);
    call(service, 0x080400c2, {0, archive, 0, 3, sizeof traversal, 2, 0x6000}, kernel::ERR_FILE_NOT_FOUND);
    get_value(service, slot, true, lo, hi);
    call(service, 0x080e0080, {archive, 0});

    ++g_game.program_id;
    get_value(service, slot, false);
    set_value(service, slot, 1, 2);
    --g_game.program_id;
    const auto save_base = g_save_base;
    g_save_base += "/other-user";
    get_value(service, slot, false);
    set_value(service, slot, 3, 4);
    g_save_base = save_base;
    get_value(service, slot, true, lo, hi);

    // An interrupted replacement can still read the last published value.
    fsys::remove(value_file + ".old");
    fsys::rename(value_file, value_file + ".old");
    get_value(service, slot, true, lo, hi);
    set_value(service, slot, hi, lo);
    get_value(service, slot, true, hi, lo);

    const auto malformed = dir + "/00001002";
    std::ofstream(malformed) << "short";
    get_value(service, slot + 2, false, 0, 0, kernel::ERR_IO);
    fsys::remove(malformed);
    assert(fsys::create_directory(malformed));
    set_value(service, slot + 2, 9, 9, kernel::ERR_IO);
    assert(fsys::is_directory(malformed));
    get_value(service, slot, true, hi, lo);

    const auto parked = dir + ".format-old";
    std::ofstream(data + "/keep.sav") << "save";
    std::ofstream(parked) << "block sidecar move";
    call(service, 0x080f0180, {1, 2, 3, 0, 0, 0}, kernel::ERR_IO);
    assert(fsys::file_size(data + "/keep.sav") == 4);
    get_value(service, slot, true, hi, lo);
    assert(fsys::remove(parked));
    call(service, 0x080f0180, {1, 2, 3, 0, 0, 0});
    get_value(service, slot, false);
    get_value(service, slot + 1, false);
    assert(fsys::is_directory(data) && fsys::is_empty(data) && !fsys::exists(dir));
    set_value(service, slot, lo, hi);
    call(service, 0x084c0242, {4, 1, 0, 1, 2, 3, 0, 0, 0, 2, 0});
    get_value(service, slot, false);
    ++g_game.program_id;
    get_value(service, slot, true, 1, 2);
    --g_game.program_id;
    g_save_base += "/other-user";
    get_value(service, slot, true, 3, 4);

    ++g_game.program_id;
    const auto blocked = kernel::save_root() + "/savedata";
    assert(fsys::create_directories(blocked));
    std::ofstream(blocked + "/keep.sav") << "save";
    std::ofstream(blocked + ".secure") << "not a directory";
    get_value(service, slot, false, 0, 0, kernel::ERR_IO);
    set_value(service, slot, lo, hi, kernel::ERR_IO);
    call(service, 0x080f0180, {1, 2, 3, 0, 0, 0}, kernel::ERR_IO);
    assert(fsys::file_size(blocked + "/keep.sav") == 4);
    puts("filesystem secure values: IPC layouts, restart, endian, legacy saves, title/user/slot isolation, overwrite, errors and format passed");
}

int main(int argc, char **argv) {
    assert(argc == 2 || argc == 3);
    const fsys::path root = fsys::absolute(argv[1]);
    assert(fsys::is_directory(root));
    g_save_base = root.string();
    g_game.program_id = 0x0004000000001234;
    g_mem = (u8 *)calloc(1, 0x200000);
    assert(g_mem);
    kernel::FsUser service("fs:USER");
    if (argc == 2) {
        assert(fsys::is_empty(root));
        extdata(service);
    } else {
        secure_values(service, argv[2]);
    }
    free(g_mem);
}
