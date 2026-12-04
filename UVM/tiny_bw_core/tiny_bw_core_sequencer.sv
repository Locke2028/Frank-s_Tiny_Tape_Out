class tiny_bw_core_sequencer extends uvm_sequencer #(tiny_bw_core_item);
  `uvm_component_utils(tiny_bw_core_sequencer)
  function new(string name, uvm_component parent);
    super.new(name,parent);
  endfunction
endclass
