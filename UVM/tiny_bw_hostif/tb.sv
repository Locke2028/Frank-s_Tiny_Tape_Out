`timescale 1ns/1ps
module tb_tiny_bw_hostif;
  import uvm_pkg::*;
  import tiny_bw_hostif_uvm_pkg::*;
  logic clk=0;
  always #5 clk=~clk;
  tiny_bw_hostif_if vif(clk);
  tiny_bw_hostif dut(.clk(clk), .rst_n(vif.rst_n), .valid(vif.valid), .command(vif.command), .data(vif.data), .command_fire(vif.command_fire), .address(vif.address));
  initial begin
    uvm_config_db#(virtual tiny_bw_hostif_if)::set(null,"*","vif",vif);
    run_test();
  end
  initial if($test$plusargs("WAVES")) begin $dumpfile("waves.vcd"); $dumpvars(0,tb_tiny_bw_hostif); end
endmodule
