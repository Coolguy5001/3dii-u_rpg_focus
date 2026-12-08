// Desktop ownership/eligibility test; no GX2 or Wii U SDK needed.
#include "paired_readback.h"
#include <cassert>
#include <iostream>
#include <memory>
#include <random>
using u32 = uint32_t;
using u64 = uint64_t;
using namespace surface_readback;
struct Surface {
    u32 addr = 0x180a6280, w = 128, h = 200;
    bool depth = false, gpu_newer = true, guest_newer = false, first_use = false, native = true;
    Spans written;
    u64 drawn = 2, written_after = 0;
    u32 bytes() const { return w*h*4; }
};
using Surfaces = std::vector<std::unique_ptr<Surface>>;
static Surfaces make() {
    Surfaces v;
    v.emplace_back(new Surface);
    v.emplace_back(new Surface);
    v[1]->h = 256;
    v[1]->drawn = 1;
    return v;
}
static auto select(const Surfaces &s, u32 addr = 0x180a7080, u32 bytes = 98560) {
    return paired_readback::select<Surface>(s, addr, bytes, [](const Surface &x) { return x.native && !x.depth; });
}
int main() {
    auto s = make();
    const u32 base = s[0]->addr, prefix = s[0]->bytes(), total = s[1]->bytes();
    u32 range = 0;
    constexpr u32 wg = 0x00f00010;
    assert(paired_readback::gapped_range(6400,wg,wg,range) && range == 98560);
    assert(paired_readback::same_image_copy(base,128,200,0x180a7080,0x180a7180,6400,wg,wg));
    assert(!paired_readback::same_image_copy(base,128,200,0x180a7080,0x180a8180,6400,wg,wg));
    assert(!paired_readback::same_image_copy(base,128,200,0x180a7080,0x180a7181,6400,wg,wg));
    assert(!paired_readback::same_image_copy(base,128,200,0x180a7080,0x180a7180,6656,wg,wg));
    assert(!paired_readback::same_image_copy(base,128,200,0x180a7080,0x180a7180,6400,wg,wg+1));
    assert(!paired_readback::gapped_range(0,wg,wg,range));
    assert(!paired_readback::gapped_range(0xffffff00,0xffff0010,0xffff0010,range));
    auto pair = select(s);
    assert(pair.first == s[0].get() && pair.tail == s[1].get());
    assert(pair.first_owned.size() == 1 && pair.first_owned[0].hi == base + prefix);
    assert(pair.tail_owned.size() == 1 && pair.tail_owned[0].lo == base + prefix && pair.tail_owned[0].hi == base + total);
    assert(!select(s, base, prefix + 1).first);
    assert(!select(s, base, 0).first);
    assert(!select(s, 0xfffffff0, 32).first);
    s[0]->guest_newer = true; assert(!select(s).first); s[0]->guest_newer = false;
    s[1]->gpu_newer = false; assert(!select(s).first); s[1]->gpu_newer = true;
    s[1]->native = false; assert(!select(s).first); s[1]->native = true;
    s[1]->w = 64; assert(!select(s).first); s[1]->w = 128;
    s[1]->drawn = 3; assert(!select(s).first); s[1]->drawn = 1;
    guest_wrote(*s[1], base + prefix + 1, 2); assert(!select(s).first);
    s = make();
    guest_wrote(*s[1], base + prefix + 256, 256);
    pair = select(s);
    assert(pair.first && pair.tail_owned.size() == 2);
    s.emplace_back(new Surface);
    s[2]->addr = base + total - 256; s[2]->w = s[2]->h = 8; s[2]->drawn = 0;
    assert(!select(s).first);
    s[2]->gpu_newer = false; assert(select(s).first);
    s[2]->drawn = 3; assert(select(s).first); // newer materialized alias excludes its tile
    s[2]->addr += 1; assert(!select(s).first); // unaligned newer exclusion
    assert(!paired_readback::complete_tiles(base, total, {{base+1,base+256}}));
    assert(!paired_readback::complete_tiles(base, total, {{base,base+256},{base+128,base+512}}));
    assert(!paired_readback::complete_tiles(base, total, {{base,base+total+256}}));
    assert(!paired_readback::complete_tiles(base, total, {{base+256,base+256}}));
    assert(!paired_readback::complete_tiles(base, total, {}));
    // Compare early owned-tail publication with the original late readback
    // across thousands of subsequent guest writes. No old bytes may be
    // restored over a guest write; no prefix bytes may be taken from the tail.
    std::mt19937 rng(0x20);
    unsigned trials = 0;
    for (unsigned iter=0; iter<4000; ++iter) {
        auto old=make(), early=make();
        std::vector<uint8_t> a(total, 0x99), b=a, first(total, 0x11), tail(total, 0x22);
        auto writeback = [&](Surface &x, const Spans &spans, std::vector<uint8_t> &mem) {
            const auto &pixels=x.h==200?first:tail;
            copy_owned(mem.data(), pixels.data(), base, spans, [](u32,u32){});
            x.gpu_newer=false; x.written.clear();
        };
        for (unsigned n=0;n<rng()%8;++n) {
            u32 start=prefix+(rng()%((total-prefix)/256))*256;
            std::fill(a.begin()+start,a.begin()+start+256,0x77);
            std::fill(b.begin()+start,b.begin()+start+256,0x77);
            guest_wrote(*old[1],base+start,256); guest_wrote(*early[1],base+start,256);
        }
        auto chosen=select(early); assert(chosen.first);
        writeback(*chosen.first,chosen.first_owned,b);
        writeback(*chosen.tail,chosen.tail_owned,b);
        read(old,base+3584,98560,[&](Surface &x,const Spans &owned){writeback(x,owned,a);});
        for (unsigned n=0;n<1+rng()%12;++n) {
            u32 start=rng()%total, len=std::min<u32>(1+rng()%4096,total-start);
            std::fill(a.begin()+start,a.begin()+start+len,0x44);
            std::fill(b.begin()+start,b.begin()+start+len,0x44);
            for(auto &x:old) guest_wrote(*x,base+start,len);
            for(auto &x:early) guest_wrote(*x,base+start,len);
        }
        read(old,base,total,[&](Surface &x,const Spans &owned){writeback(x,owned,a);});
        read(early,base,total,[&](Surface &x,const Spans &owned){writeback(x,owned,b);});
        assert(a==b);
        ++trials;
    }
    std::cout << "Paired readback: eligibility, exclusion, and " << trials << " early/late publication comparisons passed\n";
}
