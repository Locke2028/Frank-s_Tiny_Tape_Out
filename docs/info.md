## How it works

Tiny NPU classifies a 16-bit binary input vector into one of two classes. Each class has sixteen signed 4-bit weights and one signed 8-bit bias. A shared accumulator computes `score[c] = bias[c] + sum(pixel[i] * weight[c][i])` with signed 9-bit scores. The larger score wins; a tie selects class zero. Binary inputs use conditional addition rather than a multiplier.

The core uses rotating weight/pixel banks and six clock-gated data groups. Host control remains on the main clock. The top-level reset asserts asynchronously and releases through a two-stage, opposite-edge reset circuit. A start command is followed by 34 rising-edge intervals before the controller finishes both scores.

The verified physical target is `ff_metal_batch3_core`. Its implementation includes recorded ECO changes, including the busy-mirror implementation. The repository's GitHub workflow reconstructs the original Classic baseline, applies the hash-checked ECO recipe, then runs FixedMetal signoff and the 614-point formal timing matrix. It does not substitute the default template flow or a saved final GDS.

## How to test

Use a synchronous digital host. `ui_in[7:0]` carries data, `uio_in[1:0]` selects the command, and a rising sampled `uio_in[2]` (VALID) accepts one command. Keep command/data stable for the sampling edge. Drive VALID low for at least one sampled clock between commands; holding it high does not issue repeated commands.

`uo_out[7:0]` is the read-data bus. `uio_out[3]`, `[4]` and `[5]` report BUSY, DONE and ERROR. Only these bidirectional pins are outputs (`uio_oe = 0x38`); pins 6 and 7 are unused. Reset clears state, model data and scores. After releasing active-low reset, allow at least two complete clock cycles before the first command.

| CMD | Operation | DATA_IN |
|---|---|---|
| `00` | Set address | Address byte |
| `01` | Write at selected address | Data byte |
| `10` | Start inference | Ignored |
| `11` | Read selected address | Ignored |

| Address | Meaning |
|---|---|
| `0x00..0x01` | Sixteen binary pixels, low/high byte |
| `0x10..0x17` | Class 0 weights, eight ordered byte writes |
| `0x18..0x1f` | Class 1 weights, eight ordered byte writes |
| `0x20..0x21` | Signed 8-bit biases for classes 0 and 1 |
| `0x30`, `0x31` | Class 0 score: low eight bits, then sign bit in bit 0 |
| `0x32`, `0x33` | Class 1 score: low eight bits, then sign bit in bit 0 |
| `0x34` | Predicted class in bit 0 |
| `0x3f` | Status: bit 0 BUSY, bit 1 DONE, bit 2 ERROR |

Weight loading is streaming: send all eight bytes in order for each class, with weight `2*i` in the low nibble and weight `2*i+1` in the high nibble. Weight addresses are write-only. Load the pixels, weights and biases, start inference, wait for BUSY to clear/DONE to assert, then read the result. Status may be read while busy. Unsupported accesses and forbidden busy-time operations set ERROR; an accepted new start clears DONE and ERROR.

The actual UVM suites and original regression parameters are in `UVM/`. GitHub deliberately skips the template's cocotb RTL and gate-level tests. UVM requires a local VCS/URG installation; the repository distinguishes archived verification evidence from newly generated backend results.

The metadata clock frequency is the 100 MHz timing reference. The historical physical baseline was built with a 12 ns clock period; final-RTL reference synthesis uses 10 ns. Formal STA checks 50 and 100 MHz under the recorded constraints. Reported timing is valid for those clock, IO and load settings.

Formal signoff runs all 614 retained timing points and requires each one to pass. It does not execute the `unc_hold_0.5` and `joint_hold_stress` families. The original 650-point extended matrix is historical evidence and is no longer run by the signoff workflow; the scope change does not mean its 12 recorded stress violations have been fixed.

## External hardware

A Tiny Tapeout-compatible digital board or synchronous 8-bit host is required. No analog interface is used. The chip needs a clock, active-low reset, and the normal Tiny Tapeout selection/power connections.
