class tiny_bw_core_driver extends uvm_driver #(tiny_bw_core_item);
  `uvm_component_utils(tiny_bw_core_driver)
  virtual tiny_bw_core_if vif;
  function new(string name, uvm_component parent); super.new(name,parent); endfunction
  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual tiny_bw_core_if)::get(this,"","vif",vif))
      `uvm_fatal("NO_VIF", "tiny_bw_core_if was not configured")
  endfunction
  task run_phase(uvm_phase phase);
    forever begin
      seq_item_port.get_next_item(req);
      @(negedge vif.clk);
      if (req.reset_request) begin
        // Assert/reset release away from clock edges; monitor checks async clear.
        #1; vif.command_fire=0; vif.rst_n=0;
        @(negedge vif.clk); #1; vif.rst_n=1;
      end else begin
        vif.command_fire=req.command_fire; vif.command=req.command;
        vif.address=req.address; vif.data=req.data;
      end
      @(posedge vif.clk); #2;
      seq_item_port.item_done();
    end
  endtask
endclass
