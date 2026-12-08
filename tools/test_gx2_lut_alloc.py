"""Exercise Wii U texture allocation and recovery under GPU heap pressure."""
from pathlib import Path
import subprocess
import sys
import tempfile

from test_vertex_cache import function

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'tools/win'))
import build3ds

source = (root / 'port/wiiu/gx2_backend.cpp').read_text()
harness = r'''
#include <algorithm>
#include <cassert>
#include <map>
#include <memory>
#include <stdexcept>
#include <vector>
using u32 = unsigned;
using u64 = unsigned long long;
static u64 use_counter = 1, st_luts;
static unsigned waits;
static bool exhausted;
static int image;
struct GX2Texture { struct { void *image; } surface; };
static GX2Texture make_float_lut(u32, u32) { return {{exhausted ? nullptr : &image}}; }
static void draw_done() { ++waits; }
#define FATAL(...) throw std::runtime_error("no LUT storage")
#define LOG(...) do {} while (0)
struct Tex {
    u64 last_use;
    u32 mem = 128;
    u32 addr, w = 8, h = 8, fmt = 0, levels = 1;
    GX2Texture t = {{&image}};
    void *spare = nullptr;
};
static u64 tex_memory;
static std::vector<std::unique_ptr<Tex>> textures;
static std::map<u32, Tex *> tex_index;
static u32 tex_key(u32 addr, u32, u32, u32, u32) { return addr; }
static unsigned freed_images, allocation_attempts;
namespace wiiu { static void note(const char *, ...) {} }
namespace mem {
static void host_free(void *p) { if (p) ++freed_images; }
}
static void *test_allocate(u32, u32) {
    ++allocation_attempts;
    return freed_images >= 3 ? &image : nullptr;
}
#define memalign test_allocate
''' + function(source, 'struct LutTex {') + ';\n' + function(source, 'bool find_lut(') + '\n' + function(source, 'u64 trim_idle_textures(u32 wanted, bool exhaust) {') + r'''
static void relieve_memory(u32 wanted) { draw_done(); trim_idle_textures(wanted, false); }
''' + function(source, 'void *gpu_memalign(u32 align, u32 size) {') + r'''
static void pressure_retry() {
    use_counter = 10;
    for (u32 i = 0; i < 4; ++i) {
        auto t = std::make_unique<Tex>(Tex{i < 3 ? u64(i) : use_counter, 128, i});
        tex_index.emplace(i, t.get());
        textures.push_back(std::move(t));
        tex_memory += 128;
    }
    const unsigned before = waits;
    assert(gpu_memalign(256, 384) == &image);
    assert(waits == before + 1);
    assert(freed_images == 3 && allocation_attempts == 3);
    assert(textures.size() == 1 && tex_index.size() == 1 && tex_memory == 128);
    assert(textures[0]->last_use == use_counter && tex_index.at(3) == textures[0].get());
}

int main() {
    std::vector<LutTex> pool;
    LutTex *current = nullptr;
    assert(find_lut(pool, 4, 1, 256, 24, current));
    auto *first = current;
    ++use_counter;
    assert(find_lut(pool, 4, 2, 256, 24, current));
    exhausted = true;
    ++use_counter;
    assert(find_lut(pool, 4, 3, 256, 24, current));
    assert(current == first && current->key == 3 && current->t.surface.image && pool.size() == 2);
    assert(waits == 1);
    assert(!find_lut(pool, 4, 3, 256, 24, current));
    std::vector<LutTex> empty;
    current = nullptr;
    try {
        find_lut(empty, 4, 1, 256, 24, current);
        assert(false && "a missing first allocation must fail cleanly");
    } catch (const std::runtime_error &) {
        assert(empty.empty() && current == nullptr);
    }
    pressure_retry();
}
'''

with tempfile.TemporaryDirectory(prefix='3dii-lut-') as directory:
    src, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
    src.write_text(harness)
    subprocess.run([*build3ds.HOST_CXX, '-std=c++20', '-O1', '-static', str(src), '-lpthread', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print('GX2 allocation preserves current-frame textures and retries after reclaiming idle storage.')
