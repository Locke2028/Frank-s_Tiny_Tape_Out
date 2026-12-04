# Tiny NPU UVM verification

This directory contains the verified SystemVerilog UVM 1.2 testbenches for the final functional RTL in `../src/`. The SystemVerilog files are byte-for-byte copies of the six-suite archive reproduction that matched `ff_metal_batch3_core`. Only filelist and Python runner paths were adapted for this repository.

The GitHub backend workflow does not run the template's cocotb/Icarus tests or these UVM suites. VCS/URG and an appropriate licence are required to run UVM separately. No commercial simulator, simulator library, licence, compiled simulation executable, VDB or waveform is included here.

## Run locally

Use Linux with Python 3, `vcs` and `urg` on `PATH`. The recorded reference used Synopsys VCS/URG W-2024.09-SP1 and its bundled UVM 1.2. Run these commands from the repository root:

```sh
# Source integrity and filelist/include checks; no simulator required.
python3 UVM/run_regression.py --check-only

# All six original suites, original seeds and original random-case counts.
python3 UVM/run_regression.py --run-name final_version

# One suite, using its original recipe.
python3 UVM/run_regression.py --suite top --run-name top_review
```

The run creates `build/uvm/<run-name>/summary.json` plus `build/uvm/<run-name>_<suite>/` for each suite. Each suite retains compilation logs, seed simulation logs, `result.json`, coverage databases and native URG HTML/text reports. A run name cannot overwrite existing results. The exhaustive classifier recipe also requests a waveform, as in the recorded regression. `--no-report` skips URG rendering while retaining the coverage database.

`run_regression.py` checks source hashes before execution and compares each fresh run's seeds, scoreboard counts, functional coverage and UVM warning/error/fatal totals with the historical reference. It exits unsuccessfully on a mismatch. For intentional new RTL or testbench experiments, use `run.py` directly with explicit options; do not rewrite the historical evidence to make a changed design appear identical.

## Original regression recipes

| Suite | DUT / test | Seeds | Random cases per seed |
|---|---|---|---:|
| `mac` | `tiny_bw_mac_test` | 20261016, 17, 42 | 100 |
| `hostif` | `tiny_bw_hostif_test` | 20261016, 17, 42 | 100 |
| `classifier` | `tiny_bw_classifier_test` | 20261016, 17, 42 | 100 |
| `classifier_exhaustive` | `tiny_bw_classifier_exhaustive_test` | 20261016 | 100 |
| `core` | `tiny_bw_core_test` | 20261124, 17, 42 | 200 |
| `top` | `tt_um_tiny_bw_classifier_test` | 20261124, 17, 42 | 200 |

The two classifier recipes deliberately share one testbench directory. The exhaustive test explicitly enumerates its cases; the runner's `random_cases` value does not describe the exhaustive test's total case count.

## Historical evidence

`reference/results.json` contains selected recorded result fields and hashes from the completed archive-only reproduction. All six suites passed, and these results matched the preserved final project. This is historical evidence, not a claim that GitHub has run a commercial UVM simulator.

`reference/<suite>/coverage/` contains four native URG text reports per suite. Only the absolute machine-specific output paths in the dashboard command line were replaced with repository-relative paths. Report numbers, dates and coverage tables are unchanged. These text reports are not an interactive HTML export. `provenance.json` records original and published hashes, including any documented path adaptation.

Functional coverage and code coverage measure different things. Read the native dashboards and group reports separately; a passing regression or 100% functional coverage does not imply every code-coverage metric is 100%.

The RTL tests exercise functional behavior. Physical ECO correctness, routed timing, physical DRC/LVS and final-artifact equivalence belong to the separate backend reproduction workflow.
