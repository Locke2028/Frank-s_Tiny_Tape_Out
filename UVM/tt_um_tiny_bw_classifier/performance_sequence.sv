class performance_sequence extends tt_um_tiny_bw_classifier_sequence;
  `uvm_object_utils(performance_sequence)
  virtual tt_um_tiny_bw_classifier_if vif;
  int fd, count=128;
  string profile;
  int transaction;
  function new(string name="performance_sequence"); super.new(name); endfunction

  // Labels define workload boundaries only. Actual accept/done/read events and
  // busy occupancy come from the independent monitor trace.
  function void mark(string phase_name, string edge_name);
    $fdisplay(fd,"{\"profile\":\"%s\",\"transaction\":%0d,\"phase\":\"%s\",\"edge\":\"%s\",\"time_ps\":%0d}",
      profile,transaction,phase_name,edge_name,longint'($realtime*1000.0));
  endfunction
  task wait_for_completion();
    int timeout_cycles=0;
    while(vif.busy || !vif.done) begin
      cycle(0);
      timeout_cycles++;
      if(timeout_cycles>100) `uvm_fatal("PERF_TIMEOUT","No completion within 100 cycles")
    end
  endtask
  task model_only(bit stream, bit [7:0] weights[16], bit [7:0] b0, bit [7:0] b1);
    if(stream) begin
      for(int bank=0;bank<2;bank++) begin
        address(8'h10+bank*8);
        for(int i=0;i<8;i++) command(1,weights[bank*8+i]);
      end
    end else begin
      for(int i=0;i<16;i++) write_byte(8'h10+i,weights[i]);
    end
    write_byte(8'h20,b0); write_byte(8'h21,b1);
  endtask
  task body();
    bit [7:0] weights[16],b0,b1;
    bit [15:0] image;
    bit reload,stream,class_only;
    void'($value$plusargs("PERF_N=%d",count));
    if(count<16) `uvm_fatal("PERF_COUNT","At least 16 transactions required per profile")
    fd=$fopen("performance_markers.jsonl","w");
    if(!fd) `uvm_fatal("PERF_FILE","Cannot open performance markers")
    for(int mode=0;mode<4;mode++) begin
      case(mode)
        0: profile="reuse_full";
        1: profile="reuse_class";
        2: profile="reload_full";
        3: profile="stream_reload_full";
      endcase
      reload=(mode>=2); stream=(mode==3); class_only=(mode==1);
      reset_dut();
      foreach(weights[i]) weights[i]=$urandom;
      b0=$urandom; b1=$urandom;
      model_only(0,weights,b0,b1);
      cycle(0); // Commit the final preload write outside the measured window.
      transaction=-1;
      mark("window","begin");
      for(transaction=0;transaction<count;transaction++) begin
        case(transaction%4)
          0: image=16'h0000;
          1: image=16'hffff;
          2: image=16'h0001 << ((transaction/4)%16);
          3: image=$urandom;
        endcase
        mark("transaction","begin");
        if(reload) begin
          foreach(weights[i]) weights[i]=$urandom;
          b0=$urandom; b1=$urandom;
          mark("model_load","begin");
          model_only(stream,weights,b0,b1);
          mark("model_load","end");
        end
        mark("image_input","begin");
        write_byte(0,image[7:0]); write_byte(1,image[15:8]);
        mark("image_input","end");
        mark("launch","begin");
        command(2);
        mark("launch","end");
        mark("compute_wait","begin");
        wait_for_completion();
        mark("compute_wait","end");
        mark("result_read","begin");
        if(!class_only) begin
          read_byte(8'h30); read_byte(8'h31);
          read_byte(8'h32); read_byte(8'h33);
        end
        read_byte(8'h34);
        mark("result_read","end");
        mark("transaction","end");
        if(vif.error) `uvm_error("PERF_ERROR","Legal performance workload asserted error")
      end
      mark("window","end");
      `uvm_info("PERF_PROFILE",$sformatf("profile=%s transactions=%0d",profile,count),UVM_LOW)
    end
    $fclose(fd);
    cycle(0);
  endtask
endclass
