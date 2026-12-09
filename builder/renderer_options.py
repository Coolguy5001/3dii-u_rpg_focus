"""Renderer profiles and persisted per-title settings. Keep bit IDs in sync with
port/wiiu/rpg_renderer_options.h; the native parity test covers both schemas.
Strict upstream selects separate reference sources; Custom is not that profile.
"""
from dataclasses import dataclass

# (key, label, description, bit, required keys)
FEATURES = (
    ('reuse', 'Reusable staging buffers', 'Reuse readback scratch allocations.', 0, ()),
    ('pool', 'Vertex allocation pooling', 'Recycle retired vertex buffers.', 1, ('reuse',)),
    ('shadow', 'Vertex shadow caching', 'Compare bounded CPU copies instead of hashing.', 2, ()),
    ('raw', 'Immutable vertex caching', 'Validate raw vertex data against its cached GPU buffer.', 3, ()),
    ('compact', 'Compact integer vertex fetching', 'Use supported native integer fetch formats on hardware.', 4, ()),
    ('repack', 'Specialized vertex repacking', 'Use fast copies for supported vertex strides.', 5, ()),
    ('native', 'Native-size texture readbacks', 'Use smaller staging images for eligible scaled surfaces.', 6, ()),
    ('partial', 'Partial tiled readbacks', 'Convert only complete owned tiles when possible.', 7, ('tiles',)),
    ('padded', 'Padded GPU transfers', 'Accelerate eligible padded row copies, including heat distortion.', 8, ('rect',)),
    ('mip', 'GPU mipmap transfers', 'Downscale supported GPU-resident images.', 9, ()),
    ('split', 'Split mipmap caching', 'Reuse the supported mixed-source mipmap layout.', 10, ('mip',)),
    ('lifecycle', 'GPU copy lifecycle tracking', 'Retire obsolete copy aliases with ownership checks.', 11, ()),
    ('reload', 'Render-target coherence fix', 'Reload supported small reused targets (Fates white overlay fix).', 12, ()),
    ('direct', 'Direct owned-tile conversion', 'Write complete owned tiles directly into guest memory.', 13, ('partial',)),
    ('paired', 'Paired surface readbacks', 'Share staging and a fence for compatible overlapping reads.', 14, ('partial', 'reuse')),
    ('profile', 'Detailed renderer profiling', 'Collect extra timings; may affect performance.', 15, ()),
    ('tiles', 'Fast RGBA8 tiled conversion', 'Convert supported native-size surfaces tile by tile.', 16, ()),
    ('rect', 'GPU rectangular transfers', 'Accelerate eligible rectangular tiled texture copies.', 17, ()),
)
BITS = {key: 1 << bit for key, _, _, bit, _ in FEATURES}
REQUIRED = {key: tuple(reqs) for key, _, _, _, reqs in FEATURES}
ALL_MASK = sum(BITS.values())
RPG_MASK = ALL_MASK & ~BITS['profile']
PROFILES = ('auto', 'upstream', 'rpg', 'custom')
BUDGETS = (64, 96, 128)
MEMORY_KEYS = frozenset(('reuse', 'pool', 'paired'))
MEMORY_MASK = BITS['reuse'] | BITS['pool']
# These exact base title IDs were tested. Other editions and games are not assumed equivalent.
RPG_TITLES = frozenset((0x00040000000A0500, 0x0004000000179800))


def normalize(mask, memory=True):
    """Disable dependents when a prerequisite is off; do not silently enable it."""
    if type(mask) is not int or mask < 0 or mask & ~ALL_MASK:
        raise ValueError('Invalid renderer optimization mask')
    if not memory:
        mask &= ~MEMORY_MASK
    old = -1
    while old != mask:
        old = mask
        for key, reqs in REQUIRED.items():
            if any(not mask & BITS[r] for r in reqs):
                mask &= ~BITS[key]
    return mask


def toggle(mask, key, enabled):
    if key not in BITS:
        raise ValueError('Unknown renderer setting')
    if enabled:
        # A deliberately checked dependent also selects its prerequisites.
        for req in REQUIRED[key]:
            mask = toggle(mask, req, True)
        mask |= BITS[key]
    else:
        mask &= ~BITS[key]
    return normalize(mask)


@dataclass(frozen=True)
class Options:
    profile: str
    mask: int
    budget: int
    memory: bool = True

    @property
    def implementation(self):
        return ('upstream-reference' if self.profile == 'upstream' else
                'fe-settings-v2' if self.memory else 'legacy-custom-memory-off')

    def flags(self):
        if self.profile == 'upstream':
            return ['-DTHREEDII_RPG_REFERENCE=1']
        if self.profile == 'rpg':
            return ['-DTHREEDII_RPG_VALIDATED=1', '-DTHREEDII_RPG_MEMORY=1']
        flags = [f'-DTHREEDII_RPG_MASK={self.mask}', f'-DTHREEDII_RPG_BUDGET={self.budget}',
                 f'-DTHREEDII_RPG_MEMORY={int(self.memory)}']
        if self.memory:
            flags.insert(0, '-DTHREEDII_RPG_VALIDATED=1')
        return flags


def resolve(title_id, profile='auto', mask=None, budget=None, memory=None):
    if profile not in PROFILES:
        raise ValueError('Unknown renderer profile')
    if profile != 'custom' and (mask is not None or budget is not None or memory is not None):
        raise ValueError('Individual renderer options require the custom profile')
    if profile == 'auto':
        profile = 'rpg' if title_id in RPG_TITLES else 'upstream'
    if profile == 'upstream':
        return Options(profile, 0, 128, False)
    if profile == 'rpg':
        return Options(profile, RPG_MASK, 96)
    if budget is None:
        budget = 96
    if type(budget) is not int or budget not in BUDGETS:
        raise ValueError('Texture budget must be 64, 96 or 128 MiB')
    if memory is None:
        memory = True
    if type(memory) is not bool:
        raise ValueError('Enhanced memory management must be on or off')
    return Options(profile, normalize(RPG_MASK if mask is None else mask, memory), budget, memory)


def saved(title_id, value):
    """Old or malformed UI settings must not turn on experimental options."""
    try:
        profile = value.get('profile', 'auto')
        opts = resolve(title_id, profile, value.get('mask'), value.get('budget'), value.get('memory'))
        return profile, opts
    except (AttributeError, TypeError, ValueError):
        return 'auto', resolve(title_id)


def command_args(profile, mask, budget, memory=True):
    args = ['--renderer-profile', profile]
    if profile == 'custom':
        args += ['--renderer-options', str(mask), '--renderer-budget', str(budget), '--renderer-memory', 'on' if memory else 'off']
    return args


def startup_filename(memory=True):
    return 'fe-settings-v2.txt' if memory else 'renderer-options.txt'


def startup_text(mask, budget, memory=True):
    opts = resolve(0, 'custom', mask, budget, memory)
    return f'{2 if memory else 1} {opts.mask} {opts.budget}\n'


def rows(mask, memory=True):
    return [dict(key=k, label=label, description=desc, checked=bool(mask & BITS[k]), available=memory or k not in MEMORY_KEYS)
            for k, label, desc, _, _ in FEATURES]
