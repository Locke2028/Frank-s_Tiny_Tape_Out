class tt_um_tiny_bw_classifier_item extends uvm_sequence_item;
  rand bit valid;
  rand bit [1:0] command;
  rand bit [7:0] data;
  rand bit ena;
  rand bit [4:0] unused_inputs;
  bit reset_request;
  `uvm_object_utils(tt_um_tiny_bw_classifier_item)
  function new(string name="tt_um_tiny_bw_classifier_item"); super.new(name); endfunction
endclass
