# FE Edition renderer profiles (public beta)

The Advanced page of the modern Builder and the Advanced tab of its simple window use the same per-title settings. Settings are embedded as native renderer defaults in the generated RPX, including binary-only updates. Shader-only exports do not change an existing executable. Both layouts retain their original controls.

* **Automatic**: selects the RPG renderer for the two US Fire Emblem base title IDs tested previously (Awakening `00040000000a0500` and Fates `0004000000179800`). Other titles use the upstream renderer. Game updates/mods and other regions are not independently certified by this selection.
* **3Dii U default**: compiles the original upstream GX2 backend, Wii U frontend and runtime core (the three changed production translation units). It keeps the fork's portable shader catalog and all other upstream build options. This is a strict renderer reference, not a promise of identical WUP bytes, identical shader coverage or identical performance. Switching to/from this engine requires an executable rebuild.
* **FE optimized**: uses the recovered V20-derived FE Settings V2 backend, with its original defaults and legacy diagnostic behavior when no valid V2 override is present. The tested default uses mask 229375, enhanced memory management enabled and a 96 MiB starting texture budget. Editing an option selects Custom.
* **Custom**: with enhanced memory enabled, uses the same FE Settings V2 backend with the selected normalized mask and budget embedded at build time. Starting Custom from the strict upstream profile starts with no selectable enhancements, memory off, and a 128 MiB budget. Memory off retains the separate experimental legacy Custom backend and original frontend/core; it is not identical to strict upstream, and needs hardware testing. Changing memory management requires a rebuild. Shared infrastructure is not individually switchable. Cemu exclusions remain.

The choices are saved per game on the PC. Queue entries preserve the options selected when enqueued. Use `--renderer-profile auto|upstream|rpg|custom` in `builder/pipeline.py`. Only `custom` accepts `--renderer-options MASK`, `--renderer-budget 64|96|128` and `--renderer-memory on|off` (default on). A memory-only configuration is `--renderer-profile custom --renderer-options 3 --renderer-budget 128 --renderer-memory on`; this selects recovery and reuse/pooling without other selectable performance features, but does not remove all shared renderer changes. The integer mask is defined in `builder/renderer_options.py`; the native counterpart is `port/wiiu/rpg_renderer_options.h`. For example, `--renderer-profile custom --renderer-options 0 --renderer-budget 128` builds a minimal RPG renderer, **not** the original upstream renderer.

## Restart-time overrides

For FE Optimized or Custom with enhanced memory on, export `fe-settings-v2.txt` (syntax `2 MASK BUDGET`) to the installed title's common save directory, then fully restart. A valid file takes priority over embedded defaults and legacy diagnostic switches for the controlled options. Invalid files preserve the embedded settings; removing the file restores them. For Custom with memory off, the existing V1 `renderer-options.txt` (`1 MASK BUDGET`) remains supported by that legacy backend only. Do not confuse the two formats. Restart files cannot switch renderer engines or compile-time memory policy. Disable FTPiiU during gameplay. A pre-existing valid override can supersede the defaults of a newly installed executable; remove it when validating a new build. No live changes to active GPU resources.

## Maintaining the upstream reference

The preserved FE reference `gx2_backend_fe_reference.inc` is separate from the configurable implementation. Do not edit it when adjusting Custom; change the reference only after a deliberate, separately validated renderer update. The three `*_upstream_reference.inc` files are exact snapshots of the corresponding upstream translation units at fork base `1730a769ef04b0dc83559970250c5ef9ed6ed817` (unchanged since the previously tested upstream renderer). They are included conditionally in the ordinary `.cpp` files so the build's source scan never compiles both. `rt.h` and `vertex_arrays.h` have only additive changes; their new declarations/helpers are not used by the reference backend. Reference snapshots must be refreshed deliberately whenever upstream changes these files; do not silently leave them stale after a merge. The source hashes in `builder/test_renderer_options.py` should be updated only alongside a reviewed reference refresh. The configuration flags are restricted to the affected native translation units so game code and unrelated runtime objects can be reused by the object cache.

## Public beta validation

Hardware testing on December 9, 2026:

- Fire Emblem Awakening (US, DLC included): FE optimized, passed initial gameplay testing.
- Fire Emblem Fates (US Special Edition): FE optimized, passed initial gameplay testing at 720p.
- Mario Kart 7 (US, with update): original renderer, passed regression testing.

Extended stability, full campaign completion, other regions and all Custom
settings combinations remain unverified. Demanding Fates scenes can still
slow down. FE optimized is not a universally faster renderer.

Use the original renderer for other games unless intentionally experimenting.
Disable FTPiiU during performance testing and report any startup overrides
when submitting a bug report.

Developer checks include test_renderer_options.py, test_window.py,
test_window_features.py and the existing renderer tests. Host tests do not
replace Wii U hardware validation.
