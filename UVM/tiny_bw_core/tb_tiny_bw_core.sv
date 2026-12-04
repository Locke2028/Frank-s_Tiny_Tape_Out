`timescale 1ns/1ps
module tb_tiny_bw_core;
  import uvm_pkg::*;
  import tiny_bw_core_uvm_pkg::*;
  bit clk=0;
  always #5 clk=~clk;
  tiny_bw_core_if bus(clk);
  tiny_bw_core dut (
    .clk(clk), .rst_n(bus.rst_n), .command_fire(bus.command_fire),
    .command(bus.command), .address(bus.address), .write_data(bus.data),
    .read_data(bus.read_data), .busy(bus.busy), .done(bus.done), .error(bus.error)
  );
  initial begin
    uvm_config_db#(virtual tiny_bw_core_if)::set(null,"uvm_test_top.*","vif",bus);
    if($test$plusargs("WAVES")) begin $dumpfile("waves.vcd"); $dumpvars(0,tb_tiny_bw_core); end
    run_test("tiny_bw_core_test");
  end
  initial begin #100000000; $fatal(1,"UVM watchdog timeout"); end

  integer closure_low_write=0,closure_inactive_start=0,closure_busy_bank1=0;
  integer closure_fwd_lo=0,closure_fwd_hi=0,closure_fwd_bias=0,closure_fwd_start=0;
  integer closure_checked_cycles=0;
  always @(posedge clk) begin
    if (dut.rst_n === 1'b1) begin
      closure_checked_cycles=closure_checked_cycles+1;
      if(dut.command_fire && dut.command==1 && !dut.busy && dut.address>=2 && dut.address<16)
        closure_low_write=closure_low_write+1;
      if(!dut.command_fire && dut.command==2 && !dut.busy) closure_inactive_start=closure_inactive_start+1;
      if(dut.command_fire && dut.command==1 && dut.busy && dut.address[7:3]==5'b00011)
        closure_busy_bank1=closure_busy_bank1+1;
      if(dut.command_fire && dut.command==3 && !dut.busy) begin
        if(dut.address==0 && dut.pending_pixel_read) closure_fwd_lo=closure_fwd_lo+1;
        if(dut.address==1 && dut.pending_pixel_read) closure_fwd_hi=closure_fwd_hi+1;
        if((dut.address==8'h20 || dut.address==8'h21) && dut.pending_bias_read) closure_fwd_bias=closure_fwd_bias+1;
      end
      if(dut.accept_start && dut.pending_bias_zero) closure_fwd_start=closure_fwd_start+1;
      
    end
  end
  final begin
    $display("CLOSURE_WITNESS low_write=%0d inactive_start=%0d busy_bank1=%0d fwd_lo=%0d fwd_hi=%0d fwd_bias=%0d fwd_start=%0d cycles=%0d",
      closure_low_write,closure_inactive_start,closure_busy_bank1,closure_fwd_lo,closure_fwd_hi,closure_fwd_bias,closure_fwd_start,closure_checked_cycles);
  end

endmodule
