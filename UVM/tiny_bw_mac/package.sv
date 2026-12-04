`timescale 1ns/1ps
package tiny_bw_mac_uvm_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  class mac_item extends uvm_sequence_item;
    rand bit reset, async_reset, load_bias, accumulate, pixel;
    rand bit signed [7:0] bias;
    rand bit signed [3:0] weight;
    logic rst_n;
    logic signed [8:0] accumulator;
    bit async_sample, driven_sample;
    constraint c_reset { async_reset -> !reset; reset dist {0:=95,1:=5}; async_reset dist {0:=98,1:=2}; }
    `uvm_object_utils(mac_item)
    function new(string name="mac_item"); super.new(name); endfunction
  endclass

  class mac_sequence extends uvm_sequence#(mac_item);
    int unsigned sent=0;
    `uvm_object_utils(mac_sequence)
    function new(string name="mac_sequence"); super.new(name); endfunction
    task send_op(bit reset,bit async_reset,bit load_bias,bit accumulate,int bias,bit pixel,int weight);
      mac_item tr=mac_item::type_id::create("tr");
      start_item(tr);
      tr.reset=reset; tr.async_reset=async_reset; tr.load_bias=load_bias; tr.accumulate=accumulate;
      tr.bias=bias; tr.pixel=pixel; tr.weight=weight;
      finish_item(tr); sent++;
    endtask
    task body();
      int n_random=1000;
      void'($value$plusargs("N_RANDOM=%d",n_random));
      if(n_random<0) `uvm_fatal("ARGS","N_RANDOM must be nonnegative")
      send_op(1,0,0,0,0,0,0);
      // Every signed bias, signed weight and binary pixel combination.
      // The simultaneous load+accumulate tests the load priority each time.
      for(int b=-128;b<=127;b++) begin
        send_op(0,0,1,0,b,0,0);
        for(int w=-8;w<=7;w++) for(int p=0;p<=1;p++) begin
          send_op(0,0,1,1,b,1,w);
          send_op(0,0,0,1,0,p,w);
        end
        send_op(0,0,0,0,~b,1,7);
      end
      // Standalone MAC permits longer sequences: verify both wrap directions.
      send_op(0,0,1,0,127,0,0);
      repeat(40) send_op(0,0,0,1,0,1,7);
      send_op(0,0,1,0,-128,0,0);
      repeat(40) send_op(0,0,0,1,0,1,-8);
      // Reset is asserted 2 ns after a falling clock, observed before a rising edge.
      send_op(0,0,1,0,93,0,0);
      send_op(0,1,1,1,-77,1,-8);
      send_op(0,0,0,0,0,0,0);
      repeat(n_random) begin
        mac_item tr=mac_item::type_id::create("random_tr");
        start_item(tr);
        if(!tr.randomize()) `uvm_fatal("RAND","MAC randomization failed")
        finish_item(tr); sent++;
      end
      send_op(0,0,0,0,0,0,0);
    endtask
  endclass

  class mac_driver extends uvm_driver#(mac_item);
    virtual tiny_bw_mac_if vif;
    `uvm_component_utils(mac_driver)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      if(!uvm_config_db#(virtual tiny_bw_mac_if)::get(this,"","vif",vif)) `uvm_fatal("VIF","missing interface")
    endfunction
    task run_phase(uvm_phase phase);
      forever begin
        seq_item_port.get_next_item(req); @(negedge vif.clk);
        vif.load_bias=req.load_bias; vif.accumulate=req.accumulate;
        vif.bias=req.bias; vif.pixel=req.pixel; vif.weight=req.weight;
        vif.rst_n=!req.reset; vif.sample_toggle=~vif.sample_toggle;
        if(req.async_reset) begin #2; vif.rst_n=0; end
        @(posedge vif.clk); #2; seq_item_port.item_done();
      end
    endtask
  endclass

  class mac_monitor extends uvm_monitor;
    virtual tiny_bw_mac_if vif;
    uvm_analysis_port#(mac_item) ap;
    bit last_toggle=0;
    `uvm_component_utils(mac_monitor)
    function new(string name,uvm_component parent); super.new(name,parent); ap=new("ap",this); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      if(!uvm_config_db#(virtual tiny_bw_mac_if)::get(this,"","vif",vif)) `uvm_fatal("VIF","missing interface")
    endfunction
    task run_phase(uvm_phase phase);
      fork
        forever begin
          mac_item tr;
          @(posedge vif.clk);
          tr=mac_item::type_id::create("observed_cycle");
          tr.rst_n=vif.rst_n; tr.load_bias=vif.load_bias; tr.accumulate=vif.accumulate;
          tr.bias=vif.bias; tr.pixel=vif.pixel; tr.weight=vif.weight;
          tr.driven_sample=(vif.sample_toggle!=last_toggle); last_toggle=vif.sample_toggle;
          #1; tr.accumulator=vif.accumulator; ap.write(tr);
        end
        forever begin
          mac_item tr;
          @(negedge vif.rst_n); #1;
          tr=mac_item::type_id::create("observed_async_reset");
          tr.async_sample=1; tr.accumulator=vif.accumulator; ap.write(tr);
        end
      join
    endtask
  endclass

  class mac_scoreboard extends uvm_scoreboard;
    uvm_analysis_imp#(mac_item,mac_scoreboard) imp;
    int model=0, last_bias=0;
    int unsigned checks=0,samples=0,async_checks=0,expected_samples=0;
    covergroup coverage with function sample(bit rst_n,bit load,bit accum,int b,bit p,int w,int result,int overflow);
      option.per_instance=1;
      reset_state: coverpoint rst_n;
      load_control: coverpoint load iff(rst_n);
      accum_control: coverpoint accum iff(rst_n);
      controls: cross load_control,accum_control;
      loaded_bias: coverpoint b iff(rst_n && !load && accum) { bins values[] = {[-128:127]}; }
      weight_value: coverpoint w iff(rst_n && !load && accum) { bins values[] = {[-8:7]}; }
      pixel_value: coverpoint p iff(rst_n && !load && accum);
      operands: cross loaded_bias,weight_value,pixel_value;
      result_range: coverpoint result { bins negative={[-256:-1]}; bins zero={0}; bins positive={[1:255]}; }
      wrap_direction: coverpoint overflow iff(rst_n && !load && accum) { bins below={-1}; bins none={0}; bins above={1}; }
    endgroup
    `uvm_component_utils(mac_scoreboard)
    function new(string name,uvm_component parent); super.new(name,parent); imp=new("imp",this); coverage=new(); endfunction
    function void write(mac_item tr);
      int raw_value,overflow;
      logic signed [8:0] expected;
      raw_value=model; overflow=0;
      if(tr.async_sample) begin model=0; last_bias=0; async_checks++; end
      else begin
        if(!tr.rst_n) begin model=0; last_bias=0; end
        else if(tr.load_bias) begin model=$signed(tr.bias); last_bias=model; end
        else if(tr.accumulate) begin
          raw_value=model+(tr.pixel ? int'($signed(tr.weight)) : 0);
          overflow=(raw_value>255)?1:((raw_value< -256)?-1:0);
          model=((raw_value+256)&511)-256;
        end
        if(tr.driven_sample) begin
          samples++;
          if(!$isunknown(tr.accumulator)) coverage.sample(tr.rst_n,tr.load_bias,tr.accumulate,last_bias,tr.pixel,$signed(tr.weight),$signed(tr.accumulator),overflow);
        end
      end
      expected=model; checks++;
      if(tr.accumulator !== expected) `uvm_error("COMPARE",$sformatf("async=%0b reset_n=%0b load=%0b accum=%0b bias=%0d pixel=%0b weight=%0d got=%0d expected=%0d",tr.async_sample,tr.rst_n,tr.load_bias,tr.accumulate,$signed(tr.bias),tr.pixel,$signed(tr.weight),$signed(tr.accumulator),model))
    endfunction
    function void check_phase(uvm_phase phase);
      super.check_phase(phase);
      if(expected_samples==0 || samples!=expected_samples || async_checks==0) `uvm_error("EMPTY_OR_LOST",$sformatf("samples=%0d expected=%0d async_checks=%0d",samples,expected_samples,async_checks))
    endfunction
    function void report_phase(uvm_phase phase);
      `uvm_info("UVM_CHECKS",$sformatf("UVM_CHECKS checks=%0d",checks),UVM_NONE)
      `uvm_info("UVM_COVERAGE",$sformatf("UVM_COVERAGE percent=%0.2f",coverage.get_inst_coverage()),UVM_NONE)
    endfunction
  endclass

  class mac_env extends uvm_env;
    uvm_sequencer#(mac_item) sequencer;
    mac_driver driver; mac_monitor monitor; mac_scoreboard scoreboard;
    `uvm_component_utils(mac_env)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      sequencer=uvm_sequencer#(mac_item)::type_id::create("sequencer",this);
      driver=mac_driver::type_id::create("driver",this); monitor=mac_monitor::type_id::create("monitor",this); scoreboard=mac_scoreboard::type_id::create("scoreboard",this);
    endfunction
    function void connect_phase(uvm_phase phase); driver.seq_item_port.connect(sequencer.seq_item_export); monitor.ap.connect(scoreboard.imp); endfunction
  endclass

  class tiny_bw_mac_test extends uvm_test;
    mac_env env;
    `uvm_component_utils(tiny_bw_mac_test)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase); super.build_phase(phase); env=mac_env::type_id::create("env",this); endfunction
    task run_phase(uvm_phase phase);
      mac_sequence seq=mac_sequence::type_id::create("seq");
      phase.raise_objection(this); seq.start(env.sequencer); env.scoreboard.expected_samples=seq.sent;
      #20; phase.drop_objection(this);
    endtask
  endclass
endpackage
