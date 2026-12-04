`timescale 1ns/1ps
module tb_tt_um_tiny_bw_classifier;
  import uvm_pkg::*;
  import tt_um_tiny_bw_classifier_uvm_pkg::*;
  bit clk=0;
  real half_period_ns=5.0;
  initial begin
    void'($value$plusargs("HALF_PERIOD_NS=%f",half_period_ns));
    if(half_period_ns<2.5) $fatal(1,"Clock too short for monitor/driver sampling offsets");
    forever #(half_period_ns) clk=~clk;
  end
  tt_um_tiny_bw_classifier_if bus(clk);
  tt_um_tiny_bw_classifier dut (
    .clk(clk), .rst_n(bus.rst_n), .ena(bus.ena), .ui_in(bus.data),
    .uio_in({bus.unused_inputs,bus.valid,bus.command}),
    .uo_out(bus.read_data), .uio_out(bus.io_out), .uio_oe(bus.io_oe)
  );
  assign bus.busy=bus.io_out[3];
  assign bus.done=bus.io_out[4];
  assign bus.error=bus.io_out[5];
  initial begin
    uvm_config_db#(virtual tt_um_tiny_bw_classifier_if)::set(null,"uvm_test_top.*","vif",bus);
    if($test$plusargs("WAVES")) begin $dumpfile("waves.vcd"); $dumpvars(0,tb_tt_um_tiny_bw_classifier); end
    run_test("tt_um_tiny_bw_classifier_test");
  end
  initial begin #100000000; $fatal(1,"UVM watchdog timeout"); end

  integer closure_low_write=0,closure_inactive_start=0,closure_busy_bank1=0;
  integer closure_fwd_lo=0,closure_fwd_hi=0,closure_fwd_bias=0,closure_fwd_start=0;
  integer closure_checked_cycles=0;
  always @(posedge clk) begin
    if (dut.u_core.rst_n === 1'b1) begin
      closure_checked_cycles=closure_checked_cycles+1;
      if(dut.u_core.command_fire && dut.u_core.command==1 && !dut.u_core.busy && dut.u_core.address>=2 && dut.u_core.address<16)
        closure_low_write=closure_low_write+1;
      if(!dut.u_core.command_fire && dut.u_core.command==2 && !dut.u_core.busy) closure_inactive_start=closure_inactive_start+1;
      if(dut.u_core.command_fire && dut.u_core.command==1 && dut.u_core.busy && dut.u_core.address[7:3]==5'b00011)
        closure_busy_bank1=closure_busy_bank1+1;
      if(dut.u_core.command_fire && dut.u_core.command==3 && !dut.u_core.busy) begin
        if(dut.u_core.address==0 && dut.u_core.pending_pixel_read) closure_fwd_lo=closure_fwd_lo+1;
        if(dut.u_core.address==1 && dut.u_core.pending_pixel_read) closure_fwd_hi=closure_fwd_hi+1;
        if((dut.u_core.address==8'h20 || dut.u_core.address==8'h21) && dut.u_core.pending_bias_read) closure_fwd_bias=closure_fwd_bias+1;
      end
      if(dut.u_core.accept_start && dut.u_core.pending_bias_zero) closure_fwd_start=closure_fwd_start+1;
      if(dut.u_core.pending_write && dut.command_fire) $fatal(1,"CLOSURE_PROTOCOL_PENDING_FIRE");
      if(dut.u_core.pending_write && (dut.u_core.pending_kind==0 || dut.u_core.pending_kind==3)
         && dut.u_core.pending_index[0]!=dut.address[0]) $fatal(1,"CLOSURE_PROTOCOL_ADDRESS");
    end
  end
  final begin
    $display("CLOSURE_WITNESS low_write=%0d inactive_start=%0d busy_bank1=%0d fwd_lo=%0d fwd_hi=%0d fwd_bias=%0d fwd_start=%0d cycles=%0d",
      closure_low_write,closure_inactive_start,closure_busy_bank1,closure_fwd_lo,closure_fwd_hi,closure_fwd_bias,closure_fwd_start,closure_checked_cycles);
  end

endmodule
