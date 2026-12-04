class tt_um_tiny_bw_classifier_monitor extends uvm_monitor;
  `uvm_component_utils(tt_um_tiny_bw_classifier_monitor)
  virtual tt_um_tiny_bw_classifier_if vif;
  uvm_analysis_port #(tt_um_tiny_bw_classifier_sample) ap;
  function new(string name, uvm_component parent); super.new(name,parent); ap=new("ap",this); endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual tt_um_tiny_bw_classifier_if)::get(this,"","vif",vif))
      `uvm_fatal("NO_VIF", "tt_um_tiny_bw_classifier_if was not configured")
  endfunction
  function void sample_outputs(tt_um_tiny_bw_classifier_sample s);
    s.read_data=vif.read_data; s.busy=vif.busy; s.done=vif.done;
    s.error=vif.error; s.io_out=vif.io_out; s.io_oe=vif.io_oe;
  endfunction
  task run_phase(uvm_phase phase);
    fork
      forever begin
        tt_um_tiny_bw_classifier_sample s;
        @(posedge vif.clk);
        s=tt_um_tiny_bw_classifier_sample::type_id::create("cycle_sample");
        s.rst_n=vif.rst_n; s.valid=vif.valid;
        s.command=vif.command; s.data=vif.data;
        s.ena=vif.ena; s.unused_inputs=vif.unused_inputs;
        #1; sample_outputs(s); ap.write(s);
      end
      forever begin
        tt_um_tiny_bw_classifier_sample s;
        @(negedge vif.rst_n);
        s=tt_um_tiny_bw_classifier_sample::type_id::create("async_reset_sample");
        s.rst_n=0; s.asynchronous_reset=1;
        #1; sample_outputs(s); ap.write(s);
      end
    join
  endtask
endclass
