# Pokémon X vertex cache on Wii U

In the slow test scene, normal rendering delivered 20 FPS with the vertex cache
enabled. Bypassing it reached 29.7 FPS, re-enabling it returned to 20 FPS, and
repeating the bypass delivered 29.9 FPS. The guest swap and host presentation
rates agreed. With profiling enabled, attribute setup was about 77 µs per draw
with caching and 30 µs without it. The bypass uses the same staging conversion
and GPU shader inputs. A longer bypass sample still had a 71 ms frame spike.

The Wii U runtime defaults program ID 0004000000055D00 to the bypass. The live
`set vtxcache 0|1` switch still works for comparisons. Verify the startup
log and repeat the slow scene after installation, then test other areas for
regressions. The measurements do not establish a 30 FPS minimum across the game.
