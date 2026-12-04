class tiny_bw_core_monitor extends uvm_monitor;
  `uvm_component_utils(tiny_bw_core_monitor)
  virtual tiny_bw_core_if vif;
  uvm_analysis_port #(tiny_bw_core_sample) ap;
  function new(string name, uvm_component parent); super.new(name,parent); ap=new("ap",this); endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual tiny_bw_core_if)::get(this,"","vif",vif))
      `uvm_fatal("NO_VIF", "tiny_bw_core_if was not configured")
  endfunction
  function void sample_outputs(tiny_bw_core_sample s);
    s.read_data=vif.read_data; s.busy=vif.busy; s.done=vif.done;
    s.error=vif.error;
  endfunction
  task run_phase(uvm_phase phase);
    fork
      forever begin
        tiny_bw_core_sample s;
        @(posedge vif.clk);
        s=tiny_bw_core_sample::type_id::create("cycle_sample");
        s.rst_n=vif.rst_n; s.command_fire=vif.command_fire;
        s.command=vif.command; s.address=vif.address; s.data=vif.data;
        #1; sample_outputs(s); ap.write(s);
      end
      forever begin
        tiny_bw_core_sample s;
        @(negedge vif.rst_n);
        s=tiny_bw_core_sample::type_id::create("async_reset_sample");
        s.rst_n=0; s.asynchronous_reset=1;
        #1; sample_outputs(s); ap.write(s);
      end
    join
  endtask
endclass
