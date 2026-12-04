# Template tests are intentionally skipped

The original example cocotb/iverilog testbench does not verify this design and has been removed. The template RTL test job and gate-level test job are explicitly skipped in GitHub Actions, as requested.

The actual verification sources and regression recipes are in [UVM/](../UVM/). They require a local VCS/URG environment. Hosted backend checks (hashes, DRC/LVS, precheck and STA) remain enabled; skipping the example test is not presented as a new UVM pass.
