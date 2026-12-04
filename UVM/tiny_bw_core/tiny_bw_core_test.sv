class tiny_bw_core_test extends uvm_test;
  `uvm_component_utils(tiny_bw_core_test)
  tiny_bw_core_env env;
  function new(string name, uvm_component parent); super.new(name,parent); endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    env=tiny_bw_core_env::type_id::create("env",this);
  endfunction
  task run_phase(uvm_phase phase);
    tiny_bw_core_sequence seq=tiny_bw_core_sequence::type_id::create("sequence");
    phase.raise_objection(this);
    seq.start(env.agent.sequencer);
    phase.drop_objection(this);
  endtask
endclass
