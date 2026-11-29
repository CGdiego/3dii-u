// The DS Virtual Console menu's scene (builder/vcmenu.py makes the pack from the player's own copy): its nodes, sprites and labels as the
// pack's data.lua describes them, and what a camera sees of them as quads, nearest last. Only arithmetic and Lua: vcmenu.cpp draws the quads
// with GX2 on the console, and tools/test_vcmenu_scene.cpp on a PC into a picture.
//
// The scene's world: x to the right from the middle, y up from the top edge of a 1280x720 screen (the TV camera sits at (0, -360)).
// A node's transform is [a, b, tx, c, d, ty]; a component's layer orders the drawing across the whole scene, the tree's order within one.
// Categories: a node draws for a camera whose mask has bit (1 << category).
#pragma once
#include <cstdint>
#include <string>
#include <vector>

struct lua_State;

namespace vcmenu {

struct Texture {
    std::string file;  // in the pack: tex/<name>.tex
    uint32_t w = 0, h = 0, format = 0;
};

// one textured rectangle on the target, in its pixels: the texture (or a game screen) mapped onto it, times the colour
struct Quad {
    int texture = -1;  // into Scene::textures; -1: none (a game screen, or a plain colour)
    int screen = -1;   // 0 the top screen, 1 the bottom one, drawn as the game shows it
    float x0, y0, x1, y1;
    float u0, v0, u1, v1;
    float r, g, b, a;
    bool repeat = false;  // the texture tiles (u, v past 1)
    bool linear = true;   // filtered (min/magFilterMode 1)
};

struct Component {
    enum Kind { SPRITE, SHEET, LABEL, OTHER } kind = OTHER;
    std::string id;
    bool enabled = true;
    int layer = 0;
    float width = 0, height = 0;
    float color[4] = {1, 1, 1, 1};
    // sprites: the texture and the part of it, in texels
    int texture = -1;
    float sx = 0, sy = 0, sw = 0, sh = 0;  // a sheet's slice; a sprite's whole texture
    float repeat_x = 1, repeat_y = 1;
    bool linear = true;
    std::string resource;  // a sprite's resource id (placeholders: where the game's screens go)
    // labels
    int font = -1;
    std::string text;  // as it shows: a string id already looked up
    int h_anchor = 0, v_anchor = 0;  // -1 left/top, 0 centre, 1 right/bottom
    int align = 0;                   // -1 left, 0 centre, 1 right
    bool wrap = false;
    float wrap_width = 0;
    bool shadow = false;
    float shadow_dx = 0, shadow_dy = 0, shadow_color[4] = {0, 0, 0, 1};
    float grad_top[4] = {1, 1, 1, 1}, grad_bottom[4] = {1, 1, 1, 1};
    // scripts: their type and the components their properties link to, by name (GUIButton's idleVisual, focusedVisual...)
    std::string script;
    std::vector<std::pair<std::string, std::string>> links;
};

struct Node {
    std::string name;
    bool enabled = true;
    int category = 0;
    float m[6] = {1, 0, 0, 0, 1, 0};
    int parent = -1;
    std::vector<int> children;
    std::vector<Component> comps;
    // set by a camera's look: whether it and its parents are on, and where it is in the world
    float world[6];
};

struct Glyph {
    float x, y, w, h, xo, yo, xa;
    int page;
};
struct Font {
    float line_height = 0, base = 0;
    std::vector<int> pages;  // textures
    std::vector<std::pair<uint32_t, Glyph>> glyphs;  // by code point, sorted
    std::vector<std::pair<uint64_t, float>> kernings;  // (first << 32 | second), sorted
    const Glyph *find(uint32_t cp) const;
    float kern(uint32_t a, uint32_t b) const;
};

struct Camera {
    int node = -1;
    uint32_t mask = 0;
    float ref_w = 0, ref_h = 0;  // its screen's own size (1280x720, 854x480)
};

class Scene {
public:
    // data: data.lua's text. language: a strings folder's name (nl, eur_en, ...), with strings/strings.json where it lacks one. false, and
    // why in error(), if it isn't a pack this understands.
    bool load(const std::string &data, const std::string &language);
    const std::string &error() const { return why; }

    std::vector<Texture> textures;
    std::vector<Node> nodes;
    std::vector<Font> fonts;
    Camera tv, drc;

    int find(const char *path) const;  // a node by its names from the root's children down, "main_page/panel_bottom"; -1 if none
    Component *component(const std::string &id);
    std::string text(const std::string &id) const;  // a string by its id; the id itself if the strings lack it
    // The quads `camera` sees on a target w x h: what its screen shows, scaled to the target. top, bottom: where the game's screens go on
    // that target (x, y, w, h; w 0 where it shows none).
    void draw(const Camera &camera, float w, float h, const float top[4], const float bottom[4], std::vector<Quad> &out);
    // the menu at rest, as the scripts leave it before anything is chosen: only the main page, each button's idle look
    void at_rest();

    lua_State *lua = nullptr;  // the data, kept for the scripts (phase 3)
    ~Scene();

private:
    std::string why;
    std::vector<std::pair<std::string, std::string>> strings;  // sorted by id
    std::vector<std::pair<std::string, int>> texture_ids, font_ids;  // resource id -> index
    struct Sheet {
        std::string id;
        int texture;
        float tw, th;
        std::vector<std::pair<std::string, float[4]>> slices;
    };
    std::vector<Sheet> sheets;
    int read_node(int parent);
    void label(const Component &c, const float *wm, float sx, float sy, float ox, float oy, std::vector<Quad> &out) const;
};

uint32_t next_code_point(const char *&s);  // UTF-8

}  // namespace vcmenu
