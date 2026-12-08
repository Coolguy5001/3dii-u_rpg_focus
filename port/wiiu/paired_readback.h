#pragma once
#include "surface_readback.h"
#include <utility>

namespace paired_readback {
// Direct conversion is safe only when every byte in each converted tile is
// owned by this surface. Never round out a guest-memory destination.
inline bool complete_tiles(uint32_t addr, uint32_t bytes, const surface_readback::Spans &spans) {
    if (!bytes || (bytes & 255u) || spans.empty()) return false;
    uint64_t prev = addr;
    for (const auto &span : spans) {
        if (span.lo < prev || span.hi <= span.lo || span.hi > uint64_t(addr) + bytes ||
            ((span.lo - addr) & 255u) || ((span.hi - addr) & 255u)) return false;
        prev = span.hi;
    }
    return true;
}

// Restrict speculative tail publication to a same-row, whole-tile gapped
// copy within the newer image. Match the CPU transfer's byte-range math.
inline bool gapped_range(uint32_t size, uint32_t in_wg, uint32_t out_wg, uint32_t &bytes) {
    const uint32_t run = (in_wg & 0xffff) * 16, gap = (in_wg >> 16) * 16;
    if (in_wg != out_wg || !run || !gap || ((run | gap) & 255u) || !size || size % run) return false;
    const uint64_t total = uint64_t(size / run - 1) * (run + gap) + run;
    if (total > UINT32_MAX) return false;
    bytes = uint32_t(total);
    return true;
}
inline bool same_image_copy(uint32_t base, uint32_t w, uint32_t h, uint32_t in, uint32_t out,
                            uint32_t size, uint32_t in_wg, uint32_t out_wg) {
    uint32_t bytes;
    if (!gapped_range(size, in_wg, out_wg, bytes) || in < base || out < base || in == out ||
        !w || !h || w > 256 || h > 256 || ((w | h) & 7u)) return false;
    const uint32_t run = (in_wg & 0xffff) * 16, stride = w * 32;
    if (run + (in_wg >> 16) * 16 != stride) return false;
    const uint32_t a = in - base, b = out - base;
    if (((a | b) & 255u) || a / stride != b / stride ||
        uint64_t(a) + bytes > uint64_t(w) * h * 4 || uint64_t(b) + bytes > uint64_t(w) * h * 4 ||
        a % stride + run > stride || b % stride + run > stride) return false;
    // The columns must not overlap within a tile row. The bounding byte
    // ranges overlap, but the actual copied tiles are distinct.
    return a < b ? b - a >= run : a - b >= run;
}

template<class Surface> struct Pair {
    Surface *first = nullptr, *tail = nullptr;
    surface_readback::Spans first_owned, tail_owned;
};
// A request within a newer, fully owned native image can also materialize
// the still-owned suffix of an older same-width alias. The renderer supplies
// the native-layout/VRAM checks; ownership comes from the existing rules.
// No assumption about a particular title, address, or next guest command.
template<class Surface, class Surfaces, class Eligible>
Pair<Surface> select(const Surfaces &surfaces, uint32_t addr, uint32_t bytes, Eligible eligible) {
    const auto request = surface_readback::bounds(addr, bytes);
    if (!bytes || request.hi - request.lo != bytes) return {};
    for (const auto &p : surfaces) {
        auto &a = *p;
        const auto ar = surface_readback::bounds(a.addr, a.bytes());
        if (request.lo < ar.lo || request.hi > ar.hi || !a.gpu_newer || a.guest_newer || !eligible(a)) continue;
        auto ao = surface_readback::owned(a, surfaces);
        if (ao.size() != 1 || ao[0].lo != ar.lo || ao[0].hi != ar.hi) continue;
        for (const auto &q : surfaces) {
            auto &b = *q;
            if (&a == &b || !b.gpu_newer || b.addr != a.addr || b.w != a.w || b.h <= a.h ||
                b.drawn >= a.drawn || !eligible(b)) continue;
            auto bo = surface_readback::owned(b, surfaces);
            if (!complete_tiles(b.addr, b.bytes(), bo) || bo.front().lo < ar.hi) continue;
            // Do not move an unrelated third GPU owner across the request.
            bool third = false;
            for (const auto &r : surfaces) {
                if (r.get() == &a || r.get() == &b || r->depth || !r->gpu_newer) continue;
                if (surface_readback::overlaps(surface_readback::bounds(r->addr, r->bytes()),
                                             surface_readback::bounds(b.addr, b.bytes()))) {
                    third = true; break;
                }
            }
            if (!third) return {&a, &b, std::move(ao), std::move(bo)};
        }
    }
    return {};
}
} // namespace paired_readback
