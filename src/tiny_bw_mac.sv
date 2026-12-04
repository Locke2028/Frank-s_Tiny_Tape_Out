`timescale 1ns/1ps
`default_nettype none

// Binary pixels need only a conditional signed addition, not a multiplier.
// -128 + 16*(-8) = -256 and 127 + 16*7 = 239 both fit signed 9 bits.
module tiny_bw_mac (
    input  wire              clk,
    input  wire              rst_n,
    input  wire              load_bias,
    input  wire              accumulate,
    input  wire signed [7:0] bias,
    input  wire              pixel,
    input  wire signed [3:0] weight,
    output reg  signed [8:0] accumulator
);
    wire signed [8:0] extended_weight;
    wire signed [8:0] addend;

    assign extended_weight = {{5{weight[3]}}, weight};
    assign addend = pixel ? extended_weight : 9'sd0;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            accumulator <= 9'sd0;
        else if (load_bias)
            accumulator <= {bias[7], bias};
        else if (accumulate)
            accumulator <= accumulator + addend;
    end
endmodule

`default_nettype wire
