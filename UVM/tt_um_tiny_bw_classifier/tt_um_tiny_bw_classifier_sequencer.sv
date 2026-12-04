class tt_um_tiny_bw_classifier_sequencer extends uvm_sequencer #(tt_um_tiny_bw_classifier_item);
  `uvm_component_utils(tt_um_tiny_bw_classifier_sequencer)
  function new(string name, uvm_component parent);
    super.new(name,parent);
  endfunction
endclass
