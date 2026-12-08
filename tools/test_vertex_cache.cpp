// Exercise the cache and list boundary extracted from gx2_backend.cpp, not a model of them.
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <unordered_map>
#include <utility>
#include <vector>

using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using s32 = int32_t;
using u64 = uint64_t;
constexpr bool cpu_timing_enabled() { return true; }
bool use_vtx_cache = true, vtx_drop_all, fail_alloc;
u64 st_flips, hash_calls, hash_reads, flush_bytes, fill_calls, invalidated_attribute_bytes;
[[maybe_unused]] constexpr u32 RING_SIZE = 24u << 20;
std::vector<u8> ring(64u << 20);
u32 ring_used;
void *ring_alloc(u32 size, u32 align) {
    ring_used = (ring_used + align - 1) & ~(align - 1);
    assert(ring_used + size <= ring.size());
    void *p = ring.data() + ring_used; ring_used += size; return p;
}
void *memalign(u32, u32 size) { return fail_alloc ? nullptr : malloc(size); }
void DCFlushRange(void *, u32 size) { flush_bytes += size; }
enum GX2InvalidateMode { GX2_INVALIDATE_MODE_CPU_ATTRIBUTE_BUFFER };
[[maybe_unused]] void GX2Invalidate(GX2InvalidateMode mode, void *p, u32 size) {
    assert(mode == GX2_INVALIDATE_MODE_CPU_ATTRIBUTE_BUFFER);
    DCFlushRange(p, size);
    invalidated_attribute_bytes += size;
}
u16 le16(u16 x) { return x; }
u64 production_hash_bytes(const u8 *, size_t);
u64 hash_bytes(const u8 *src, size_t size) { hash_calls++; hash_reads += size; return production_hash_bytes(src, size); }

struct Surface { bool in_list, was_sampled; u32 addr; u32 bytes() const { return 0; } };
std::vector<Surface *> read_targets;
namespace surface_readback { int owned(const Surface &, int) { return 0; } }
int surfaces;
enum class ReadbackReason : u32 { guest, texture, reload, retire, transfer, list, cpu_read };
void write_back(Surface &, int, ReadbackReason reason) { assert(reason == ReadbackReason::list); }
using OSTime = u64;
u64 profile_clock_calls;
OSTime prof_now() { ++profile_clock_calls; return 0; }
OSTime OSGetSystemTime() { return 0; }
bool reuse_renderer_allocations, validate_raw_vertex_copy, bypass_vertex_pool, profile_vertex_details, profile_readback_details;
u32 vertex_pool_reuses, vertex_pool_new;
u64 vertex_exact_checks, vertex_exact_hits, vertex_exact_new, vertex_exact_bytes, vertex_exact_ticks;
u64 vertex_marked, vertex_dirty_hits;
u64 vertex_fill_ticks, vertex_flush_ticks, vertex_alloc_ticks, vertex_build_hash_ticks, vertex_streamed;
u64 vertex_stream_count[8], vertex_stream_bytes[8], vertex_stream_ticks[8], vertex_stream_reason[3];
void readback_request(ReadbackReason reason, u32) { assert(reason == ReadbackReason::list); }
void mark_textures(u32, u32, bool) {}
void GX2Flush() {}

#include "vertex_cache_production.inc"

void clear() {
    for (auto &entry : vtx_cache) free(entry.second.buf);
    for (auto &entry : vtx_retired) free(entry.ptr);
    vertex_pool_drain();
    vertex_shadow_bytes = 0;
    vtx_drop_all = false;
    vtx_cache.clear(); vtx_retired.clear(); ring_used = 0;
    vtx_cache_size = st_vtx_hits = st_vtx_misses = 0;
    hash_calls = hash_reads = flush_bytes = fill_calls = 0;
    invalidated_attribute_bytes = 0;
    fail_alloc = false; use_vtx_cache = true;
}

const u8 *copy(u32 addr, const u8 *src, u32 count = 4, u32 stride = 16) {
    return (const u8 *)vtx_cached(addr, src, stride, count, 0x80, count * stride,
        [=](void *out, const u8 *from) { fill_calls++; memcpy(out, from, count * stride); }, count * stride);
}

int main(int argc, char **) {
#ifdef CONSTANT_VERTEX_REUSE
    const float one[] = {1, 0, 2, 3}, negative_zero[] = {1, -0.0f, 2, 3};
    const float *first = constant_vertex(one);
    assert(constant_vertex(one) == first && flush_bytes == sizeof one);
    const float *second = constant_vertex(negative_zero);
    assert(second != first && memcmp(first, one, sizeof one) == 0);
    assert(memcmp(second, negative_zero, sizeof negative_zero) == 0);
    ring_constant = nullptr;
    assert(constant_vertex(negative_zero) != second && flush_bytes == 3 * sizeof one);
    ring_constant = nullptr;
    clear();
#endif

    std::vector<u8> src(128);
    for (size_t i = 0; i < src.size(); i++) src[i] = (u8)i;
#ifdef VTX_REUSE_ADMISSION
    const u8 *streamed = copy(0x20001000, src.data());
    assert(memcmp(streamed, src.data(), 64) == 0 && hash_calls == 0 && invalidated_attribute_bytes == 0);
#endif
    const u8 *old = copy(0x20001000, src.data());
    assert(memcmp(old, src.data(), 64) == 0);
    assert(invalidated_attribute_bytes == 64);
    const u64 hashes = hash_calls, fills = fill_calls;
    for (int draw = 0; draw < 10; draw++) assert(copy(0x20001000, src.data()) == old);
    assert(hash_calls == hashes && fill_calls == fills && invalidated_attribute_bytes == 64);
    gx2_finish_list();
    src[31] ^= 0xff;  // ordinary guest store, no cache maintenance, no flip
    const u8 *next = copy(0x20001000, src.data());
    assert(next != old && memcmp(next, src.data(), 64) == 0);
    assert(invalidated_attribute_bytes == 128);
    assert(old[31] == 31);  // a pending GPU draw retains its immutable copy
    use_vtx_cache = false;
    assert(memcmp(next, copy(0x20001000, src.data()), 64) == 0);
    assert(invalidated_attribute_bytes == 128);
    use_vtx_cache = true;
    gx2_finish_list();
    const u64 before_static = hash_calls;
    assert(copy(0x20001000, src.data()) == next);
    assert(hash_calls == before_static + 1 && fill_calls == fills + 2);  // hash once, no new conversion
    vtx_invalidate(0x20001040, 16);  // adjacent range
    assert(copy(0x20001000, src.data()) == next);
    src[63] ^= 0x80;
    vtx_invalidate(0x2000103f, 1);  // last byte of source
    assert(memcmp(copy(0x20001000, src.data()), src.data(), 64) == 0);
    assert(next[63] == 63);
    // Explicit flush/DMA notifications also invalidate after the first draw in the same list.
    const u8 *flushed = copy(0x20001000, src.data());
    src[0] ^= 0x40; vtx_invalidate(0x20001000, 1);
    assert(copy(0x20001000, src.data())[0] == src[0] && flushed[0] == 0);
    assert(!vtx_retired.empty());
    st_flips += 3; vtx_cache_flip();
    assert(!vtx_retired.empty());
    st_flips++; vtx_cache_flip();
    assert(vtx_retired.empty());

    clear();
#ifdef VTX_LIST_GENERATION
    vtx_list = 0;
#ifdef VTX_REUSE_ADMISSION
    copy(0x20001000, src.data());
#endif
    const u8 *wrap_old = copy(0x20001000, src.data());
    copy(0x20002000, src.data() + 64);
    vtx_list = UINT32_MAX;
    assert(copy(0x20001000, src.data()) == wrap_old);  // another entry still has the ancient generation zero
    gx2_finish_list();
    assert(vtx_list == 0 && vtx_cache.empty());  // a wrap cannot mistake that ancient entry for a current check
    src[1] ^= 0x80; src[65] ^= 0x40;
    assert(copy(0x20001000, src.data())[1] == src[1] && wrap_old[1] != src[1]);
    assert(copy(0x20002000, src.data() + 64)[1] == src[65]);
    clear();
#endif
    u32 lo, hi;
    u8 indices[48] = {2, 0, 3, 1, 0, 2};
    const u16 *indices_old = draw_indices(0x20002000, indices, 6, false, lo, hi);
    assert(lo == 0 && hi == 3 && indices_old[2] == 3);
    gx2_finish_list(); indices[2] = 7;
    const u16 *indices_new = draw_indices(0x20002000, indices, 6, false, lo, hi);
    assert(lo == 0 && hi == 7 && indices_new[2] == 7 && indices_old[2] == 3);
    use_vtx_cache = false;
    const u16 *indices_off = draw_indices(0x20002000, indices, 6, false, lo, hi);
    assert(memcmp(indices_new, indices_off, 16) == 0 && lo == 0 && hi == 7);
    clear();
    u16 wide[24] = {5, 9, 2, 9};
    draw_indices(0x20003000, (const u8 *)wide, 4, true, lo, hi);
    assert(lo == 2 && hi == 9);
    gx2_finish_list(); wide[2] = 12;
    draw_indices(0x20003000, (const u8 *)wide, 4, true, lo, hi);
    assert(lo == 5 && hi == 12);
    clear();
    fail_alloc = true;
    assert(memcmp(copy(0x20001000, src.data()), src.data(), 64) == 0);
    assert(memcmp(copy(0x20001000, src.data()), src.data(), 64) == 0 && vtx_cache_size == 0);
    fail_alloc = false;
    copy(0x20001000, src.data());
    copy(0x20001000, src.data());
    vtx_drop_all = true; vtx_cache_flip();
    assert(vtx_cache.empty() && !vtx_retired.empty());
    clear();
    puts("vertex cache: list reuse, unannounced writes, indices, overlap, retirement, fallback and cache off agree");

    // A stream draws from a range once before the guest flushes and writes it again.
    constexpr u32 streams = 237, stream_size = 384 * 32, flips = 16;
    std::vector<u8> stream_source(stream_size, 0x56);
    for (u32 flip = 0; flip < flips; flip++) {
        stream_source[17] = (u8)flip;
        for (u32 i = 0; i < streams; i++)
            assert(copy(0x20000000 + i * stream_size, stream_source.data(), 384, 32)[17] == flip);
        vtx_invalidate(0x20000000, streams * stream_size);
        gx2_finish_list(); st_flips++; vtx_cache_flip();
        ring_used = 0;
    }
    assert(st_vtx_hits == 0 && fill_calls == streams * flips && vtx_cache.empty());
#ifdef VTX_REUSE_ADMISSION
    assert(hash_reads == 0 && invalidated_attribute_bytes == 0 && vtx_retired.empty());
    copy(0x20001000, src.data());
    st_flips = (st_flips + 8) & ~7u;
    vtx_cache_flip();
    assert(vtx_cache.empty());  // unreferenced admission entries do not accumulate
#endif
    if (argc > 1)
        printf("one-use geometry: %.3f MiB hashed/flip, %.3f MiB heap-allocated/flip\n",
            hash_reads / (1048576.0 * flips), invalidated_attribute_bytes / (1048576.0 * flips));
    clear();
#ifdef VTX_REUSE_ADMISSION
    std::vector<u8> large(6000 * 128, 0x39);
    assert(copy(0x20001000, large.data(), 6000, 128)[17] == 0x39 && vtx_cache_size == large.size());
    const u32 before_outline = ring_used;
    vtx_cached(0x20002000, src.data(), 16, 4, 0x80, 64,
        [](void *out, const u8 *from) { memcpy(out, from, 64); }, 64, false);
    assert(vtx_cache_size == large.size() + 64 && ring_used == before_outline);
    clear();
#endif

    // Check the same cache semantics with detailed profiling on and off.
    for (bool detailed : {false, true}) {
        // Exercise the tested memory-pool and immutable-copy policies as well.
        clear(); reuse_renderer_allocations = validate_raw_vertex_copy = true;
        profile_vertex_details = detailed;
        profile_clock_calls = vertex_dirty_hits = 0;
        std::vector<u8> direct_source(128, 0x39);
        copy(0x20004000, direct_source.data()); // first use streams
        const u8 *direct_old = copy(0x20004000, direct_source.data());
        assert(vtx_cache_size == 256 && hash_calls == 0);
        vtx_invalidate(0x20004000, 64);
        assert(copy(0x20004000, direct_source.data()) == direct_old);
        assert((vertex_dirty_hits != 0) == detailed && hash_calls == 0);
        direct_source[0] = 0x55;
        vtx_invalidate(0x20004000, 1);
        const u8 *direct_new = copy(0x20004000, direct_source.data());
        assert(direct_new != direct_old && direct_new[0] == 0x55 && direct_old[0] == 0x39);
        assert(!vtx_retired.empty());
        st_flips += 3; vtx_cache_flip();
        assert(!vtx_retired.empty() && vertex_pool_bytes == 0);
        ++st_flips; vtx_cache_flip();
        assert(vtx_retired.empty() && vertex_pool_bytes == 256);
        vtx_invalidate(0, ~0u);
        assert(vtx_cache.empty() && vtx_cache_size == 0);
        assert((profile_clock_calls != 0) == detailed);
        // A heap allocation failure must still be counted in either mode.
        const u64 failures_before = vertex_stream_reason[2];
        vertex_pool_drain();
        fail_alloc = true;
        assert(copy(0x20008000, direct_source.data())[0] == 0x55);
        assert(copy(0x20008000, direct_source.data())[0] == 0x55);
        assert(vertex_stream_reason[2] == failures_before + 1);
        clear(); reuse_renderer_allocations = validate_raw_vertex_copy = profile_vertex_details = false;
    }
    puts("vertex cache: immutable-copy validation and delayed allocation reuse passed");

    // Staging reuse may stay on without pooling or vertex shadows.
    clear();
    reuse_renderer_allocations = true;
    bypass_vertex_pool = true;
    validate_raw_vertex_copy = false;
    vertex_shadows_enabled = false;
    std::vector<u8> ref_source(512, 0x48);
    copy(0x20009000, ref_source.data(), 16, 16);
    const auto *ref_old = copy(0x20009000, ref_source.data(), 16, 16);
    assert(vtx_cache_size == 256 && hash_calls == 1 && vertex_shadow_bytes == 0);
    assert(vtx_cache.begin()->second.allocation == 320 && !vtx_cache.begin()->second.shadow);
    gx2_finish_list();
    assert(copy(0x20009000, ref_source.data(), 16, 16) == ref_old && hash_calls == 2);
    ref_source[15] = 0x21;
    vtx_invalidate(0x2000900f, 1);
    assert(vtx_cache.empty() && vtx_cache_size == 0 && ref_old[15] == 0x48);
    copy(0x20009000, ref_source.data(), 16, 16);
    const auto *ref_new = copy(0x20009000, ref_source.data(), 16, 16);
    assert(ref_new[15] == 0x21 && ref_old[15] == 0x48);
    st_flips += 4; vtx_cache_flip();
    assert(vtx_retired.empty() && vertex_pool_bytes == 0);
    clear();
    vertex_shadows_enabled = true;
    reuse_renderer_allocations = bypass_vertex_pool = false;
    puts("vertex cache: no shadow/pool with staging reuse, hash and retirement passed");

    if (argc > 1) {
        // 256 arrays of 3000 16-byte vertices, four draws each: 46.9 MiB copied per list with cache off.
        constexpr u32 arrays = 256, count = 3000, stride = 16, lists = 20;
        std::vector<u8> geometry(arrays * count * stride + 16, 0x53);
        for (bool enabled : {false, true}) {
            clear(); use_vtx_cache = enabled;
            const auto begin = std::chrono::steady_clock::now();
            for (u32 list = 0; list < lists; list++) {
                for (u32 a = 0; a < arrays; a++)
                    for (u32 draw = 0; draw < 4; draw++) {
                        const u32 offset = a * count * stride;
                        assert(copy(0x20000000 + offset, geometry.data() + offset, count, stride)[17] == 0x53);
                    }
                gx2_finish_list(); st_flips++; vtx_cache_flip();
                ring_used = 0;
            }
            const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - begin).count() / lists;
            printf("static geometry cache %s: %.3f ms/list, %.3f MiB hashed/list, %.3f MiB copied+flushed/list, %.1f%% hits\n",
                enabled ? "on" : "off", ms, hash_reads / (1048576.0 * lists), flush_bytes / (1048576.0 * lists),
                100.0 * st_vtx_hits / std::max<u64>(1, st_vtx_hits + st_vtx_misses));
        }
        for (bool enabled : {false, true}) {
            clear(); use_vtx_cache = enabled;
            constexpr u32 icon_lists = 2000;
            const auto begin = std::chrono::steady_clock::now();
            for (u32 list = 0; list < icon_lists; list++) {
                src[31]++;
                for (u32 draw = 0; draw < 100; draw++) assert(copy(0x20001000, src.data())[31] == src[31]);
                gx2_finish_list(); st_flips++; vtx_cache_flip(); ring_used = 0;
            }
            printf("mutating UI cache %s: %.3f us/list, %.0f bytes hashed/list, %.0f bytes copied+flushed/list\n",
                enabled ? "on" : "off", std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - begin).count() / icon_lists,
                (double)hash_reads / icon_lists, (double)flush_bytes / icon_lists);
        }
        clear();
    }
}
