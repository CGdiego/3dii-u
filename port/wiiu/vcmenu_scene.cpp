// The DS Virtual Console menu's scene: see vcmenu_scene.h.
#include <climits>  // before Lua's headers (lua_all.cpp says why)

#include "vcmenu_scene.h"

#include <algorithm>
#include <cmath>
#include <cstring>

#include "../../third_party/lua/lauxlib.h"
#include "../../third_party/lua/lua.h"
#include "../../third_party/lua/lualib.h"

namespace vcmenu {
namespace {

// ---- reading data.lua's tables: the value of `key` in the table on the top of the stack, left on the stack by get(), popped by the rest
bool get(lua_State *L, const char *key) {
    if (!lua_istable(L, -1)) {
        lua_pushnil(L);
        return false;
    }
    lua_getfield(L, -1, key);
    if (lua_isnil(L, -1)) return false;
    return true;
}
double num(lua_State *L, const char *key, double def = 0) {
    get(L, key);
    const double v = lua_isnumber(L, -1) ? lua_tonumber(L, -1) : def;
    lua_pop(L, 1);
    return v;
}
bool flag(lua_State *L, const char *key, bool def) {
    get(L, key);
    const bool v = lua_isboolean(L, -1) ? lua_toboolean(L, -1) != 0 : def;
    lua_pop(L, 1);
    return v;
}
std::string str(lua_State *L, const char *key) {
    get(L, key);
    size_t n = 0;
    const char *s = lua_type(L, -1) == LUA_TSTRING ? lua_tolstring(L, -1, &n) : nullptr;
    std::string v = s ? std::string(s, n) : std::string();
    lua_pop(L, 1);
    return v;
}
// an array of up to n numbers into out
void nums(lua_State *L, const char *key, float *out, int n) {
    if (get(L, key) && lua_istable(L, -1))
        for (int i = 0; i < n; i++) {
            lua_rawgeti(L, -1, i + 1);
            if (lua_isnumber(L, -1)) out[i] = (float)lua_tonumber(L, -1);
            lua_pop(L, 1);
        }
    lua_pop(L, 1);
}
int anchor(const std::string &s) { return s == "Left" || s == "Top" ? -1 : s == "Right" || s == "Bottom" ? 1 : 0; }
}  // namespace

uint32_t next_code_point(const char *&s) {
    const unsigned char c = (unsigned char)*s++;
    if (c < 0x80) return c;
    int more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : c >= 0xC0 ? 1 : 0;
    uint32_t cp = c & (0x3F >> more);
    while (more-- > 0 && ((unsigned char)*s & 0xC0) == 0x80) cp = cp << 6 | ((unsigned char)*s++ & 0x3F);
    return cp;
}

const Glyph *Font::find(uint32_t cp) const {
    auto it = std::lower_bound(glyphs.begin(), glyphs.end(), cp, [](const auto &g, uint32_t c) { return g.first < c; });
    return it != glyphs.end() && it->first == cp ? &it->second : nullptr;
}
float Font::kern(uint32_t a, uint32_t b) const {
    const uint64_t k = (uint64_t)a << 32 | b;
    auto it = std::lower_bound(kernings.begin(), kernings.end(), k, [](const auto &p, uint64_t v) { return p.first < v; });
    return it != kernings.end() && it->first == k ? it->second : 0;
}

Scene::~Scene() {
    if (lua) lua_close(lua);
}

std::string Scene::text(const std::string &id) const {
    auto it = std::lower_bound(strings.begin(), strings.end(), id, [](const auto &p, const std::string &k) { return p.first < k; });
    return it != strings.end() && it->first == id ? it->second : id;
}

int Scene::find(const char *path) const {
    int at = 0;  // the root
    while (*path && at >= 0) {
        const char *end = strchr(path, '/');
        const std::string name = end ? std::string(path, end) : std::string(path);
        int found = -1;
        for (int c : nodes[at].children)
            if (nodes[c].name == name) {
                found = c;
                break;
            }
        at = found;
        path = end ? end + 1 : path + name.size();
    }
    return at;
}

Component *Scene::component(const std::string &id) {
    for (auto &n : nodes)
        for (auto &c : n.comps)
            if (c.id == id) return &c;
    return nullptr;
}

// the node on top of the stack and its children, into nodes; its index
int Scene::read_node(int parent) {
    lua_State *L = lua;
    const int index = (int)nodes.size();
    nodes.emplace_back();
    {
        Node &n = nodes.back();
        n.name = str(L, "name");
        n.enabled = flag(L, "enabled", true);
        n.category = (int)num(L, "category");
        nums(L, "transform", n.m, 6);
        n.parent = parent;
    }
    std::vector<Component> comps;
    if (get(L, "components") && lua_istable(L, -1)) {
        const int count = (int)lua_rawlen(L, -1);
        for (int i = 1; i <= count; i++) {
            lua_rawgeti(L, -1, i);
            Component c;
            const std::string type = str(L, "type");
            c.id = str(L, "id");
            c.enabled = flag(L, "enabled", true);
            c.layer = (int)num(L, "layer");
            c.width = (float)num(L, "width");
            c.height = (float)num(L, "height");
            nums(L, "color", c.color, 4);
            c.linear = num(L, "magFilterMode", 1) != 0;
            if (type == "sprite") {
                c.kind = Component::SPRITE;
                c.resource = str(L, "resourceId");
                c.repeat_x = (float)num(L, "repeatX", 1);
                c.repeat_y = (float)num(L, "repeatY", 1);
                for (auto &t : texture_ids)
                    if (t.first == c.resource) c.texture = t.second;
                if (c.texture >= 0) {
                    c.sw = (float)textures[c.texture].w;
                    c.sh = (float)textures[c.texture].h;
                }
            } else if (type == "sheet_sprite") {
                c.kind = Component::SHEET;
                const std::string sheet = str(L, "spriteSheet"), frame = str(L, "frame");
                for (auto &s : sheets)
                    if (s.id == sheet)
                        for (auto &f : s.slices)
                            if (f.first == frame) {
                                c.texture = s.texture;
                                c.sx = f.second[0], c.sy = f.second[1], c.sw = f.second[2], c.sh = f.second[3];
                            }
            } else if (type == "label") {
                c.kind = Component::LABEL;
                const std::string font = str(L, "fontResource"), t = str(L, "text");
                for (auto &f : font_ids)
                    if (f.first == font) c.font = f.second;
                c.text = !t.empty() && t[0] == '@' ? text(t.substr(1)) : t;
                c.h_anchor = anchor(str(L, "horizontalAnchor"));
                c.v_anchor = anchor(str(L, "verticalAnchor"));
                c.align = anchor(str(L, "alignment"));
                c.wrap = flag(L, "wordWrap", false);
                c.wrap_width = (float)num(L, "wrapWidth");
                c.shadow = flag(L, "has_shadow", false);
                c.shadow_dx = (float)num(L, "shadowoffsetx");
                c.shadow_dy = (float)num(L, "shadowoffsety");
                nums(L, "shadowcolor", c.shadow_color, 4);
                nums(L, "gradientcolortop", c.grad_top, 4);
                nums(L, "gradientcolorbottom", c.grad_bottom, 4);
            } else if (type == "script") {
                c.script = str(L, "scriptType");
                if (get(L, "properties") && lua_istable(L, -1)) {
                    lua_pushnil(L);
                    while (lua_next(L, -2)) {
                        if (lua_type(L, -2) == LUA_TSTRING && lua_istable(L, -1)) {
                            const std::string link = str(L, "linkId");
                            if (!link.empty()) c.links.emplace_back(lua_tostring(L, -2), link);
                        }
                        lua_pop(L, 1);
                    }
                }
                lua_pop(L, 1);
            } else if (type == "camera") {
                const uint32_t mask = (uint32_t)num(L, "categoryMask");
                Camera &cam = str(L, "targetScreen") == "Bottom" ? drc : tv;
                cam.node = index;
                cam.mask = mask;
                cam.ref_w = &cam == &tv ? 1280.0f : 854.0f;
                cam.ref_h = &cam == &tv ? 720.0f : 480.0f;
            }
            comps.push_back(std::move(c));
            lua_pop(L, 1);
        }
    }
    lua_pop(L, 1);
    nodes[index].comps = std::move(comps);
    if (get(L, "children") && lua_istable(L, -1)) {
        const int count = (int)lua_rawlen(L, -1);
        for (int i = 1; i <= count; i++) {
            lua_rawgeti(L, -1, i);
            const int child = read_node(index);
            nodes[index].children.push_back(child);
            lua_pop(L, 1);
        }
    }
    lua_pop(L, 1);
    return index;
}

bool Scene::load(const std::string &data, const std::string &language) {
    lua = luaL_newstate();
    if (!lua) return why = "no memory for Lua", false;
    lua_State *L = lua;
    // the libraries lua_all.cpp has: no io, os, package or debug
    const struct {
        const char *name;
        lua_CFunction open;
    } libs[] = {{LUA_GNAME, luaopen_base}, {LUA_COLIBNAME, luaopen_coroutine}, {LUA_TABLIBNAME, luaopen_table}, {LUA_STRLIBNAME, luaopen_string},
                {LUA_MATHLIBNAME, luaopen_math}, {LUA_UTF8LIBNAME, luaopen_utf8}};
    for (const auto &lib : libs) {
        luaL_requiref(L, lib.name, lib.open, 1);
        lua_pop(L, 1);
    }
    if (luaL_loadbuffer(L, data.data(), data.size(), "=data.lua") != LUA_OK || lua_pcall(L, 0, 1, 0) != LUA_OK) {
        why = std::string("data.lua: ") + (lua_tostring(L, -1) ? lua_tostring(L, -1) : "?");
        return false;
    }
    if (!lua_istable(L, -1) || num(L, "version") != 1) return why = "a pack of another version", false;
    lua_pushvalue(L, -1);
    lua_setglobal(L, "VCMENU_DATA");

    // pictures by their original path, and the resource ids that name them
    std::vector<std::pair<std::string, int>> by_path;
    if (get(L, "textures") && lua_istable(L, -1)) {
        lua_pushnil(L);
        while (lua_next(L, -2)) {
            Texture t;
            t.file = str(L, "file");
            t.w = (uint32_t)num(L, "w");
            t.h = (uint32_t)num(L, "h");
            t.format = (uint32_t)num(L, "format");
            by_path.emplace_back(lua_tostring(L, -2), (int)textures.size());
            textures.push_back(t);
            lua_pop(L, 1);
        }
    }
    lua_pop(L, 1);
    auto texture_at = [&](const std::string &path) {
        for (auto &p : by_path)
            if (p.first == path) return p.second;
        return -1;
    };

    if (!get(L, "files") || !lua_istable(L, -1)) return why = "no files", false;
    // the strings: this language's, then the default file's for what it lacks
    for (const std::string &file : {"/strings/" + language + "/strings.json", std::string("/strings/strings.json")}) {
        if (get(L, file.c_str()) && get(L, "strings") && lua_istable(L, -1)) {  // id -> text
            const size_t had = strings.size();
            lua_pushnil(L);
            while (lua_next(L, -2)) {
                const char *k = lua_type(L, -2) == LUA_TSTRING ? lua_tostring(L, -2) : nullptr, *v = lua_tostring(L, -1);
                // this language's first: the default only fills gaps (binary search over what came before, which is sorted)
                if (k && v && !std::binary_search(strings.begin(), strings.begin() + had, std::make_pair(std::string(k), std::string()),
                                                  [](const auto &a, const auto &b) { return a.first < b.first; }))
                    strings.emplace_back(k, v);
                lua_pop(L, 1);
            }
        }
        lua_pop(L, 2);
        std::sort(strings.begin(), strings.end());
    }
    // resources: textures, sheets, fonts
    if (get(L, "/dependencies.json") && get(L, "resources") && lua_istable(L, -1)) {
        const int count = (int)lua_rawlen(L, -1);
        for (int i = 1; i <= count; i++) {
            lua_rawgeti(L, -1, i);
            const std::string id = str(L, "id"), type = str(L, "type"), path = str(L, "path");
            lua_pop(L, 1);
            if (type == "texture") {
                const int t = texture_at(path);
                if (t >= 0) texture_ids.emplace_back(id, t);
            } else if (type == "sprite_sheet" || type == "font") {
                lua_pushvalue(L, -3);  // files
                if (get(L, path.c_str()) && type == "sprite_sheet") {
                    Sheet s;
                    s.id = id;
                    std::string png = path.substr(0, path.rfind('.')) + ".png";
                    s.texture = texture_at(png);
                    get(L, "texture");
                    s.tw = (float)num(L, "width");
                    s.th = (float)num(L, "height");
                    lua_pop(L, 1);
                    if (get(L, "slices") && lua_istable(L, -1)) {
                        lua_pushnil(L);
                        while (lua_next(L, -2)) {
                            s.slices.emplace_back();
                            s.slices.back().first = lua_tostring(L, -2);
                            for (int k = 0; k < 4; k++) {
                                lua_rawgeti(L, -1, k + 1);
                                s.slices.back().second[k] = (float)lua_tonumber(L, -1);
                                lua_pop(L, 1);
                            }
                            lua_pop(L, 1);
                        }
                    }
                    lua_pop(L, 1);
                    if (s.texture >= 0) sheets.push_back(std::move(s));
                } else if (lua_istable(L, -1)) {  // a font: its common block, pages and glyphs
                    Font f;
                    get(L, "common");
                    f.line_height = (float)num(L, "lineHeight");
                    f.base = (float)num(L, "base");
                    lua_pop(L, 1);
                    const std::string dir = path.substr(0, path.rfind('/') + 1);
                    if (get(L, "pages") && lua_istable(L, -1)) {
                        const int pages = (int)lua_rawlen(L, -1);
                        for (int p = 1; p <= pages; p++) {
                            lua_rawgeti(L, -1, p);
                            std::string name = lua_tostring(L, -1) ? lua_tostring(L, -1) : "";
                            lua_pop(L, 1);
                            int t = texture_at(dir + name);
                            if (t < 0) {  // the page's name in another case than its file's
                                for (auto &c : name) c = (char)tolower((unsigned char)c);
                                for (auto &bp : by_path) {
                                    std::string lower = bp.first;
                                    for (auto &c : lower) c = (char)tolower((unsigned char)c);
                                    if (lower == dir + name) t = bp.second;
                                }
                            }
                            f.pages.push_back(t);
                        }
                    }
                    lua_pop(L, 1);
                    if (get(L, "chars") && lua_istable(L, -1)) {
                        lua_pushnil(L);
                        while (lua_next(L, -2)) {
                            Glyph g{(float)num(L, "x"), (float)num(L, "y"), (float)num(L, "w"), (float)num(L, "h"),
                                    (float)num(L, "xo"), (float)num(L, "yo"), (float)num(L, "xa"), (int)num(L, "page")};
                            f.glyphs.emplace_back((uint32_t)lua_tointeger(L, -2), g);
                            lua_pop(L, 1);
                        }
                    }
                    lua_pop(L, 1);
                    if (get(L, "kernings") && lua_istable(L, -1)) {
                        const int count2 = (int)lua_rawlen(L, -1);
                        for (int k = 1; k <= count2; k++) {
                            lua_rawgeti(L, -1, k);
                            lua_rawgeti(L, -1, 1);
                            lua_rawgeti(L, -2, 2);
                            lua_rawgeti(L, -3, 3);
                            f.kernings.emplace_back((uint64_t)lua_tointeger(L, -3) << 32 | (uint32_t)lua_tointeger(L, -2), (float)lua_tonumber(L, -1));
                            lua_pop(L, 4);
                        }
                    }
                    lua_pop(L, 1);
                    std::sort(f.glyphs.begin(), f.glyphs.end(), [](const auto &a, const auto &b) { return a.first < b.first; });
                    std::sort(f.kernings.begin(), f.kernings.end());
                    font_ids.emplace_back(id, (int)fonts.size());
                    fonts.push_back(std::move(f));
                }
                lua_pop(L, 2);  // the file, files
            }
        }
    }
    lua_pop(L, 2);
    if (!get(L, "/defaultscene.scene") || !get(L, "rootWorldNode")) return why = "no scene", false;
    read_node(-1);
    lua_pop(L, 3);  // the scene, files, the data
    if (tv.node < 0 || drc.node < 0) return why = "the scene has no camera for the TV or the GamePad", false;
    return true;
}

void Scene::at_rest() {
    // the settings page and anything over the whole screen stay off until something opens them
    for (const char *off : {"settings_page", "overlapping_screens", "occulting_black_sprite"})
        if (int n = find(off); n >= 0) nodes[n].enabled = false;
    // a button shows its idle look: the components its script links to as its other looks are off
    for (auto &n : nodes)
        for (auto &c : n.comps) {
            if (c.script != "GUIButton") continue;
            for (auto &l : c.links)
                if (l.first == "focusedVisual" || l.first == "pressedVisual" || l.first == "disabledVisual")
                    if (Component *v = component(l.second)) v->enabled = false;
            for (auto &l : c.links)
                if (l.first == "idleVisual")
                    if (Component *v = component(l.second)) v->enabled = true;
        }
}

namespace {
void mul(const float *a, const float *b, float *out) {  // out = a then b: a's frame holds b
    out[0] = a[0] * b[0] + a[1] * b[3];
    out[1] = a[0] * b[1] + a[1] * b[4];
    out[2] = a[0] * b[2] + a[1] * b[5] + a[2];
    out[3] = a[3] * b[0] + a[4] * b[3];
    out[4] = a[3] * b[1] + a[4] * b[4];
    out[5] = a[3] * b[2] + a[4] * b[5] + a[5];
}
}  // namespace

// a label's lines: words wrapped at its width, each line's glyphs placed, aligned and anchored at the node's origin
void Scene::label(const Component &c, const float *wm, float sx, float sy, float ox, float oy, std::vector<Quad> &out) const {
    if (c.font < 0 || c.text.empty()) return;
    const Font &f = fonts[c.font];
    // the lines, in the font's pixels
    struct Line {
        std::string text;
        float width;
    };
    std::vector<Line> lines;
    auto width_of = [&](const std::string &s) {
        float w = 0;
        uint32_t prev = 0;
        for (const char *p = s.c_str(); *p;) {
            const uint32_t cp = next_code_point(p);
            if (const Glyph *g = f.find(cp)) w += g->xa + (prev ? f.kern(prev, cp) : 0);
            prev = cp;
        }
        return w;
    };
    size_t start = 0;
    const std::string &t = c.text;
    while (start <= t.size()) {
        size_t nl = t.find('\n', start);
        if (nl == std::string::npos) nl = t.size();
        std::string para = t.substr(start, nl - start);
        if (!para.empty() && para.back() == '\r') para.pop_back();
        if (c.wrap && c.wrap_width > 0) {  // greedy, at spaces
            std::string line;
            size_t i = 0;
            while (i <= para.size()) {
                size_t sp = para.find(' ', i);
                if (sp == std::string::npos) sp = para.size();
                const std::string word = para.substr(i, sp - i);
                const std::string tried = line.empty() ? word : line + " " + word;
                if (!line.empty() && width_of(tried) > c.wrap_width) {
                    lines.push_back({line, width_of(line)});
                    line = word;
                } else {
                    line = tried;
                }
                i = sp + 1;
            }
            lines.push_back({line, width_of(line)});
        } else {
            lines.push_back({para, width_of(para)});
        }
        start = nl + 1;
    }
    float widest = 0;
    for (auto &l : lines) widest = std::max(widest, l.width);
    const float block_h = f.line_height * lines.size();
    // the block's top left in the node's frame (y down from the block's top): anchored at the origin
    const float left = c.h_anchor < 0 ? 0 : c.h_anchor > 0 ? -widest : -widest / 2;
    const float top = c.v_anchor < 0 ? 0 : c.v_anchor > 0 ? -block_h : -block_h / 2;
    const float px = wm[2] * sx + ox, py = oy - wm[5] * sy;  // the node's origin on the target
    const float kx = wm[0] * sx, ky = wm[4] * sy;            // a font pixel's size on the target
    for (int pass = c.shadow ? 0 : 1; pass < 2; pass++) {
        const bool shadow = pass == 0;
        const float dx = shadow ? c.shadow_dx * sx : 0, dy = shadow ? -c.shadow_dy * sy : 0;
        for (size_t li = 0; li < lines.size(); li++) {
            const Line &l = lines[li];
            float x = left + (c.align < 0 ? 0 : c.align > 0 ? widest - l.width : (widest - l.width) / 2);
            const float y = top + li * f.line_height;
            uint32_t prev = 0;
            for (const char *p = l.text.c_str(); *p;) {
                const uint32_t cp = next_code_point(p);
                const Glyph *g = f.find(cp);
                if (!g) continue;
                if (prev) x += f.kern(prev, cp);
                prev = cp;
                if (g->w > 0 && g->h > 0 && g->page >= 0 && g->page < (int)f.pages.size() && f.pages[g->page] >= 0) {
                    const Texture &tex = textures[f.pages[g->page]];
                    // the gradient runs over the line's height: the glyph in strips, each its share of it
                    const bool flat = shadow || memcmp(c.grad_top, c.grad_bottom, sizeof c.grad_top) == 0;
                    const int strips = flat ? 1 : 4;
                    for (int s = 0; s < strips; s++) {
                        const float a0 = (float)s / strips, a1 = (float)(s + 1) / strips;
                        Quad q;
                        q.texture = f.pages[g->page];
                        q.x0 = px + dx + (x + g->xo) * kx;
                        q.x1 = q.x0 + g->w * kx;
                        q.y0 = py + dy + (y + g->yo + g->h * a0) * ky;
                        q.y1 = py + dy + (y + g->yo + g->h * a1) * ky;
                        q.u0 = g->x / tex.w;
                        q.u1 = (g->x + g->w) / tex.w;
                        q.v0 = (g->y + g->h * a0) / tex.h;
                        q.v1 = (g->y + g->h * a1) / tex.h;
                        if (shadow) {
                            q.r = c.shadow_color[0], q.g = c.shadow_color[1], q.b = c.shadow_color[2], q.a = c.shadow_color[3] * c.color[3];
                        } else {
                            const float mid = (g->yo + g->h * (a0 + a1) / 2) / std::max(1.0f, f.line_height);  // down the line, 0 to 1
                            float grad[4];
                            for (int k = 0; k < 4; k++) grad[k] = c.grad_top[k] + (c.grad_bottom[k] - c.grad_top[k]) * std::clamp(mid, 0.0f, 1.0f);
                            q.r = c.color[0] * grad[0], q.g = c.color[1] * grad[1], q.b = c.color[2] * grad[2], q.a = c.color[3] * grad[3];
                        }
                        out.push_back(q);
                    }
                }
                x += g->xa;
            }
        }
    }
}

void Scene::draw(const Camera &camera, float w, float h, const float top[4], const float bottom[4], std::vector<Quad> &out) {
    // where everything is, and what's on: parents before children (they come first in nodes)
    std::vector<char> on(nodes.size());
    for (size_t i = 0; i < nodes.size(); i++) {
        Node &n = nodes[i];
        if (n.parent < 0) {
            memcpy(n.world, n.m, sizeof n.world);
            on[i] = n.enabled;
        } else {
            mul(nodes[n.parent].world, n.m, n.world);
            on[i] = on[n.parent] && n.enabled;
        }
    }
    // the camera: world to the target's pixels
    const float *cw = nodes[camera.node].world;
    const float sx = w / camera.ref_w / cw[0], sy = h / camera.ref_h / cw[4];  // a world unit's size on the target
    const float ox = w / 2 - cw[2] * sx, oy = h / 2 + cw[5] * sy;               // the world's origin on the target
    struct Item {
        int layer, order;
        int node;
        const Component *c;
    };
    std::vector<Item> items;
    int order = 0;
    for (size_t i = 0; i < nodes.size(); i++) {
        if (!on[i] || !(camera.mask >> nodes[i].category & 1)) continue;
        for (const auto &c : nodes[i].comps)
            if (c.enabled && (c.kind == Component::SPRITE || c.kind == Component::SHEET || c.kind == Component::LABEL))
                items.push_back({c.layer, order++, (int)i, &c});
    }
    std::stable_sort(items.begin(), items.end(), [](const Item &a, const Item &b) { return a.layer < b.layer; });
    for (const Item &it : items) {
        const Node &n = nodes[it.node];
        const Component &c = *it.c;
        if (c.kind == Component::LABEL) {
            label(c, n.world, sx, sy, ox, oy, out);
            continue;
        }
        Quad q;
        q.r = c.color[0], q.g = c.color[1], q.b = c.color[2], q.a = c.color[3];
        q.linear = c.linear;
        // the game's screens: the scripts size these placeholders to the layout (layouts.lua); here they go where the caller says
        const Texture *t = c.texture >= 0 ? &textures[c.texture] : nullptr;
        const bool top_ph = t && t->file.find("screen_up_ph") != std::string::npos, bottom_ph = t && t->file.find("screen_bottom_ph") != std::string::npos;
        const bool screens = n.parent >= 0 && (nodes[n.parent].name == "screens" || nodes[n.parent].name == "overlapping_screens");
        if (screens && (top_ph || bottom_ph)) {
            const float *r = top_ph ? top : bottom;
            if (r[2] <= 0) continue;
            q.screen = top_ph ? 0 : 1;
            q.x0 = r[0], q.y0 = r[1], q.x1 = r[0] + r[2], q.y1 = r[1] + r[3];
            q.u0 = q.v0 = 0, q.u1 = q.v1 = 1;
            out.push_back(q);
            continue;
        }
        const float cx = n.world[2] * sx + ox, cy = oy - n.world[5] * sy;
        const float hw = c.width * n.world[0] * sx / 2, hh = c.height * n.world[4] * sy / 2;
        q.x0 = cx - hw, q.x1 = cx + hw, q.y0 = cy - hh, q.y1 = cy + hh;
        if (top_ph || bottom_ph) {  // a button's picture of the game: the screen itself
            q.screen = top_ph ? 0 : 1;
            q.u0 = q.v0 = 0, q.u1 = q.v1 = 1;
            out.push_back(q);
            continue;
        }
        if (!t) continue;
        q.texture = c.texture;
        if (c.kind == Component::SHEET) {
            q.u0 = c.sx / t->w, q.v0 = c.sy / t->h, q.u1 = (c.sx + c.sw) / t->w, q.v1 = (c.sy + c.sh) / t->h;
        } else {
            q.u0 = q.v0 = 0, q.u1 = c.repeat_x, q.v1 = c.repeat_y;
            q.repeat = c.repeat_x != 1 || c.repeat_y != 1;
        }
        out.push_back(q);
    }
}

}  // namespace vcmenu
