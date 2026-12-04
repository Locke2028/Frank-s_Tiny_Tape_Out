`timescale 1ns/1ps
package tiny_bw_classifier_uvm_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  class classifier_item extends uvm_sequence_item;
    rand bit signed [8:0] score_zero, score_one;
    logic class_id;
    `uvm_object_utils(classifier_item)
    function new(string name="classifier_item"); super.new(name); endfunction
  endclass

  class classifier_sequence extends uvm_sequence#(classifier_item);
    bit exhaustive = 0;
    int unsigned sent = 0;
    `uvm_object_utils(classifier_sequence)
    function new(string name="classifier_sequence"); super.new(name); endfunction
    task send_scores(int a, int b);
      classifier_item tr = classifier_item::type_id::create("tr");
      start_item(tr); tr.score_zero=a; tr.score_one=b; finish_item(tr); sent++;
    endtask
    task body();
      int n_random=1000;
      int boundary[7]='{-256,-255,-1,0,1,254,255};
      void'($value$plusargs("N_RANDOM=%d",n_random));
      if (n_random<0) `uvm_fatal("ARGS","N_RANDOM must be nonnegative")
      if (exhaustive) begin
        for (int a=-256;a<=255;a++)
          for (int b=-256;b<=255;b++) send_scores(a,b);
      end else begin
        foreach (boundary[a]) foreach (boundary[b]) send_scores(boundary[a],boundary[b]);
        repeat (n_random) begin
          classifier_item tr=classifier_item::type_id::create("random_tr");
          start_item(tr);
          if (!tr.randomize()) `uvm_fatal("RAND","classifier randomization failed")
          finish_item(tr); sent++;
        end
      end
    endtask
  endclass

  class classifier_driver extends uvm_driver#(classifier_item);
    virtual tiny_bw_classifier_if vif;
    `uvm_component_utils(classifier_driver)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      if(!uvm_config_db#(virtual tiny_bw_classifier_if)::get(this,"","vif",vif)) `uvm_fatal("VIF","missing interface")
    endfunction
    task run_phase(uvm_phase phase);
      forever begin
        seq_item_port.get_next_item(req);
        @(negedge vif.clk);
        vif.score_zero=req.score_zero; vif.score_one=req.score_one;
        vif.sample_toggle=~vif.sample_toggle;
        @(posedge vif.clk); #2;
        seq_item_port.item_done();
      end
    endtask
  endclass

  class classifier_monitor extends uvm_monitor;
    virtual tiny_bw_classifier_if vif;
    uvm_analysis_port#(classifier_item) ap;
    bit last_toggle=0;
    `uvm_component_utils(classifier_monitor)
    function new(string name,uvm_component parent); super.new(name,parent); ap=new("ap",this); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      if(!uvm_config_db#(virtual tiny_bw_classifier_if)::get(this,"","vif",vif)) `uvm_fatal("VIF","missing interface")
    endfunction
    task run_phase(uvm_phase phase);
      forever begin
        @(posedge vif.clk);
        if(vif.sample_toggle!=last_toggle) begin
          classifier_item tr=classifier_item::type_id::create("observed");
          last_toggle=vif.sample_toggle;
          tr.score_zero=vif.score_zero; tr.score_one=vif.score_one; tr.class_id=vif.class_id;
          ap.write(tr);
        end
      end
    endtask
  endclass

  class classifier_scoreboard extends uvm_scoreboard;
    uvm_analysis_imp#(classifier_item,classifier_scoreboard) imp;
    int unsigned checks=0, expected_samples=0;
    covergroup coverage with function sample(int a,int b,int relation,bit result);
      option.per_instance=1;
      a_range: coverpoint a { bins min={-256}; bins neg={[-255:-1]}; bins zero={0}; bins pos={[1:254]}; bins max={255}; }
      b_range: coverpoint b { bins min={-256}; bins neg={[-255:-1]}; bins zero={0}; bins pos={[1:254]}; bins max={255}; }
      ranges: cross a_range,b_range;
      ordering: coverpoint relation { bins lower={-1}; bins tie={0}; bins higher={1}; }
      output_class: coverpoint result;
    endgroup
    `uvm_component_utils(classifier_scoreboard)
    function new(string name,uvm_component parent); super.new(name,parent); imp=new("imp",this); coverage=new(); endfunction
    function void write(classifier_item tr);
      int a,b,relation;
      bit expected;
      a=$signed(tr.score_zero); b=$signed(tr.score_one);
      expected=(b>a); relation=(b>a)?1:((b<a)?-1:0);
      checks++;
      if (tr.class_id !== expected) `uvm_error("COMPARE",$sformatf("scores=(%0d,%0d), class=%b expected=%b",a,b,tr.class_id,expected))
      if(!$isunknown(tr.class_id)) coverage.sample(a,b,relation,tr.class_id);
    endfunction
    function void check_phase(uvm_phase phase);
      super.check_phase(phase);
      if(expected_samples==0 || checks!=expected_samples) `uvm_error("EMPTY_OR_LOST",$sformatf("checked=%0d expected=%0d",checks,expected_samples))
    endfunction
    function void report_phase(uvm_phase phase);
      `uvm_info("UVM_CHECKS",$sformatf("UVM_CHECKS checks=%0d",checks),UVM_NONE)
      `uvm_info("UVM_COVERAGE",$sformatf("UVM_COVERAGE percent=%0.2f",coverage.get_inst_coverage()),UVM_NONE)
    endfunction
  endclass

  class classifier_env extends uvm_env;
    uvm_sequencer#(classifier_item) sequencer;
    classifier_driver driver;
    classifier_monitor monitor;
    classifier_scoreboard scoreboard;
    `uvm_component_utils(classifier_env)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      sequencer=uvm_sequencer#(classifier_item)::type_id::create("sequencer",this);
      driver=classifier_driver::type_id::create("driver",this);
      monitor=classifier_monitor::type_id::create("monitor",this);
      scoreboard=classifier_scoreboard::type_id::create("scoreboard",this);
    endfunction
    function void connect_phase(uvm_phase phase);
      driver.seq_item_port.connect(sequencer.seq_item_export); monitor.ap.connect(scoreboard.imp);
    endfunction
  endclass

  class tiny_bw_classifier_test extends uvm_test;
    classifier_env env;
    bit exhaustive=0;
    `uvm_component_utils(tiny_bw_classifier_test)
    function new(string name,uvm_component parent); super.new(name,parent); endfunction
    function void build_phase(uvm_phase phase); super.build_phase(phase); env=classifier_env::type_id::create("env",this); endfunction
    task run_phase(uvm_phase phase);
      classifier_sequence seq=classifier_sequence::type_id::create("seq");
      phase.raise_objection(this); seq.exhaustive=exhaustive;
      seq.start(env.sequencer); env.scoreboard.expected_samples=seq.sent;
      #10; phase.drop_objection(this);
    endtask
  endclass

  class tiny_bw_classifier_exhaustive_test extends tiny_bw_classifier_test;
    `uvm_component_utils(tiny_bw_classifier_exhaustive_test)
    function new(string name,uvm_component parent); super.new(name,parent); exhaustive=1; endfunction
  endclass
endpackage
