# Reproduce the final Tiny NPU physical design

This directory rebuilds the verified `ff_metal_batch3_core` result. It does not upload a saved GDS and label it as a new build.

## Recorded execution sequence

1. Run all 76 Classic stages with the recorded baseline RTL and complete configuration.
2. Require every one of the 61 stored design-checkpoint hashes and the baseline DEF hash to match.
3. Synthesize the final logical RTL from `src/`; require its netlist hash to match.
4. Apply the recorded consolidated ECO delta to that freshly generated DEF. Check the old hash of every edited chunk and the resulting DEF hash.
5. Rebuild the ECO database/netlist with OpenROAD, require zero detailed-route DRC, and compare all three candidate hashes.
6. Execute the original 30-stage FixedMetal flow using the new Classic state and newly generated ECO design.
7. Compare the final outputs and run the complete 650-point OpenSTA matrix. Require all 20,150 detailed reports to match byte for byte.

`project/experiments/backend_full_explore_20261126/inputs/rtl/` is the intentional baseline RTL used to reproduce the original physical lineage. The final RTL in the repository's `src/` has the repaired reset implementation and is synthesized separately. The ECO delta also records physical changes such as sizing, placement, wiring and busy-mirror implementation. Re-running an unrelated default flow from only `src/` would not reproduce this physical result.

## Run

Use the exact container image and PDK pinned in the GitHub workflow. The PDK root must contain `sky130A/`.

```sh
python3 backend/run.py --pdk-root /pdk --out build/final_version
```

For input/path validation without running the backend:

```sh
python3 backend/run.py --pdk-root /pdk --out build/preflight --prepare-only
```

Run the full command with the same preflight output directory to continue after preparation, or choose a new output directory. Existing started/completed runs are never overwritten. Whitespace in repository, output or PDK paths is rejected because the recorded EDA scripts require unambiguous paths.

The workflow must provide at least the recorded routing parallelism (`DRT_THREADS=4` for the Classic baseline); the LibreLane scheduling limit and STA jobs remain 1. Different tool/PDK/input data will stop at strict comparison gates instead of silently producing a different design.

## Outputs

- `build/final_version/final/`: newly generated final GDS, ODB, DEF, netlists, LEF, Liberty, SDF, SPEF and other final views.
- `build/final_version/reports/reproduction.json`: command stages, numerical checks and final pass/fail state.
- `build/final_version/reports/final_file_comparison.json`: raw and normalized file hashes.
- `build/final_version/reports/inherited_metrics.json`: differences in historical statistics inherited from the earlier input states.
- `build/final_version/sta/`: all 650 new STA cases and detailed reports.
- `build/final_version/logs/` and `build/final_version/project/`: full newly generated tool logs, step configurations and states.

## Comparison rules and evidence boundaries

GDS comparison removes only BGNLIB/BGNSTR timestamps. SDF/SPEF date headers, MAG timestamps and explicit project-root/run-tag metadata are normalized. Cell geometry, coordinates, connectivity, routing, delay numbers and parasitics are not rounded or normalized away. ODB and netlists are compared strictly. The final metrics JSON/CSV can carry historical routing statistics from different earlier input states; each differing JSON metric must be unchanged from its respective input state. These do not replace the exact final-design comparison.

The complete STA matrix retains the same 12 failing exploratory stress points as the reference; all 614 accepted points must pass. A reproduced stress failure is not relabeled as a passing signoff point.

UVM is kept separately in `UVM/`. GitHub-hosted runners do not have the project's commercial VCS/Formality installation, so this workflow does not claim a new UVM, formal, SDF simulation or VCD power run. The original verification evidence is distinct from the physical and STA results generated in this workflow.

`reference/` contains comparison data and hashes, not pre-built GDS/ODB/netlist outputs. `source_provenance.json` records where the portable inputs came from and their original/portable hashes. The archived optimization search is not repeated: the final fixed ECO recipe is replayed only after the fresh baseline matches.
