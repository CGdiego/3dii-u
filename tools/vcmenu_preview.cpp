// The DS Virtual Console menu's scene (port/wiiu/vcmenu_scene.cpp) on a PC: what the TV's and the GamePad's cameras see, as one quad a line,
// for tools/vcmenu_preview.py to draw. vcmenu_preview <pack folder> <language> [tv|drc]
#include <climits>
#include <cstdio>
#include <fstream>
#include <sstream>

#include "vcmenu_scene.h"

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "vcmenu_preview <pack folder> <language> [tv|drc]\n");
        return 2;
    }
    std::ifstream f(std::string(argv[1]) + "/data.lua", std::ios::binary);
    std::stringstream data;
    data << f.rdbuf();
    vcmenu::Scene scene;
    if (!scene.load(data.str(), argv[2])) {
        fprintf(stderr, "%s\n", scene.error().c_str());
        return 1;
    }
    scene.at_rest();
    const bool drc = argc > 3 && std::string(argv[3]) == "drc";
    const float w = drc ? 854 : 1280, h = drc ? 480 : 720;
    // the game's screens where the TV's first layout and the GamePad's put them (screen_layouts.h)
    const float tv_top[4] = {40, 0, 1200, 720}, tv_bottom[4] = {0, 0, 0, 0};
    const float pad_top[4] = {0, 0, 0, 0}, pad_bottom[4] = {107, 0, 640, 480};
    std::vector<vcmenu::Quad> quads;
    scene.draw(drc ? scene.drc : scene.tv, w, h, drc ? pad_top : tv_top, drc ? pad_bottom : tv_bottom, quads);
    printf("size %g %g\n", w, h);
    for (size_t i = 0; i < scene.textures.size(); i++) printf("texture %zu %s %u %u %u\n", i, scene.textures[i].file.c_str(), scene.textures[i].w,
                                                              scene.textures[i].h, scene.textures[i].format);
    for (const auto &q : quads)
        printf("quad %d %d %g %g %g %g %g %g %g %g %g %g %g %g %d %d\n", q.texture, q.screen, q.x0, q.y0, q.x1, q.y1, q.u0, q.v0, q.u1, q.v1, q.r, q.g,
               q.b, q.a, q.repeat ? 1 : 0, q.linear ? 1 : 0);
    return 0;
}
