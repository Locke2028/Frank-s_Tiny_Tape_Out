class tt_um_tiny_bw_classifier_sample extends uvm_sequence_item;
  logic rst_n, valid;
  logic [1:0] command;
  logic [7:0] data, read_data, io_out, io_oe;
  logic ena;
  logic [4:0] unused_inputs;
  logic busy, done, error;
  bit asynchronous_reset;
  `uvm_object_utils(tt_um_tiny_bw_classifier_sample)
  function new(string name="tt_um_tiny_bw_classifier_sample"); super.new(name); endfunction
endclass
