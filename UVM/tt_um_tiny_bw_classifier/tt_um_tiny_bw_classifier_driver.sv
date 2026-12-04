class tt_um_tiny_bw_classifier_driver extends uvm_driver #(tt_um_tiny_bw_classifier_item);
  `uvm_component_utils(tt_um_tiny_bw_classifier_driver)
  virtual tt_um_tiny_bw_classifier_if vif;
  function new(string name, uvm_component parent); super.new(name,parent); endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual tt_um_tiny_bw_classifier_if)::get(this,"","vif",vif))
      `uvm_fatal("NO_VIF", "tt_um_tiny_bw_classifier_if was not configured")
  endfunction
  task run_phase(uvm_phase phase);
    forever begin
      seq_item_port.get_next_item(req);
      @(negedge vif.clk);
      if (req.reset_request) begin
        // Assert/reset release away from clock edges; monitor checks async clear.
        #1; vif.valid=0; vif.rst_n=0;
        @(negedge vif.clk); #1; vif.rst_n=1;
      end else begin
        vif.valid=req.valid; vif.command=req.command;
        vif.data=req.data;
        vif.ena=req.ena; vif.unused_inputs=req.unused_inputs;
      end
      @(posedge vif.clk); #2;
      seq_item_port.item_done();
    end
  endtask
endclass
