`timescale 1ns/1ps
// Only public Tiny Tapeout pins and status wires derived from their outputs.
// The selected register address exists inside hostif and is not driven here.
interface tt_um_tiny_bw_classifier_if(input logic clk);
  logic rst_n = 1'b1;
  logic valid = 1'b0;
  logic [1:0] command = 2'b00;
  logic [7:0] data = 8'h00;
  logic ena = 1'b1;
  logic [4:0] unused_inputs = '0;
  wire [7:0] read_data;
  wire busy, done, error;
  wire [7:0] io_out, io_oe;
endinterface
