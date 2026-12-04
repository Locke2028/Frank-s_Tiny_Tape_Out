`timescale 1ns/1ps
interface tiny_bw_classifier_if(input logic clk);
  logic signed [8:0] score_zero = 0, score_one = 0;
  wire class_id;
  bit sample_toggle = 0;
endinterface
