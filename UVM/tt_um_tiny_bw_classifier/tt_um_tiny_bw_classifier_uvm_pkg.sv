`timescale 1ns/1ps
package tt_um_tiny_bw_classifier_uvm_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"
  `include "tt_um_tiny_bw_classifier_item.sv"
  `include "tt_um_tiny_bw_classifier_sample.sv"
  `include "tt_um_tiny_bw_classifier_sequencer.sv"
  `include "tt_um_tiny_bw_classifier_driver.sv"
  `include "tt_um_tiny_bw_classifier_monitor.sv"
  `include "tt_um_tiny_bw_classifier_agent.sv"
  `include "tt_um_tiny_bw_classifier_scoreboard.sv"
  `include "performance_trace.sv"
  `include "tt_um_tiny_bw_classifier_env.sv"
  `include "tt_um_tiny_bw_classifier_sequence.sv"
  `include "performance_sequence.sv"
  `include "tt_um_tiny_bw_classifier_test.sv"
endpackage
