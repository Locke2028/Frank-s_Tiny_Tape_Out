`timescale 1ns/1ps
interface tiny_bw_mac_if(input logic clk);
  logic rst_n=0, load_bias=0, accumulate=0, pixel=0;
  logic signed [7:0] bias=0;
  logic signed [3:0] weight=0;
  wire signed [8:0] accumulator;
  bit sample_toggle=0;
endinterface
