`timescale 1ns/1ps
`default_nettype none

module tiny_bw_core (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       command_fire,
    input  wire [1:0] command,
    input  wire [7:0] address,
    input  wire [7:0] write_data,
    output reg  [7:0] read_data,
    output wire      busy,
    output reg       done,
    output reg       error
);
    localparam [1:0] STATE_IDLE  = 2'b00;
    localparam [1:0] STATE_MAC   = 2'b01;
    localparam [1:0] STATE_STORE = 2'b10;

    reg [1:0] state;
    reg [3:0] input_index;
    reg       output_index;
    reg       [15:0] pixels;
    reg [63:0] weight_bank0;
    reg [63:0] weight_bank1;
    reg signed [7:0] biases  [0:1];
    reg signed [8:0] scores  [0:1];

    // Each bank captures only its own writes. Separate enables preserve three
    // distinct state elements instead of identical register copies that merge.
    localparam [1:0] WRITE_PIXELS  = 2'b00;
    localparam [1:0] WRITE_WEIGHT0 = 2'b01;
    localparam [1:0] WRITE_WEIGHT1 = 2'b10;
    localparam [1:0] WRITE_BIASES  = 2'b11;

    reg [7:0] weight_write_data0_q;
    reg [7:0] weight_write_data1_q;
    reg [7:0] misc_write_data_q;
    reg       pending_write;
    reg [1:0] pending_kind;
    reg [2:0] pending_index;

    // Forward a preceding write for the core's back-to-back command interface.
    // The top-level valid-edge protocol already leaves a cycle for commit.
    wire pending_pixel_read;
    wire pending_bias_read;
    wire pending_bias_zero;
    assign pending_pixel_read = pending_write && pending_kind == WRITE_PIXELS &&
                                pending_index[0] == address[0];
    assign pending_bias_read  = pending_write && pending_kind == WRITE_BIASES &&
                                pending_index[0] == address[0];
    assign pending_bias_zero  = pending_write && pending_kind == WRITE_BIASES &&
                                !pending_index[0];

    wire accept_start;
    wire load_bias;
    wire mac_enable;
    wire selected_pixel;
    wire signed [7:0] selected_bias;
    wire signed [3:0] selected_weight;
    wire signed [8:0] accumulator;
    wire class_id;

    assign busy            = state != STATE_IDLE;
    assign accept_start    = command_fire && command == 2'b10 && !busy;
    assign load_bias       = accept_start ||
                             (state == STATE_STORE && !output_index);
    assign mac_enable      = state == STATE_MAC;
    assign selected_pixel  = pixels[0];
    assign selected_bias   = accept_start ?
                             (pending_bias_zero ? $signed(misc_write_data_q) : biases[0]) :
                             biases[1];
    assign selected_weight = output_index ? $signed(weight_bank1[3:0]) : $signed(weight_bank0[3:0]);

    // Two nibble shifts use the mandatory idle sample between top-level commands.
    // Core users must leave at least one idle cycle between weight writes.
    wire append0 = command_fire && command == 2'b01 && !busy && address[7:3] == 5'b00010;
    wire append1 = command_fire && command == 2'b01 && !busy && address[7:3] == 5'b00011;
    wire commit0 = pending_write && pending_kind == WRITE_WEIGHT0;
    wire commit1 = pending_write && pending_kind == WRITE_WEIGHT1;
    wire shift0 = append0 || commit0 || (mac_enable && !output_index);
    wire shift1 = append1 || commit1 || (mac_enable && output_index);
    wire [3:0] head0 = append0 ? write_data[3:0] :
                       commit0 ? weight_write_data0_q[7:4] : weight_bank0[3:0];
    wire [3:0] head1 = append1 ? write_data[3:0] :
                       commit1 ? weight_write_data1_q[7:4] : weight_bank1[3:0];

    // The host interface and controller stay on clk. Each gate is transparent
    // only while clk is low, so command-dependent enables cannot truncate pulses.
    wire weight0_clk, weight1_clk, pixels_clk, biases_clk, scores_clk, mac_clk;
    wire pixel_update = mac_enable || (pending_write && pending_kind == WRITE_PIXELS);
    wire bias_update = pending_write && pending_kind == WRITE_BIASES;
    tiny_bw_clock_gate u_gate_weight0 (.clk(clk), .enable(shift0), .gclk(weight0_clk));
    tiny_bw_clock_gate u_gate_weight1 (.clk(clk), .enable(shift1), .gclk(weight1_clk));
    tiny_bw_clock_gate u_gate_pixels (.clk(clk), .enable(pixel_update), .gclk(pixels_clk));
    tiny_bw_clock_gate u_gate_biases (.clk(clk), .enable(bias_update), .gclk(biases_clk));
    tiny_bw_clock_gate u_gate_scores (.clk(clk), .enable(state == STATE_STORE), .gclk(scores_clk));
    tiny_bw_clock_gate u_gate_mac (.clk(clk),
        .enable(load_bias || (mac_enable && selected_pixel)), .gclk(mac_clk));

    // Async reset remains effective even when a group's clock is stopped.
    // The clock enable replaces the wide data-feedback mux on the weight banks.
    always @(posedge weight0_clk or negedge rst_n)
        if (!rst_n) weight_bank0 <= 64'd0;
        else weight_bank0 <= {head0, weight_bank0[63:4]};
    always @(posedge weight1_clk or negedge rst_n)
        if (!rst_n) weight_bank1 <= 64'd0;
        else weight_bank1 <= {head1, weight_bank1[63:4]};
    always @(posedge pixels_clk or negedge rst_n)
        if (!rst_n) pixels <= 16'd0;
        else if (mac_enable) pixels <= {pixels[0], pixels[15:1]};
        else if (pending_index[0]) pixels[15:8] <= misc_write_data_q;
        else pixels[7:0] <= misc_write_data_q;
    integer bias_reset_index;
    always @(posedge biases_clk or negedge rst_n)
        if (!rst_n) begin
            for (bias_reset_index = 0; bias_reset_index < 2; bias_reset_index = bias_reset_index + 1)
                biases[bias_reset_index] <= 8'sd0;
        end else biases[pending_index[0]] <= misc_write_data_q;
    integer score_reset_index;
    always @(posedge scores_clk or negedge rst_n)
        if (!rst_n) begin
            for (score_reset_index = 0; score_reset_index < 2; score_reset_index = score_reset_index + 1)
                scores[score_reset_index] <= 9'sd0;
        end else scores[output_index] <= accumulator;

    tiny_bw_mac u_mac (
        .clk         (mac_clk),
        .rst_n       (rst_n),
        .load_bias   (load_bias),
        .accumulate  (mac_enable),
        .bias        (selected_bias),
        .pixel       (selected_pixel),
        .weight      (selected_weight),
        .accumulator (accumulator)
    );

    tiny_bw_classifier u_classifier (
        .score_zero (scores[0]),
        .score_one  (scores[1]),
        .class_id   (class_id)
    );

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state        <= STATE_IDLE;
            input_index  <= 4'd0;
            output_index <= 1'b0;
            read_data    <= 8'h00;
            done         <= 1'b0;
            error        <= 1'b0;
            weight_write_data0_q <= 8'h00;
            weight_write_data1_q <= 8'h00;
            misc_write_data_q    <= 8'h00;
            pending_write       <= 1'b0;
            pending_kind        <= WRITE_PIXELS;
            pending_index       <= 3'b000;
        end else begin
            // Commit the previously accepted write using its captured target.
            // A simultaneous new write captures the next transaction below.
            pending_write <= 1'b0;
            if (pending_write) begin
                case (pending_kind)
                    WRITE_PIXELS: begin
                        // Data commits in the independently gated pixel bank.
                    end
                    WRITE_WEIGHT0: begin
                        // Upper nibble is committed by the common shift path above.
                    end
                    WRITE_WEIGHT1: begin
                        // Upper nibble is committed by the common shift path above.
                    end
                    WRITE_BIASES: begin
                        // Data commits in the independently gated bias bank.
                    end
                    default: begin end
                endcase
            end

            // E0 loads b0. E1..E16 accumulate score 0. E17 stores score 0
            // and loads b1. E18..E33 accumulate score 1. E34 finishes.
            case (state)
                STATE_MAC: begin
                    // Consume old head values; exactly 16 rotations restore each bank.
                    if (input_index == 4'd15)
                        state <= STATE_STORE;
                    else
                        input_index <= input_index + 4'd1;
                end
                STATE_STORE: begin
                    if (!output_index) begin
                        output_index <= 1'b1;
                        input_index  <= 4'd0;
                        state        <= STATE_MAC;
                    end else begin
                        state <= STATE_IDLE;
                        done  <= 1'b1;
                    end
                end
                default: state <= STATE_IDLE;
            endcase

            if (command_fire) begin
                case (command)
                    2'b00: begin
                        // The host interface updates ADDR even while busy.
                    end
                    2'b01: begin
                        if (busy)
                            error <= 1'b1;
                        else if (address == 8'h00 || address == 8'h01) begin
                            misc_write_data_q <= write_data;
                            pending_write <= 1'b1;
                            pending_kind  <= WRITE_PIXELS;
                            pending_index <= {2'b00, address[0]};
                        end else if (address >= 8'h10 && address <= 8'h1f) begin
                            // Streaming experiment: every write appends a byte to the selected class.
                            // Eight ordered writes per class replace the complete model bank.
                            if (address[3]) begin
                                weight_write_data1_q <= write_data;
                                pending_kind <= WRITE_WEIGHT1;
                            end else begin
                                weight_write_data0_q <= write_data;
                                pending_kind <= WRITE_WEIGHT0;
                            end
                            pending_write <= 1'b1;
                            pending_index <= address[2:0];
                        end else if (address == 8'h20 || address == 8'h21) begin
                            misc_write_data_q <= write_data;
                            pending_write <= 1'b1;
                            pending_kind  <= WRITE_BIASES;
                            pending_index <= {2'b00, address[0]};
                        end else
                            error <= 1'b1;
                    end
                    2'b10: begin
                        if (busy)
                            error <= 1'b1;
                        else begin
                            state        <= STATE_MAC;
                            input_index  <= 4'd0;
                            output_index <= 1'b0;
                            done         <= 1'b0;
                            error        <= 1'b0;
                        end
                    end
                    2'b11: begin
                        // Commands see pre-edge busy, including at E34.
                        if (address == 8'h3f)
                            read_data <= {5'b00000, error, done, busy};
                        else if (busy) begin
                            read_data <= 8'h00;
                            error     <= 1'b1;
                        end else begin
                            case (address)
                                8'h00: read_data <= pending_pixel_read ?
                                                   misc_write_data_q : pixels[7:0];
                                8'h01: read_data <= pending_pixel_read ?
                                                   misc_write_data_q : pixels[15:8];
                                8'h20, 8'h21: read_data <= pending_bias_read ?
                                                         misc_write_data_q : biases[address[0]];
                                8'h30: read_data <= scores[0][7:0];
                                8'h31: read_data <= {7'b0000000, scores[0][8]};
                                8'h32: read_data <= scores[1][7:0];
                                8'h33: read_data <= {7'b0000000, scores[1][8]};
                                8'h34: read_data <= {7'b0000000, class_id};
                                default: begin
                                    // Weight addresses 0x10..0x1f are write-only.
                                    // Unsupported reads return zero and set sticky error.
                                    read_data <= 8'h00;
                                    error     <= 1'b1;
                                end
                            endcase
                        end
                    end
                    default: begin
                        // All two-bit command encodings are defined.
                    end
                endcase
            end
        end
    end
endmodule

// Portable functional model; ASIC synthesis uses the characterized SKY130 ICG.
// Kept in this source so the existing UVM file lists remain valid.
module tiny_bw_clock_gate (
    input wire clk,
    input wire enable,
    output wire gclk
);
`ifdef SYNTHESIS
    sky130_fd_sc_hd__dlclkp_1 u_icg (.CLK(clk), .GATE(enable), .GCLK(gclk));
`else
    reg enable_latched;
    always @ (clk or enable)
        if (!clk) enable_latched <= enable;
    assign gclk = clk & enable_latched;
`endif
endmodule

`default_nettype wire
