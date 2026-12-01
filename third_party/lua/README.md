# Lua 5.4.7

The `src` folder of https://www.lua.org/ftp/lua-5.4.7.tar.gz (SHA-256 `9fbf5e28ef86c69858f6d3d34eccc32e911c1a28b4120ff3e84aaa70cfbf1e30`,
as lua.org lists it), unchanged, without the two programs (`lua.c`, `luac.c`) and the Makefile. MIT licence: the notice is at the end of
`lua.h` and in `THIRD_PARTY_LICENSES.md`.

`port/wiiu/lua_all.cpp` builds it into the Wii U runtime as one file of C++, for the DS Virtual Console menu's scripts and data
(`port/wiiu/vcmenu_scene.cpp`).
