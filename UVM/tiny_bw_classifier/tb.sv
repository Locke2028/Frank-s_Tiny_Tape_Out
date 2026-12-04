`timescale 1ns/1ps
module tb_tiny_bw_classifier;
  import uvm_pkg::*;
  import tiny_bw_classifier_uvm_pkg::*;
  logic clk = 0;
  always #5 clk = ~clk;
  tiny_bw_classifier_if vif(clk);
  tiny_bw_classifier dut(.score_zero(vif.score_zero), .score_one(vif.score_one), .class_id(vif.class_id));
  initial begin
    uvm_config_db#(virtual tiny_bw_classifier_if)::set(null, "*", "vif", vif);
    run_test();
  end
  initial if ($test$plusargs("WAVES")) begin $dumpfile("waves.vcd"); $dumpvars(0, tb_tiny_bw_classifier); end
endmodule
