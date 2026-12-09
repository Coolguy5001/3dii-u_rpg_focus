"""Profile selection, reference identity, startup parsing and native/Python dependency parity."""
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

import renderer_options as opts

ROOT = Path(__file__).resolve().parents[1]


class RendererOptions(unittest.TestCase):
    def test_profiles(self):
        for title in opts.RPG_TITLES:
            r = opts.resolve(title)
            self.assertEqual((r.profile, r.mask, r.budget), ('rpg', opts.RPG_MASK, 96))
        for title in (0, 0x0004000000030800, 0x0004000000055f00):
            r = opts.resolve(title)
            self.assertEqual((r.profile, r.mask, r.budget), ('upstream', 0, 128))
            self.assertEqual(r.flags(), ['-DTHREEDII_RPG_REFERENCE=1'])
        self.assertEqual(opts.RPG_MASK.bit_count(), 17)
        self.assertFalse(opts.RPG_MASK & opts.BITS['profile'])
        self.assertTrue(opts.resolve(0, 'rpg').memory)
        self.assertEqual(opts.resolve(0, 'rpg').flags(), ['-DTHREEDII_RPG_VALIDATED=1', '-DTHREEDII_RPG_MEMORY=1'])
        self.assertEqual(opts.resolve(0, 'rpg').implementation, 'fe-settings-v2')
        self.assertIn('-DTHREEDII_RPG_VALIDATED=1', opts.resolve(0, 'custom', opts.RPG_MASK, 96).flags())
        self.assertNotIn('-DTHREEDII_RPG_VALIDATED=1', opts.resolve(0, 'custom', opts.RPG_MASK, 96, False).flags())
        self.assertEqual(opts.resolve(0, 'custom', 0, 128, False).implementation, 'legacy-custom-memory-off')
        self.assertFalse(opts.resolve(0, 'upstream').memory)
        self.assertEqual(opts.resolve(0, 'custom', 0, 128).flags(),
                         ['-DTHREEDII_RPG_VALIDATED=1', '-DTHREEDII_RPG_MASK=0', '-DTHREEDII_RPG_BUDGET=128', '-DTHREEDII_RPG_MEMORY=1'])
        self.assertEqual(opts.command_args('auto', 0, 128), ['--renderer-profile', 'auto'])
        self.assertEqual(opts.command_args('custom', 0, 64), ['--renderer-profile', 'custom', '--renderer-options', '0', '--renderer-budget', '64', '--renderer-memory', 'on'])
        for bad in (-1, opts.ALL_MASK + 1, True, '3'):
            with self.assertRaises(ValueError): opts.resolve(0, 'custom', bad, 128)
        for bad in (0, 127, 96.0):
            with self.assertRaises(ValueError): opts.resolve(0, 'custom', 0, bad)
        with self.assertRaises(ValueError): opts.resolve(0, 'upstream', 0, 128)
        with self.assertRaises(ValueError): opts.resolve(0, 'unknown')

    def test_dependencies_and_persistence(self):
        mask = opts.toggle(opts.RPG_MASK, 'tiles', False)
        self.assertFalse(mask & sum(opts.BITS[k] for k in ('tiles', 'partial', 'direct', 'paired')))
        mask = opts.toggle(mask, 'paired', True)
        self.assertTrue(all(mask & opts.BITS[k] for k in ('tiles', 'partial', 'reuse', 'paired')))
        mask = opts.toggle(mask, 'reuse', False)
        self.assertFalse(mask & (opts.BITS['pool'] | opts.BITS['paired']))
        mask = opts.toggle(mask, 'rect', False)
        self.assertFalse(mask & opts.BITS['padded'])
        mask = opts.toggle(mask, 'mip', False)
        self.assertFalse(mask & opts.BITS['split'])
        for title in (0, *opts.RPG_TITLES):
            for value in (None, [], {'profile': 'x'}, {'profile': 'custom', 'mask': -1}):
                self.assertEqual(opts.saved(title, value), ('auto', opts.resolve(title)))
            self.assertEqual(opts.saved(title, {'profile': 'custom', 'mask': mask, 'budget': 64}),
                             ('custom', opts.Options('custom', mask, 64)))
        self.assertEqual(opts.startup_text(mask, 64), f'2 {mask} 64\n')
        self.assertEqual(opts.startup_filename(), 'fe-settings-v2.txt')
        self.assertEqual(opts.startup_filename(False), 'renderer-options.txt')
        self.assertEqual(opts.startup_text(0, 128, False), '1 0 128\n')
        self.assertEqual(len(opts.rows(mask)), 18)

    def test_memory_group(self):
        off = opts.resolve(0, 'custom', opts.RPG_MASK, 128, False)
        self.assertFalse(off.memory)
        for key in opts.MEMORY_KEYS:
            self.assertFalse(off.mask & opts.BITS[key])
        self.assertTrue(off.mask & opts.BITS['compact'])
        self.assertEqual(off.budget, 128)
        self.assertIn('-DTHREEDII_RPG_MEMORY=0', off.flags())
        self.assertEqual(opts.command_args('custom', off.mask, 128, False)[-2:], ['--renderer-memory', 'off'])
        self.assertEqual(opts.saved(0, {'profile':'custom', 'mask':off.mask, 'budget':128, 'memory':False}), ('custom', off))
        self.assertTrue(all(not row['available'] and not row['checked'] for row in opts.rows(off.mask, False) if row['key'] in opts.MEMORY_KEYS))
        self.assertTrue(opts.resolve(0, 'custom', 0, 128).memory)  # recovery alone
        for bad in (1, 'off', []):
            with self.assertRaises(ValueError): opts.resolve(0, 'custom', 0, 128, bad)
        with self.assertRaises(ValueError): opts.resolve(0, 'rpg', memory=False)

    def test_exact_reference_snapshots(self):
        # Source blob hashes from fork/main 1730a76, not from the optimized files.
        snapshots = {
            'port/wiiu/gx2_backend': '8ff28320a1c2fa244b665fbf780a9f13bf5b4bc7',
            'port/wiiu/frontend_wiiu': 'faa68446ce8ad80032a3dfb08358aaf6204e1f48',
            'third_party/3dsrecomp/runtime/core': '7ab64a6a5feec652da46501aecb7df081328afb8',
        }
        for stem, expected in snapshots.items():
            ref = ROOT / (stem + '_upstream_reference.inc')
            data = ref.read_bytes().replace(b'\r\n', b'\n')
            blob = hashlib.sha1(f'blob {len(data)}\0'.encode('ascii') + data).hexdigest()
            self.assertEqual(blob, expected, stem)
            source = (ROOT / (stem + '.cpp')).read_text(encoding='utf-8')
            self.assertTrue(source.startswith('// Strict reference profile:'))
            condition = '#if defined(THREEDII_RPG_REFERENCE)'
            if not stem.endswith('gx2_backend'):
                condition += ' || (defined(THREEDII_RPG_MEMORY) && !THREEDII_RPG_MEMORY)'
            branch = f'{condition}\n#include "{ref.name}"\n'
            if stem.endswith('gx2_backend'):
                branch += '#elif defined(THREEDII_RPG_VALIDATED)\n#include "gx2_backend_fe_settings_v2.inc"\n'
            self.assertIn(branch + '#else\n', source)
            self.assertTrue(source.rstrip().endswith('#endif // THREEDII_RPG_REFERENCE'))

    def test_fe_reference_identity(self):
        data = (ROOT / 'port/wiiu/gx2_backend_fe_reference.inc').read_bytes().replace(b'\r\n', b'\n')
        blob = hashlib.sha1(f'blob {len(data)}\0'.encode('ascii') + data).hexdigest()
        self.assertEqual(blob, 'a47526d244ee7f914cd499cbe2642ef651f670fa')
        self.assertIn('constexpr bool gpu_copy_rect_enabled = true;', data.decode('utf-8'))
        self.assertNotIn('rpg_renderer_options.h', data.decode('utf-8'))
        for title in opts.RPG_TITLES:
            self.assertEqual(opts.resolve(title).flags(), opts.resolve(title, 'rpg').flags())

    def test_compiler_flag_isolation(self):
        # Read the actual build function without initializing Windows toolchains.
        import ast
        source = (ROOT / 'tools/win/build3ds.py').read_text(encoding='utf-8')
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'runtime_unit_extra')
        scope = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<runtime_unit_extra>', 'exec'), scope)
        unit = scope['runtime_unit_extra']
        common = ['-DRECOMP_CLASSIC_MENU']
        ref = opts.resolve(0, 'upstream').flags()
        rpg = opts.resolve(0, 'rpg').flags()
        for name in ('core.cpp', 'frontend_wiiu.cpp', 'gx2_backend.cpp'):
            self.assertEqual(unit(common+ref, name), common+ref)
        for name in ('vertex.cpp', 'fs.cpp', 'gpu.cpp'):
            self.assertEqual(unit(common+rpg, name), common)
        for name in ('core.cpp', 'frontend_wiiu.cpp'):
            self.assertEqual(unit(common+rpg, name), common+['-DTHREEDII_RPG_MEMORY=1'])
            self.assertEqual(unit(common+opts.resolve(0, 'custom', 0, 128, False).flags(), name), common+['-DTHREEDII_RPG_MEMORY=0'])
        self.assertEqual(unit(common+ref, 'vertex.cpp'), common)
        self.assertEqual(unit(common+rpg, 'gx2_backend.cpp'), common+rpg)
        custom = opts.resolve(0, 'custom', 0, 128).flags()
        self.assertEqual(unit(common+custom, 'gx2_backend.cpp'), common+custom)
        self.assertEqual(unit(common+custom, 'core.cpp'), common+['-DTHREEDII_RPG_MEMORY=1'])
        self.assertEqual(unit(common+custom, 'frontend_wiiu.cpp'), common+['-DTHREEDII_RPG_MEMORY=1'])
        self.assertEqual(unit(common+custom, 'gpu.cpp'), common)

    def test_native_schema(self):
        # Compile the real header; compare every possible mask to the Python UI's normalization.
        if os.name == 'nt':
            sys.path.insert(0, str(ROOT / 'tools/win'))
            import build3ds
            compiler = build3ds.HOST_CXX + ['-static']
        else:
            compiler = shlex.split(os.environ.get('CXX', 'g++'))
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            cpp, exe = p/'test.cpp', p/('test.exe' if os.name == 'nt' else 'test')
            cpp.write_text(r'''
#include <cassert>
#include <cstdio>
#include "rpg_renderer_options.h"
int main() {
    using namespace rpg_renderer;
    static_assert(build_defaults.mask == normalize({optimized,96}).mask && build_defaults.budget == 96);
    Options o = build_defaults;
    assert(parse("1 0 128\n", o) && o.mask == 0 && o.budget == 128);
    assert(parse("1 16384 64\r\n", o) && o.mask == 0 && o.budget == 64);
    assert(parse("1 1 96", o) && o.mask == (enhanced_memory ? Reuse : 0u) && o.budget == 96);
    assert(parse("1 262143 96", o) && o.mask == normalize({all,96}).mask);
    const char *bad[] = {"", "1", "1 1", "0 0 96", "1 -1 96", "1 262144 96",
        "1 4294967296 96", "1 1 64x", "1 1 97", "1 1 96 x", "1 1 96 2"};
    for (const char *s : bad) {
        const auto before = o;
        assert(!parse(s, o) && o.mask == before.mask && o.budget == before.budget);
    }
    std::printf("%u %u\n", all, optimized);
    for (Word mask = 0; mask <= all; ++mask) std::printf("%u\n", normalize({mask,96}).mask);
}
''', encoding='ascii')
            for memory in (True, False):
                subprocess.run(compiler+['-std=c++20', '-O2', f'-DTHREEDII_RPG_MEMORY={int(memory)}', '-I'+str(ROOT/'port/wiiu'), str(cpp), '-o', str(exe)], check=True)
                lines = subprocess.check_output([str(exe)], text=True).splitlines()
                self.assertEqual(lines[0], f'{opts.ALL_MASK} {opts.RPG_MASK}')
                actual = list(map(int, lines[1:]))
                self.assertEqual(len(actual), opts.ALL_MASK+1)
                expected = [opts.normalize(m, memory) for m in range(opts.ALL_MASK+1)]
                self.assertEqual(actual, expected)
                print(f'Python/native parity (memory={memory}): {len(actual):,} masks and malformed override cases passed')


if __name__ == '__main__': unittest.main()
