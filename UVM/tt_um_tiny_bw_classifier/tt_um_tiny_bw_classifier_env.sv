class tt_um_tiny_bw_classifier_env extends uvm_env;
  `uvm_component_utils(tt_um_tiny_bw_classifier_env)
  tt_um_tiny_bw_classifier_agent agent;
  performance_trace perf_trace;
  tt_um_tiny_bw_classifier_scoreboard scoreboard;
  function new(string name, uvm_component parent); super.new(name,parent); endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    perf_trace=performance_trace::type_id::create("perf_trace",this);
    agent=tt_um_tiny_bw_classifier_agent::type_id::create("agent",this);
    scoreboard=tt_um_tiny_bw_classifier_scoreboard::type_id::create("scoreboard",this);
  endfunction
  function void connect_phase(uvm_phase phase);
    agent.monitor.ap.connect(perf_trace.analysis_export);
    super.connect_phase(phase); agent.monitor.ap.connect(scoreboard.analysis_export);
  endfunction
endclass
