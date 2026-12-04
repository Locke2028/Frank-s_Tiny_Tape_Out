`timescale 1ns/1ps
module tb_tiny_bw_mac;
  import uvm_pkg::*;
  import tiny_bw_mac_uvm_pkg::*;
  logic clk=0;
  always #5 clk=~clk;
  tiny_bw_mac_if vif(clk);
  tiny_bw_mac dut(.clk(clk), .rst_n(vif.rst_n), .load_bias(vif.load_bias), .accumulate(vif.accumulate), .bias(vif.bias), .pixel(vif.pixel), .weight(vif.weight), .accumulator(vif.accumulator));
  initial begin
    uvm_config_db#(virtual tiny_bw_mac_if)::set(null,"*","vif",vif);
    run_test();
  end
  initial if($test$plusargs("WAVES")) begin $dumpfile("waves.vcd"); $dumpvars(0,tb_tiny_bw_mac); end
endmodule
