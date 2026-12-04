`uvm_analysis_imp_decl(_tt_um_tiny_bw_classifier)

class tt_um_tiny_bw_classifier_scoreboard extends uvm_scoreboard;
  `uvm_component_utils(tt_um_tiny_bw_classifier_scoreboard)
  uvm_analysis_imp_tt_um_tiny_bw_classifier #(tt_um_tiny_bw_classifier_sample,tt_um_tiny_bw_classifier_scoreboard) analysis_export;
  bit initialized;
  bit [15:0] pixels;
  int weights[32], biases[2], scores[2], pending_scores[2];
  bit model_busy, model_done, model_error, previous_valid;
  bit [7:0] model_address, model_read;
  int elapsed, cycles, checks, completed, reset_checks;
  int busy_rejections, endpoint_checks, illegal_reads, illegal_writes;
  bit [15:0] rejected_weight_reads_idle, rejected_weight_reads_busy;
  int stream_position[2], byte_groups[2], last_weight_cycle=-100;
  int stream_writes, minimum_gap_writes, pending_weight_resets, reused_inferences;
  int model_revision, last_start_revision=-1;
  bit [15:0] onehot_probes;

  // Protocol coverage is sampled from monitor transactions, not sequence intent.
  covergroup stream_coverage with function sample(int bank, int alias_index, int position, int gap, int lo, int hi);
    option.per_instance=1;
    cp_bank: coverpoint bank { bins c0={0}; bins c1={1}; }
    cp_alias: coverpoint alias_index { bins alias_index[]={[0:7]}; }
    cp_position: coverpoint position { bins byte_position[]={[0:7]}; }
    cp_gap: coverpoint gap { bins minimum={2}; bins longer={[3:1000000]}; }
    cp_low: coverpoint lo { bins nibble[]={[0:15]}; }
    cp_high: coverpoint hi { bins nibble[]={[0:15]}; }
    bank_x_position: cross cp_bank,cp_position;
    bank_x_alias: cross cp_bank,cp_alias;
  endgroup

  covergroup command_coverage with function sample(int command, bit busy);
    option.per_instance=1;
    cp_command: coverpoint command { bins addr={0}; bins write_cmd={1}; bins start={2}; bins read_cmd={3}; }
    cp_busy: coverpoint busy { bins idle={0}; bins running={1}; }
    command_x_busy: cross cp_command,cp_busy;
  endgroup
  covergroup result_coverage with function sample(int s0, int s1, bit cls, bit tied, int ones);
    option.per_instance=1;
    cp_score0: coverpoint s0 { bins minimum={-256}; bins negative={[-255:-1]}; bins zero={0}; bins positive={[1:238]}; bins maximum={239}; }
    cp_score1: coverpoint s1 { bins minimum={-256}; bins negative={[-255:-1]}; bins zero={0}; bins positive={[1:238]}; bins maximum={239}; }
    cp_class: coverpoint cls { bins zero={0}; bins one={1}; }
    cp_tie: coverpoint tied { bins different={0}; bins tied={1}; }
    cp_pixels: coverpoint ones { bins none={0}; bins partial={[1:15]}; bins all={16}; }
    class_x_tie: cross cp_class,cp_tie { ignore_bins impossible=binsof(cp_class.one)&&binsof(cp_tie.tied); }
  endgroup
  covergroup reset_coverage with function sample(bit was_busy);
    option.per_instance=1;
    cp_reset: coverpoint was_busy { bins idle={0}; bins abort_running={1}; }
  endgroup
  covergroup top_valid_coverage with function sample(bit prev, bit current);
    option.per_instance=1;
    cp_prev: coverpoint prev { bins low={0}; bins high={1}; }
    cp_current: coverpoint current { bins low={0}; bins high={1}; }
    valid_x_previous: cross cp_prev,cp_current;
  endgroup

  function new(string name, uvm_component parent);
    super.new(name,parent); analysis_export=new("analysis_export",this);
    stream_coverage=new;
    command_coverage=new; result_coverage=new; reset_coverage=new; top_valid_coverage=new;
  endfunction
  function int signed_nibble(bit [3:0] value);
    return value[3] ? int'(value)-16 : int'(value);
  endfunction
  function int signed_byte(bit [7:0] value);
    return value[7] ? int'(value)-256 : int'(value);
  endfunction
  function void clear_model();
    pixels=0; foreach(weights[i]) weights[i]=0;
    stream_position[0]=0; stream_position[1]=0; last_weight_cycle=-100;
    model_revision=0; last_start_revision=-1;
    foreach(biases[i]) begin biases[i]=0; scores[i]=0; pending_scores[i]=0; end
    model_busy=0; model_done=0; model_error=0; previous_valid=0;
    model_address=0; model_read=0; elapsed=0; initialized=1;
  endfunction
  // Architectural reference: each class is an ordered queue of 16 signed
  // integers. Append a byte as two weights. Never model RTL nibble shifting,
  // physical rotation or the MAC implementation.
  function void append_weight_byte(bit [7:0] address, bit [7:0] data);
    int bank, base, gap;
    bank=(address>=8'h18); base=bank*16; gap=cycles-last_weight_cycle;
    if(gap<2) `uvm_fatal("STIMULUS_PROTOCOL","Weight WRITE requires a commit clock before another weight WRITE")
    stream_coverage.sample(bank,address[2:0],stream_position[bank],gap,data[3:0],data[7:4]);
    if(gap==2) minimum_gap_writes++;
    for(int i=0;i<14;i++) weights[base+i]=weights[base+i+2];
    weights[base+14]=signed_nibble(data[3:0]);
    weights[base+15]=signed_nibble(data[7:4]);
    stream_position[bank]=(stream_position[bank]+1)%8;
    if(stream_position[bank]==0) byte_groups[bank]++;
    stream_writes++; last_weight_cycle=cycles;
  endfunction
  function bit [7:0] read_register(bit [7:0] address, output bit legal);
    legal=1;
    case(address)
      8'h00: return pixels[7:0];
      8'h01: return pixels[15:8];
      8'h20: return biases[0][7:0];
      8'h21: return biases[1][7:0];
      8'h30: return scores[0][7:0];
      8'h31: return {7'b0,scores[0][8]};
      8'h32: return scores[1][7:0];
      8'h33: return {7'b0,scores[1][8]};
      8'h34: return {7'b0,(scores[1]>scores[0])};
      default: begin
        // Weights remain in the reference model for inference, not READ.
        legal=0; return 0;
      end
    endcase
  endfunction
  function void check_outputs(tt_um_tiny_bw_classifier_sample s);
    checks+=4;
    if(s.read_data!==model_read)
      `uvm_error("READ_DATA",$sformatf("cycle=%0d cmd=%0d read expected=%02h actual=%02h",cycles,s.command,model_read,s.read_data))
    if(s.busy!==model_busy) `uvm_error("BUSY",$sformatf("cycle=%0d age=%0d expected=%b actual=%b",cycles,elapsed,model_busy,s.busy))
    if(s.done!==model_done) `uvm_error("DONE",$sformatf("cycle=%0d age=%0d expected=%b actual=%b",cycles,elapsed,model_done,s.done))
    if(s.error!==model_error) `uvm_error("ERROR_FLAG",$sformatf("cycle=%0d expected=%b actual=%b",cycles,model_error,s.error))
    checks+=2;
    if(s.io_oe!==8'h38) `uvm_error("IO_OE","uio_oe must always be 8'h38")
    if(s.io_out!=={2'b0,model_error,model_done,model_busy,3'b0})
      `uvm_error("IO_OUT","uio_out status/unused bits mismatch")
  endfunction
  function void write_tt_um_tiny_bw_classifier(tt_um_tiny_bw_classifier_sample s);
    bit was_busy, was_done, was_error, effective_fire, legal;
    bit [7:0] address;
    int old_age, ones;
    if(!s.rst_n) begin
      if(s.asynchronous_reset) begin reset_coverage.sample(model_busy); reset_checks++; end
      if(s.asynchronous_reset && cycles==last_weight_cycle) pending_weight_resets++;
      clear_model(); check_outputs(s); return;
    end
    if(!initialized) return; // Initial reset is required by check_phase.
    cycles++;
    was_busy=model_busy; was_done=model_done; was_error=model_error; old_age=elapsed;
    effective_fire=s.valid && !previous_valid;
    address=model_address;
    top_valid_coverage.sample(previous_valid,s.valid);
    // Read/status observes the pre-edge architectural state. Infer the entire
    // dot product once at START, then schedule architectural publication.
    if(effective_fire) begin
      command_coverage.sample(s.command,was_busy);
      if(was_busy && old_age==33) endpoint_checks++;
      if(s.command==3 && address>=8'h10 && address<=8'h1f) begin
        if(was_busy) rejected_weight_reads_busy[address-8'h10]=1;
        else rejected_weight_reads_idle[address-8'h10]=1;
      end
      if(s.command==1 && !was_busy && (address<=1 || (address>=8'h10 && address<=8'h21))) model_revision++;
      case(s.command)
        0: model_address=s.data;
        1: begin
          if(was_busy) begin model_error=1; busy_rejections++; end
          else if(address==0) pixels[7:0]=s.data;
          else if(address==1) pixels[15:8]=s.data;
          else if(address>=8'h10 && address<=8'h1f) begin
            append_weight_byte(address,s.data);
          end else if(address==8'h20 || address==8'h21) biases[address[0]]=signed_byte(s.data);
          else begin model_error=1; illegal_writes++; end
        end
        2: begin
          if(was_busy) begin model_error=1; busy_rejections++; end
          else begin
            if(last_start_revision==model_revision) reused_inferences++;
            last_start_revision=model_revision;
            foreach(pending_scores[c]) begin
              pending_scores[c]=biases[c];
              for(int i=0;i<16;i++) if(pixels[i]) pending_scores[c]+=weights[c*16+i];
            end
            model_busy=1; model_done=0; model_error=0; elapsed=0;
          end
        end
        3: begin
          if(address==8'h3f) model_read={5'b0,was_error,was_done,was_busy};
          else if(was_busy) begin model_read=0; model_error=1; busy_rejections++; end
          else begin
            model_read=read_register(address,legal);
            if(!legal) begin model_error=1; illegal_reads++; end
          end
        end
      endcase
    end
    if(was_busy) begin
      elapsed=old_age+1;
      if(elapsed==17) scores[0]=pending_scores[0];
      if(elapsed==34) begin
        scores[1]=pending_scores[1]; model_busy=0; model_done=1; completed++;
        ones=$countones(pixels);
        if(ones==1) onehot_probes|=pixels;
        result_coverage.sample(scores[0],scores[1],scores[1]>scores[0],scores[0]==scores[1],ones);
      end
    end
    previous_valid=s.valid;
    check_outputs(s);
  endfunction
  function void check_phase(uvm_phase phase);
    super.check_phase(phase);
    if(cycles<100 || completed<8 || reset_checks<2)
      `uvm_error("EMPTY_TEST",$sformatf("insufficient stimulus: cycles=%0d completed=%0d async_resets=%0d",cycles,completed,reset_checks))
    if(!busy_rejections || !endpoint_checks || !illegal_reads || !illegal_writes)
      `uvm_error("MISSING_SCENARIOS","busy/E34/illegal address scenarios were not observed")
    if(rejected_weight_reads_idle!==16'hffff || rejected_weight_reads_busy!==16'hffff)
      `uvm_error("WEIGHT_READ_COVERAGE","Every write-only weight address must be rejected both idle and busy")
    if(stream_writes<32 || byte_groups[0]<2 || byte_groups[1]<2 || minimum_gap_writes<8 || pending_weight_resets<2 || reused_inferences<4 || onehot_probes!==16'hffff)
      `uvm_error("STREAM_SCENARIOS",$sformatf("writes=%0d groups=%0d/%0d gap2=%0d pending_reset=%0d reuse=%0d probes=%h",stream_writes,byte_groups[0],byte_groups[1],minimum_gap_writes,pending_weight_resets,reused_inferences,onehot_probes))
    if(stream_coverage.get_inst_coverage()<99.99) `uvm_error("STREAM_COVERAGE","Streaming protocol functional bins are not all covered")
    if(model_busy) `uvm_error("UNFINISHED","test ended with an inference still running")
  endfunction
  function void report_phase(uvm_phase phase);
    real coverage;
    super.report_phase(phase);
    coverage=(command_coverage.get_inst_coverage()+result_coverage.get_inst_coverage()+reset_coverage.get_inst_coverage());
    coverage=(coverage+top_valid_coverage.get_inst_coverage()+stream_coverage.get_inst_coverage())/5.0;
    `uvm_info("STREAM_CHECKS",$sformatf("writes=%0d groups=%0d/%0d gap2=%0d pending_reset=%0d reuse=%0d probes=%h stream_coverage=%0.2f",stream_writes,byte_groups[0],byte_groups[1],minimum_gap_writes,pending_weight_resets,reused_inferences,onehot_probes,stream_coverage.get_inst_coverage()),UVM_LOW)
    `uvm_info("UVM_CHECKS",$sformatf("UVM_CHECKS checks=%0d completed=%0d async_resets=%0d",checks,completed,reset_checks),UVM_LOW)
    `uvm_info("WEIGHT_READ_COVERAGE",$sformatf("idle=%04h busy=%04h",rejected_weight_reads_idle,rejected_weight_reads_busy),UVM_LOW)
    `uvm_info("UVM_COVERAGE",$sformatf("UVM_COVERAGE percent=%0.2f",coverage),UVM_LOW)
  endfunction
endclass
