`timescale 1ns/1ps
interface tiny_bw_hostif_if(input logic clk);
  logic rst_n=0, valid=0;
  logic [1:0] command=0;
  logic [7:0] data=0;
  wire command_fire;
  wire [7:0] address;
  bit sample_toggle=0;
endinterface
