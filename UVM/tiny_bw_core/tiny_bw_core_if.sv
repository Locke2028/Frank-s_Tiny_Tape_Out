`timescale 1ns/1ps
// Core-only pins: command_fire is sampled directly on every rising clock edge.
interface tiny_bw_core_if(input logic clk);
  logic rst_n = 1'b1;
  logic command_fire = 1'b0;
  logic [1:0] command = 2'b00;
  logic [7:0] address = 8'h00;
  logic [7:0] data = 8'h00;
  wire [7:0] read_data;
  wire busy, done, error;
endinterface
