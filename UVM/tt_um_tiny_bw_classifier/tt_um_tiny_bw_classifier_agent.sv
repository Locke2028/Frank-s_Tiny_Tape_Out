class tt_um_tiny_bw_classifier_agent extends uvm_agent;
  `uvm_component_utils(tt_um_tiny_bw_classifier_agent)
  tt_um_tiny_bw_classifier_sequencer sequencer;
  tt_um_tiny_bw_classifier_driver driver;
  tt_um_tiny_bw_classifier_monitor monitor;
  function new(string name, uvm_component parent); super.new(name,parent); endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    sequencer=tt_um_tiny_bw_classifier_sequencer::type_id::create("sequencer",this);
    driver=tt_um_tiny_bw_classifier_driver::type_id::create("driver",this);
    monitor=tt_um_tiny_bw_classifier_monitor::type_id::create("monitor",this);
  endfunction
  function void connect_phase(uvm_phase phase);
    super.connect_phase(phase); driver.seq_item_port.connect(sequencer.seq_item_export);
  endfunction
endclass
