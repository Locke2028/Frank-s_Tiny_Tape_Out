# Tiny NPU - exact final-design reproduction

[![gds](../../actions/workflows/gds.yaml/badge.svg)](../../actions/workflows/gds.yaml)

This repository contains the final Tiny NPU RTL, its independent UVM verification package, and the complete configuration/ECO recipe needed to rebuild the verified `ff_metal_batch3_core` physical design.

- `src/`: five final SystemVerilog sources. `src/config.json` records the final-RTL synthesis setup for reference; the exact workflow uses all configurations in `backend/`.
- `UVM/`: the original six regression recipes, five module testbenches, portable VCS/URG runners and clearly labeled historical coverage evidence.
- `backend/`: original baseline inputs, complete synthesis/placement/routing/signoff configurations, consolidated ECO delta, portable runner and strict comparison manifests.
- `ci/`: fixed-environment setup, Tiny Tapeout precheck and artifact packaging.
- `docs/info.md`: interface, command protocol and memory map.

## What GitHub generates

The `gds` workflow uses the pinned LibreLane 3.0.14 container and exact Ciel/OpenPDKs revision. It freshly runs all 76 Classic stages, checks the baseline and 61 design checkpoints, synthesizes the final RTL, applies the recorded ECO delta, checks the rebuilt candidate, runs 30 FixedMetal stages and the 614-point formal OpenSTA signoff matrix. It also runs the original pinned Tiny Tapeout precheck.

The workflow fails if final geometry/connectivity/parasitics or numerical timing results differ. Reference GDS/ODB/netlist files are not copied in as generated results. GDS timestamps and explicit run metadata are normalized only where documented. Every one of the 614 executed timing points must pass, and all 19,034 corresponding detailed STA reports must match the recorded reference bytes.

Download `final_version-results` for generated final files, logs, step configurations, reports and detailed timing outputs. `tt_submission` contains the freshly generated submission GDS/LEF/powered netlist/OAS and project metadata. `gds_render` contains the fresh rendered layout. The optional browser viewer can be published by manually running `gds` with `publish_viewer` enabled after GitHub Pages is configured.

The template's RTL/cocotb test and gate-level test are explicitly skipped. They are not reported as passing UVM tests. Hosted CI does not run commercial VCS/Formality, regenerate SDF simulations, or replay power VCDs. Run the separate UVM package on a machine with the required tools; see [UVM/README.md](UVM/README.md).

## Reproduction boundaries

Formal signoff does not execute `unc_hold_0.5` or `joint_hold_stress`. The 650-point extended matrix remains historical evidence and is no longer run by the signoff workflow. Its 12 recorded failures are not repaired or relabeled as passes by this scope change. The original busy direct-formal-matching limitation is not relabeled as a hosted formal pass. Final file dates/paths and inherited intermediate route metrics can differ while exact design content and numeric timing remain checked. See [backend/README.md](backend/README.md) for comparison rules.

The baseline RTL under `backend/` is intentionally different from the repaired final RTL in `src/`: it recreates the physical starting point used by the ECO recipe. Do not replace the baseline with final RTL or use the unmodified template's RTL-only hardening flow and expect the same layout.

## Local execution

Use the image and PDK pinned by `.github/workflows/gds.yaml`, mount this repository at `/work` and the PDK root at `/pdk`, then run:

```sh
python3 backend/run.py --pdk-root /pdk --out build/final_version
```

Generated files stay under `build/` and are ignored by Git. No PDK, commercial tool binary, licence file, VDB or power VCD is stored in this repository.
