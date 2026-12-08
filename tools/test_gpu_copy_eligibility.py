#!/usr/bin/env python3
"""Exercise the production GPU copy layout and optional-destination decisions on the host."""
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/win'))
import build3ds
from test_vertex_cache import function

source = (ROOT / 'port/wiiu/gx2_backend.cpp').read_text()
out = Path(build3ds.WORK) / 'selftest/gpu_copy_eligibility'
out.mkdir(parents=True, exist_ok=True)
cpp = out / 'test.cpp'
cpp.write_text(r'''
#include <cassert>
#include <cstdint>
#include <memory>
#include <vector>
#include <cstdio>
#include "surface_readback.h"
using u32 = uint32_t;
using u64 = uint64_t;
struct Surface {
    u32 addr = 0, w = 0, h = 0, fmt = 0, sw = 0, sh = 0, row0 = 0;
    float sx = 1, sy = 1;
    bool depth = false, mem1 = false, native_copy = true;
    u32 bytes() const { return w * h * 4; }
    void *image() { return this; }
};
std::vector<std::unique_ptr<Surface>> surfaces;
u32 copy_retirement_blocked;
bool fail_alloc, delayed, retire_ok = true, may_retire = true;
unsigned allocations, retirements;
Surface *add(u32 addr, u32 w, u32 h) {
    auto s = std::make_unique<Surface>();
    s->addr = addr; s->w = s->sw = w; s->h = s->sh = h;
    surfaces.push_back(std::move(s));
    return surfaces.back().get();
}
bool valid_vram_range(u32 addr, u32 bytes) { return addr >= 0x18000000 && (u64)addr + bytes <= 0x18600000; }
bool gpu_copy_delayed_overlap(u32, u32) { return delayed; }
bool is_native_gpu_copy(const Surface &s) { return s.native_copy; }
bool gpu_copy_scale_valid(const Surface &s) { return s.sx == 1 && s.sy == 1; }
bool transfer_source(const Surface &) { return false; }
bool can_retire_gpu_copy(Surface &, u32, u32) { return may_retire; }
bool retire_gpu_copy(Surface &s) {
    ++retirements;
    if (!retire_ok) return false;
    for (auto it = surfaces.begin(); it != surfaces.end(); ++it) {
        if (it->get() == &s) { surfaces.erase(it); return true; }
    }
    assert(false); return false;
}
Surface *get_surface(u32 addr, u32 w, u32 h, u32 fmt, bool depth, const Surface *scale,
                     const void *first = nullptr, const Surface *with = nullptr,
                     bool linear = false, bool optional_copy = false) {
#if !defined(THREEDII_RPG_MEMORY) || THREEDII_RPG_MEMORY
    assert(optional_copy);
#else
    assert(!optional_copy);
#endif
    assert(!depth && fmt == 0 && !linear && !first && !with && scale);
    for (auto &s : surfaces) if (s->addr == addr && s->w == w && s->h == h) return s.get();
    ++allocations;
    return fail_alloc ? nullptr : add(addr, w, h);
}
''' + '\n' + '\n'.join(function(source, sig) for sig in (
    'static bool is_power_of_two(', 'static Surface *prepare_gpu_copy_destination(',
    'static bool gpu_copy_rect_layout(',
)) + r'''
int main() {
    constexpr u32 addr = 0x18001000;
    fail_alloc = true;
    assert(!prepare_gpu_copy_destination(addr, 16, 16));
    assert(allocations == 1 && surfaces.empty());
    fail_alloc = false;
    auto *s = prepare_gpu_copy_destination(addr, 16, 16);
    assert(s && allocations == 2 && surfaces.size() == 1);
    fail_alloc = true;
    assert(prepare_gpu_copy_destination(addr, 16, 16) == s && allocations == 2);
    s->native_copy = false;
    retire_ok = false;
    assert(!prepare_gpu_copy_destination(addr, 16, 16));
    assert(retirements == 1 && surfaces.size() == 1 && allocations == 2);
    retire_ok = true;
    assert(!prepare_gpu_copy_destination(addr, 16, 16));
    assert(retirements == 2 && surfaces.empty() && allocations == 3);
    delayed = true;
    assert(!prepare_gpu_copy_destination(addr, 16, 16) && allocations == 3);
    delayed = false;
    assert(!prepare_gpu_copy_destination(0, 16, 16) && allocations == 3);
    // A 64-pixel row of tiles, of which the copy takes 16 pixels.
    constexpr u32 wg = 32 | (96u << 16);
    u32 x, y, w, h;
    assert(gpu_copy_rect_layout(64, 64, 2048 + 256, 512 * 2, wg, x, y, w, h));
    assert(x == 8 && y == 8 && w == 16 && h == 16);
    assert(!gpu_copy_rect_layout(64, 64, 2048 * 8, 512, wg, x, y, w, h));
    assert(!gpu_copy_rect_layout(64, 64, 0, 512 * 9, wg, x, y, w, h));
    assert(!gpu_copy_rect_layout(64, 64, 2048 - 256, 512, wg, x, y, w, h));
    assert(!gpu_copy_rect_layout(64, 64, 0, 0xfffffe00u, wg, x, y, w, h));
    assert(!gpu_copy_rect_layout(0x08000040u, 64, 0, 512, wg, x, y, w, h));
    assert(!gpu_copy_rect_layout(64, 64, 1, 512, wg, x, y, w, h));
    assert(!gpu_copy_rect_layout(64, 64, 0, 513, wg, x, y, w, h));
    puts("GPU copy eligibility: allocation decline, reuse, retirement, invalid ranges and tile bounds passed");
}
''')
for memory in (0, 1):
    exe = out / f'test-memory-{memory}.exe'
    subprocess.run(build3ds.HOST_CXX + ['-std=c++20', '-O1', '-Wall', '-Wextra', f'-DTHREEDII_RPG_MEMORY={memory}',
        '-I' + str(ROOT / 'port/wiiu'), str(cpp), '-static', '-lpthread', '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
