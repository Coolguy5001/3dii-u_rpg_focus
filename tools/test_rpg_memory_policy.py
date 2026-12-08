"""Exercise the production recovery/eviction decisions with a mock allocator.
No claim of real GX2 or native heap validation. Both compile-time modes are tested.
"""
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
#include <cstdint>
#include <cstdlib>
#include <map>
#include <memory>
#include <vector>
#include "rpg_renderer_options.h"
using u32 = uint32_t;
using u64 = uint64_t;
constexpr u64 MiB = 1ull << 20, TEX_MEMORY_LIMIT = 128 * MiB;
u64 texture_memory_budget = TEX_MEMORY_LIMIT, tex_memory, memory_texture_freed, memory_vertex_freed;
u32 memory_recovery_calls, memory_budget_drops, vertex_shadow_bytes;
u64 st_flips = 10, vtx_cache_size, use_counter = 10;
unsigned waits, drains, retire_calls, host_frees;
void draw_done() { ++waits; }
void vertex_pool_drain() { ++drains; }
#define LOG(...) do {} while (0)
struct VtxEntry { u32 used; void *buf; void *shadow; u32 bytes; u64 size; };
struct Retired { void *ptr; u32 flip; };
std::map<u32,VtxEntry> vtx_cache;
std::vector<Retired> vtx_retired;
u64 vertex_accounted_bytes(const VtxEntry &e) { return e.size; }
void vtx_retire(VtxEntry &e) {
    ++retire_calls;
    if (e.buf) vtx_retired.push_back({e.buf, u32(st_flips)+4});
    vtx_cache_size -= vertex_accounted_bytes(e);
    if (e.shadow) vertex_shadow_bytes -= e.bytes;
}
struct Tex { u64 last_use; u32 addr, mem, w=8, h=8, fmt=0, levels=1; struct { struct { void *image; } surface; } t{}; void *spare=nullptr; };
std::vector<std::unique_ptr<Tex>> textures;
std::map<u32,Tex*> tex_index;
u32 tex_key(u32 addr,u32,u32,u32,u32) { return addr; }
namespace mem { void host_free(void *p) { if (p) ++host_frees; } }
void add(u32 id,u64 age,u32 size) {
    auto t=std::make_unique<Tex>(); t->addr=id;t->last_use=age;t->mem=size;t->t.surface.image=t.get();
    tex_memory += size;tex_index[id]=t.get();textures.push_back(std::move(t));
}
''' + '\n'.join(function(source, sig) for sig in (
    'static u64 trim_idle_textures(u32 wanted, bool exhaust) {',
    'void relieve_memory(u32 wanted) {',
    'void evict_textures(u64 keep = TEX_MEMORY_LIMIT) {',
)) + r'''
int main() {
    using namespace rpg_renderer;
    add(1,1,16*MiB); add(2,2,16*MiB); add(3,use_counter,16*MiB);
    void *buf=malloc(64); assert(buf);
    vtx_cache.emplace(1,VtxEntry{9,buf,buf,16,64});vtx_cache_size=64;vertex_shadow_bytes=16;
    vtx_cache.emplace(2,VtxEntry{10,nullptr,nullptr,0,0});
    vtx_retired.push_back({malloc(64),12});
    relieve_memory(32*MiB);
    assert(waits==1 && memory_recovery_calls==1);
    assert(vtx_cache.size()==1 && vtx_cache.count(2) && vtx_cache_size==0 && vertex_shadow_bytes==0);
    assert(tex_memory==16*MiB && textures.size()==1 && tex_index.count(3) && host_frees==2);
    assert(texture_memory_budget==(enhanced_memory ? 64*MiB : 128*MiB));
    assert(memory_budget_drops==(enhanced_memory?1u:0u));
    assert(drains==(enhanced_memory?1u:0u) && retire_calls==(enhanced_memory?0u:1u));
    assert(memory_texture_freed==(enhanced_memory?32*MiB:0u));
    assert(memory_vertex_freed==(enhanced_memory?64u:0u));
    assert(vtx_retired.size()==(enhanced_memory?0u:1u));
    for (auto r:vtx_retired) free(r.ptr);
    add(4,1,16*MiB);add(5,2,16*MiB);
    const auto before=waits;
    evict_textures(16*MiB);
    assert(tex_memory==16*MiB && textures.size()==1 && tex_index.count(3));
    assert(waits-before==(enhanced_memory?1u:2u));
}
'''
with tempfile.TemporaryDirectory() as tmp:
    cpp=Path(tmp)/'test.cpp';cpp.write_text(harness)
    for memory in (0,1):
        exe=Path(tmp)/f'test-{memory}.exe'
        subprocess.run(build3ds.HOST_CXX+['-std=c++20','-O1','-static','-DTHREEDII_RPG_MEMORY='+str(memory),'-I'+str(root/'port/wiiu'),str(cpp),'-lpthread','-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
        print('Production recovery and eviction policy passed, enhanced memory:', memory)
