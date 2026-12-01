// Lua 5.4.7 (third_party/lua, MIT), the interpreter the DS Virtual Console menu's own scripts and data are in (vcmenu.cpp), as one
// translation unit of C++: its files include each other's headers by name, and compiled together they keep their statics to themselves,
// as Lua's own onelua.c does. Errors unwind with longjmp: the runtime is built without C++ exceptions. Only the libraries the menu's
// scripts use are here (no io, os, package or debug: the menu has no files or programs of its own to reach).
#include <climits>  // first: newlib's <limits.h> gives C++ no LLONG_MAX, which luaconf.h takes 64-bit integers from, and libstdc++'s does
#define LUA_USE_LONGJMP 1
#define LUA_CORE
#define LUA_LIB

#include "../../third_party/lua/lapi.c"
#include "../../third_party/lua/lcode.c"
#include "../../third_party/lua/lctype.c"
#include "../../third_party/lua/ldebug.c"
#include "../../third_party/lua/ldo.c"
#include "../../third_party/lua/ldump.c"
#include "../../third_party/lua/lfunc.c"
#include "../../third_party/lua/lgc.c"
#include "../../third_party/lua/llex.c"
#include "../../third_party/lua/lmem.c"
#include "../../third_party/lua/lobject.c"
#include "../../third_party/lua/lopcodes.c"
#include "../../third_party/lua/lparser.c"
#include "../../third_party/lua/lstate.c"
#include "../../third_party/lua/lstring.c"
#include "../../third_party/lua/ltable.c"
#include "../../third_party/lua/ltm.c"
#include "../../third_party/lua/lundump.c"
#include "../../third_party/lua/lvm.c"
#include "../../third_party/lua/lzio.c"
#include "../../third_party/lua/lauxlib.c"
#include "../../third_party/lua/lbaselib.c"
#include "../../third_party/lua/lcorolib.c"
#include "../../third_party/lua/lmathlib.c"
#include "../../third_party/lua/lstrlib.c"
#include "../../third_party/lua/ltablib.c"
#include "../../third_party/lua/lutf8lib.c"
