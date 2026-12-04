`timescale 1ns/1ps
`default_nettype none

// Preserve negative scores; a tie deterministically selects class zero.
module tiny_bw_classifier (
    input  wire signed [8:0] score_zero,
    input  wire signed [8:0] score_one,
    output wire              class_id
);
    assign class_id = score_one > score_zero;
endmodule

`default_nettype wire
