class tt_um_tiny_bw_classifier_test extends uvm_test;
  `uvm_component_utils(tt_um_tiny_bw_classifier_test)
  tt_um_tiny_bw_classifier_env env;
  function new(string name, uvm_component parent);
    super.new(name,parent);
  endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    env=tt_um_tiny_bw_classifier_env::type_id::create("env",this);
  endfunction
  task run_phase(uvm_phase phase);
    tt_um_tiny_bw_classifier_sequence seq=tt_um_tiny_bw_classifier_sequence::type_id::create("sequence");
    performance_sequence perf=performance_sequence::type_id::create("performance_sequence");
    phase.raise_objection(this);
    seq.start(env.agent.sequencer);
    perf.vif=env.agent.driver.vif;
    perf.start(env.agent.sequencer);
    phase.drop_objection(this);
  endtask
endclass
