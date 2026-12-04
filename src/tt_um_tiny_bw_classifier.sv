`timescale 1ns/1ps
`default_nettype none

// Tiny Tapeout digital interface. Host commands are synchronous to clk.
module tt_um_tiny_bw_classifier (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
    wire       command_fire;
    wire [7:0] address;
    wire       busy;
    wire       done;
    wire       error;

    // Assert the functional reset even when clocks stop.  The raw pin reaches
    // only the first stage.  Its rising-edge release has half a cycle to
    // settle before the second stage releases on the main clock's falling
    // edge, leaving half a cycle for recovery at positive-edge state elements.
    (* async_reg = "true", keep = "true" *) reg reset_capture_n;
    (* async_reg = "true", keep = "true" *) reg reset_release_n;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) reset_capture_n <= 1'b0;
        else        reset_capture_n <= 1'b1;
    end

    always @(negedge clk or negedge reset_capture_n) begin
        if (!reset_capture_n) reset_release_n <= 1'b0;
        else                  reset_release_n <= 1'b1;
    end

    tiny_bw_hostif u_hostif (
        .clk          (clk),
        .rst_n        (reset_release_n),
        .valid        (uio_in[2]),
        .command      (uio_in[1:0]),
        .data         (ui_in),
        .command_fire (command_fire),
        .address      (address)
    );

    tiny_bw_core u_core (
        .clk          (clk),
        .rst_n        (reset_release_n),
        .command_fire (command_fire),
        .command      (uio_in[1:0]),
        .address      (address),
        .write_data   (ui_in),
        .read_data    (uo_out),
        .busy         (busy),
        .done         (done),
        .error        (error)
    );

    assign uio_out = {2'b00, error, done, busy, 3'b000};
    assign uio_oe  = 8'h38;

    // The selected design receives its clock from the Tiny Tapeout wrapper.
    wire unused_inputs;
    assign unused_inputs = &{ena, uio_in[7:3], 1'b0};
endmodule

`default_nettype wire
