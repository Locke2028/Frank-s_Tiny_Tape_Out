class tiny_bw_core_item extends uvm_sequence_item;
  rand bit command_fire;
  rand bit [1:0] command;
  rand bit [7:0] address, data;
  bit reset_request;
  `uvm_object_utils(tiny_bw_core_item)
  function new(string name="tiny_bw_core_item"); super.new(name); endfunction
endclass
