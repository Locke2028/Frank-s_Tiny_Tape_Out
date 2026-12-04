`timescale 1ns/1ps
`default_nettype none

// A valid level held for several clocks issues exactly one command.
module tiny_bw_hostif (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       valid,
    input  wire [1:0] command,
    input  wire [7:0] data,
    output wire      command_fire,
    output reg  [7:0] address
);
    reg valid_previous;

    assign command_fire = valid && !valid_previous;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            valid_previous <= 1'b0;
            address        <= 8'h00;
        end else begin
            valid_previous <= valid;
            if (command_fire && command == 2'b00)
                address <= data;
        end
    end
endmodule

`default_nettype wire
