// Passive subscriber: timestamps public-pin samples, independent of the reference
// model's scheduled completion. Async reset samples do not count as clock cycles.
class performance_trace extends uvm_subscriber #(tt_um_tiny_bw_classifier_sample);
  `uvm_component_utils(performance_trace)
  int fd;
  longint cycle_index;
  function new(string name, uvm_component parent); super.new(name,parent); endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    fd=$fopen("performance_trace.jsonl","w");
    if(!fd) `uvm_fatal("PERF_FILE","Cannot open performance trace")
  endfunction
  function void write(tt_um_tiny_bw_classifier_sample s);
    if(!s.asynchronous_reset) cycle_index++;
    // Quote four-state values so startup X and reset-only unspecified inputs
    // remain lossless, valid JSON instead of unquoted x tokens.
    $fdisplay(fd,"{\"cycle\":%0d,\"time_ps\":%0d,\"async_reset\":%0d,\"rst_n\":\"%0d\",\"valid\":\"%0d\",\"command\":\"%0d\",\"data\":\"%0d\",\"busy\":\"%0d\",\"done\":\"%0d\",\"error\":\"%0d\",\"read_data\":\"%0d\"}",
      cycle_index,longint'($realtime*1000.0),s.asynchronous_reset,s.rst_n,
      s.valid,s.command,s.data,s.busy,s.done,s.error,s.read_data);
  endfunction
  function void final_phase(uvm_phase phase);
    if(fd) $fclose(fd);
    super.final_phase(phase);
  endfunction
endclass
