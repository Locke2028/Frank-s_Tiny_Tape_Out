`timescale 1ns/1ps
package tiny_bw_hostif_uvm_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  class hostif_item extends uvm_sequence_item;
    rand bit reset,async_reset,valid;
    rand bit [1:0] command;
    rand bit [7:0] data;
    logic rst_n,fire_before,fire_after;
    logic [7:0] address_before,address_after;
    bit async_sample,driven_sample;
    constraint c_reset { async_reset -> !reset; reset dist {0:=95,1:=5}; async_reset dist {0:=98,1:=2}; }
    `uvm_object_utils(hostif_item)
    function new(string name="hostif_item"); super.new(name); endfunction
  endclass

  class hostif_sequence extends uvm_sequence#(hostif_item);
    int unsigned sent=0;
    `uvm_object_utils(hostif_sequence)
    function new(string name="hostif_sequence"); super.new(name); endfunction
    task send_op(bit reset,bit async_reset,bit valid,int command,int data);
      hostif_item tr=hostif_item::type_id::create("tr");
      start_item(tr); tr.reset=reset; tr.async_reset=async_reset;
      tr.valid=valid; tr.command=command; tr.data=data;
      finish_item(tr); sent++;
    endtask
    task body();
      int n_random=1000;
      void'($value$plusargs("N_RANDOM=%d",n_random));
      if(n_random<0) `uvm_fatal("ARGS","N_RANDOM must be nonnegative")
      send_op(1,0,0,0,0);
      // Every address value is latched on its own valid rising event.
      for(int a=0;a<256;a++) begin
        send_op(0,0,0,0,~a);
        send_op(0,0,1,0,a);
        send_op(0,0,1,0,~a); // Held valid must not replace the address.
      end
      // Every command in idle, fresh-valid, and held-valid states. Change
      // command and data while valid stays high to reject phantom commands.
      for(int c=0;c<4;c++) begin
        send_op(0,0,0,c,8'h39);
        send_op(0,0,1,c,8'h80+c);
        send_op(0,0,1,c,8'h31+c);
        for(int changed=0;changed<4;changed++) send_op(0,0,1,changed,8'hf0+changed);
        send_op(0,0,0,c,8'h15);
      end
      // fire is deliberately NOT gated by reset: valid=1 during reset
      // produces fire=1, but address remains zero until a released clock.
      send_op(1,0,1,0,8'hcc);
      send_op(0,0,1,0,8'h55);
      send_op(0,0,1,0,8'haa);
      send_op(0,1,1,0,8'h33);
      send_op(0,0,1,0,8'ha5);
      send_op(0,0,0,0,0);
      send_op(0,1,0,3,8'hff);
      send_op(0,0,0,3,0);
      repeat(n_random) begin
        hostif_item tr=hostif_item::type_id::create("random_tr");
        start_item(tr);
        if(!tr.randomize()) `uvm_fatal("RAND","hostif randomization failed")
        finish_item(tr); sent++;
      end
      send_op(0,0,0,0,0);
    endtask
  endclass

  class hostif_driver extends uvm_driver#(hostif_item);
    virtual tiny_bw_hostif_if vif;
    `uvm_component_utils(hostif_driver)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      if(!uvm_config_db#(virtual tiny_bw_hostif_if)::get(this,"","vif",vif)) `uvm_fatal("VIF","missing interface")
    endfunction
    task run_phase(uvm_phase phase);
      forever begin
        seq_item_port.get_next_item(req); @(negedge vif.clk);
        vif.valid=req.valid; vif.command=req.command; vif.data=req.data;
        vif.rst_n=!req.reset; vif.sample_toggle=~vif.sample_toggle;
        if(req.async_reset) begin #2; vif.rst_n=0; end
        @(posedge vif.clk); #2; seq_item_port.item_done();
      end
    endtask
  endclass

  class hostif_monitor extends uvm_monitor;
    virtual tiny_bw_hostif_if vif;
    uvm_analysis_port#(hostif_item) ap;
    bit last_toggle=0,started=0;
    `uvm_component_utils(hostif_monitor)
    function new(string name,uvm_component parent); super.new(name,parent); ap=new("ap",this); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      if(!uvm_config_db#(virtual tiny_bw_hostif_if)::get(this,"","vif",vif)) `uvm_fatal("VIF","missing interface")
    endfunction
    task run_phase(uvm_phase phase);
      fork
        forever begin
          hostif_item tr;
          @(posedge vif.clk);
          // The first sequence item follows an initial reset clock. Avoid
          // treating pre-reset power-up state as a functional transaction.
          if(!started && vif.sample_toggle==last_toggle) continue;
          started=1;
          tr=hostif_item::type_id::create("observed_cycle");
          tr.rst_n=vif.rst_n; tr.valid=vif.valid; tr.command=vif.command; tr.data=vif.data;
          // Active region sees the fire consumed by the RTL at this edge.
          tr.fire_before=vif.command_fire; tr.address_before=vif.address;
          tr.driven_sample=(vif.sample_toggle!=last_toggle); last_toggle=vif.sample_toggle;
          // After NBA, valid_previous changes and usually removes fire.
          #1; tr.fire_after=vif.command_fire; tr.address_after=vif.address; ap.write(tr);
        end
        forever begin
          hostif_item tr;
          @(negedge vif.rst_n); #1;
          tr=hostif_item::type_id::create("observed_async_reset");
          tr.async_sample=1; tr.valid=vif.valid;
          tr.fire_after=vif.command_fire; tr.address_after=vif.address; ap.write(tr);
        end
      join
    endtask
  endclass

  class hostif_scoreboard extends uvm_scoreboard;
    uvm_analysis_imp#(hostif_item,hostif_scoreboard) imp;
    bit previous_valid=0;
    bit [7:0] model_address=0;
    int unsigned checks=0,samples=0,async_checks=0,expected_samples=0;
    covergroup coverage with function sample(bit rst_n,bit valid,int command,int state,bit fire,int address);
      option.per_instance=1;
      reset_state: coverpoint rst_n;
      valid_level: coverpoint valid;
      reset_valid: cross reset_state,valid_level;
      command_kind: coverpoint command iff(rst_n) { bins all_commands[]={[0:3]}; }
      valid_state: coverpoint state iff(rst_n) { bins idle={0}; bins fresh={1}; bins held={2}; }
      command_states: cross command_kind,valid_state;
      fire_value: coverpoint fire;
      latched_address: coverpoint address iff(rst_n && command==0 && fire) { bins all_addresses[]={[0:255]}; }
    endgroup
    `uvm_component_utils(hostif_scoreboard)
    function new(string name,uvm_component parent); super.new(name,parent); imp=new("imp",this); coverage=new(); endfunction
    function void write(hostif_item tr);
      bit expected_fire_before,expected_fire_after;
      int valid_state;
      if(tr.async_sample) begin
        previous_valid=0; model_address=0; async_checks++; checks+=2;
        if(tr.address_after !== 8'h00) `uvm_error("ASYNC_ADDRESS",$sformatf("async reset address=%h expected=00",tr.address_after))
        if(tr.fire_after !== tr.valid) `uvm_error("ASYNC_FIRE",$sformatf("async reset valid=%b fire=%b expected=%b",tr.valid,tr.fire_after,tr.valid))
      end else begin
        expected_fire_before=tr.valid && !previous_valid;
        valid_state=!tr.valid ? 0 : (previous_valid ? 2 : 1);
        checks+=4;
        if(tr.fire_before !== expected_fire_before) `uvm_error("FIRE_BEFORE",$sformatf("valid=%b previous=%b cmd=%0d prefire=%b expected=%b",tr.valid,previous_valid,tr.command,tr.fire_before,expected_fire_before))
        if(tr.address_before !== model_address) `uvm_error("ADDRESS_BEFORE",$sformatf("pre-address=%h expected=%h",tr.address_before,model_address))
        if(!tr.rst_n) begin previous_valid=0; model_address=0; end
        else begin
          if(expected_fire_before && tr.command==0) model_address=tr.data;
          previous_valid=tr.valid;
        end
        expected_fire_after=tr.valid && !previous_valid;
        if(tr.fire_after !== expected_fire_after) `uvm_error("FIRE_AFTER",$sformatf("reset_n=%b valid=%b postfire=%b expected=%b",tr.rst_n,tr.valid,tr.fire_after,expected_fire_after))
        if(tr.address_after !== model_address) `uvm_error("ADDRESS_AFTER",$sformatf("cmd=%0d data=%h post-address=%h expected=%h",tr.command,tr.data,tr.address_after,model_address))
        if(tr.driven_sample) begin
          samples++;
          if(!$isunknown({tr.fire_before,tr.address_after})) coverage.sample(tr.rst_n,tr.valid,tr.command,valid_state,tr.fire_before,tr.address_after);
        end
      end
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

  class hostif_env extends uvm_env;
    uvm_sequencer#(hostif_item) sequencer;
    hostif_driver driver; hostif_monitor monitor; hostif_scoreboard scoreboard;
    `uvm_component_utils(hostif_env)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      sequencer=uvm_sequencer#(hostif_item)::type_id::create("sequencer",this);
      driver=hostif_driver::type_id::create("driver",this); monitor=hostif_monitor::type_id::create("monitor",this); scoreboard=hostif_scoreboard::type_id::create("scoreboard",this);
    endfunction
    function void connect_phase(uvm_phase phase); driver.seq_item_port.connect(sequencer.seq_item_export); monitor.ap.connect(scoreboard.imp); endfunction
  endclass

  class tiny_bw_hostif_test extends uvm_test;
    hostif_env env;
    `uvm_component_utils(tiny_bw_hostif_test)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase); super.build_phase(phase); env=hostif_env::type_id::create("env",this); endfunction
    task run_phase(uvm_phase phase);
      hostif_sequence seq=hostif_sequence::type_id::create("seq");
      phase.raise_objection(this); seq.start(env.sequencer); env.scoreboard.expected_samples=seq.sent;
      #20; phase.drop_objection(this);
    endtask
  endclass
endpackage
