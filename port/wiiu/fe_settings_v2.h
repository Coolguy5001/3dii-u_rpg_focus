#pragma once
#include <cstdint>
#include <cstddef>

// Experimental startup-only settings. Do not reuse the old version-1 file.
namespace fe_settings_v2 {
using Word = std::uint32_t;
enum Bit : Word {
    Reuse=1u<<0, Pool=1u<<1, Shadow=1u<<2, Raw=1u<<3,
    Compact=1u<<4, Repack=1u<<5, Native=1u<<6, Partial=1u<<7,
    Padded=1u<<8, Mip=1u<<9, Split=1u<<10, Lifecycle=1u<<11,
    Reload=1u<<12, Direct=1u<<13, Paired=1u<<14, Profile=1u<<15,
    Tiles=1u<<16, Rect=1u<<17
};
constexpr Word all=(1u<<18)-1, optimized=all & ~Profile;
struct Options {
    Word mask=optimized, budget=96;
    constexpr bool on(Bit b) const { return (mask & b)!=0; }
};
constexpr Options normalize(Options o) {
    if (!o.on(Reuse)) o.mask &= ~(Pool|Paired);
    if (!o.on(Tiles)) o.mask &= ~Partial;
    if (!o.on(Partial)) o.mask &= ~(Direct|Paired);
    if (!o.on(Rect)) o.mask &= ~Padded;
    if (!o.on(Mip)) o.mask &= ~Split;
    return o;
}
constexpr bool valid(Options o) {
    return !(o.mask & ~all) && (o.budget==64 || o.budget==96 || o.budget==128)
        && normalize(o).mask==o.mask;
}
static_assert(valid(Options{}));
#if defined(THREEDII_RPG_MASK) != defined(THREEDII_RPG_BUDGET)
#error "Custom FE defaults require both mask and budget"
#endif
#if defined(THREEDII_RPG_MASK)
constexpr bool explicit_defaults = true;
constexpr Options build_defaults{THREEDII_RPG_MASK, THREEDII_RPG_BUDGET};
#else
constexpr bool explicit_defaults = false;
constexpr Options build_defaults{};
#endif
static_assert(valid(build_defaults), "Invalid FE build defaults");
constexpr bool space(char c) {return c==' '||c=='\t'||c=='\r'||c=='\n';}
inline bool number(const char *&p, const char *end, Word &v) {
    while (p!=end && space(*p)) ++p;
    if (p==end || *p<'0'||*p>'9') return false;
    v=0;
    do {
        Word d=Word(*p++-'0');
        if(v>(0xffffffffu-d)/10u) return false;
        v=v*10u+d;
    } while(p!=end && *p>='0' && *p<='9');
    return p==end || space(*p);
}
// Reject malformed, oversized, NUL-containing or inconsistent files.
// No partially applied options on failure. Syntax: 2 MASK BUDGET.
inline bool parse(const char *data, std::size_t n, Options &out) {
    if (!data || !n || n>95) return false;
    for(std::size_t i=0;i<n;++i) if(!data[i]) return false;
    const char *p=data,*end=data+n;
    Word version=0; Options o{};
    if(!number(p,end,version)||version!=2||!number(p,end,o.mask)||!number(p,end,o.budget)) return false;
    while(p!=end && space(*p)) ++p;
    if(p!=end||!valid(o)) return false;
    out=o; return true;
}
} // namespace fe_settings_v2
