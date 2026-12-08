#pragma once
#include <cstdint>

// Version 1: mirrored in builder/renderer_options.py. Startup-only configuration.
namespace rpg_renderer {
using Word = std::uint32_t;
enum Bit : Word {
    Reuse = 1u << 0, Pool = 1u << 1, Shadow = 1u << 2, Raw = 1u << 3,
    Compact = 1u << 4, Repack = 1u << 5, Native = 1u << 6, Partial = 1u << 7,
    Padded = 1u << 8, Mip = 1u << 9, Split = 1u << 10, Lifecycle = 1u << 11,
    Reload = 1u << 12, Direct = 1u << 13, Paired = 1u << 14, Profile = 1u << 15,
    Tiles = 1u << 16, Rect = 1u << 17
};
constexpr Word all = (1u << 18) - 1;
constexpr Word optimized = all & ~Profile;
#ifndef THREEDII_RPG_MEMORY
#define THREEDII_RPG_MEMORY 1
#endif
static_assert(THREEDII_RPG_MEMORY == 0 || THREEDII_RPG_MEMORY == 1);
constexpr bool enhanced_memory = THREEDII_RPG_MEMORY != 0;
struct Options {
    Word mask, budget;
    constexpr bool on(Bit bit) const { return (mask & bit) != 0; }
};
constexpr bool valid(Options o) {
    return !(o.mask & ~all) && (o.budget == 64 || o.budget == 96 || o.budget == 128);
}
constexpr Options normalize(Options o) {
    if (!enhanced_memory) o.mask &= ~(Reuse | Pool);
    if (!o.on(Reuse)) o.mask &= ~(Pool | Paired);
    if (!o.on(Tiles)) o.mask &= ~Partial;
    if (!o.on(Partial)) o.mask &= ~(Direct | Paired);
    if (!o.on(Rect)) o.mask &= ~Padded;
    if (!o.on(Mip)) o.mask &= ~Split;
    return o;
}
#ifndef THREEDII_RPG_MASK
#define THREEDII_RPG_MASK (rpg_renderer::normalize({rpg_renderer::optimized, 96}).mask)
#endif
#ifndef THREEDII_RPG_BUDGET
#define THREEDII_RPG_BUDGET 96
#endif
constexpr Options build_defaults{THREEDII_RPG_MASK, THREEDII_RPG_BUDGET};
static_assert(valid(build_defaults));
static_assert(normalize(build_defaults).mask == build_defaults.mask);

constexpr bool space(char c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n'; }
inline bool decimal(const char *&p, Word &n) {
    while (space(*p)) ++p;
    if (*p < '0' || *p > '9') return false;
    n = 0;
    do {
        const Word digit = Word(*p++ - '0');
        if (n > (0xffffffffu - digit) / 10) return false;
        n = n * 10 + digit;
    } while (*p >= '0' && *p <= '9');
    return !*p || space(*p);
}
// File syntax: version mask budget, decimal, whitespace-delimited. On failure
// leave the caller's defaults intact. The caller rejects truncated/NUL files.
inline bool parse(const char *text, Options &out) {
    Word version;
    Options candidate{};
    if (!decimal(text, version) || version != 1 || !decimal(text, candidate.mask) ||
        !decimal(text, candidate.budget)) return false;
    while (space(*text)) ++text;
    if (*text || !valid(candidate)) return false;
    out = normalize(candidate);
    return true;
}
} // namespace rpg_renderer
