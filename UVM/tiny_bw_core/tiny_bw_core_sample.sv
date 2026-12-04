class tiny_bw_core_sample extends uvm_sequence_item;
  logic rst_n, command_fire;
  logic [1:0] command;
  logic [7:0] address, data, read_data;
  logic busy, done, error;
  bit asynchronous_reset;
  `uvm_object_utils(tiny_bw_core_sample)
  function new(string name="tiny_bw_core_sample"); super.new(name); endfunction
endclass
