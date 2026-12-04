class tt_um_tiny_bw_classifier_sequence extends uvm_sequence #(tt_um_tiny_bw_classifier_item);
  `uvm_object_utils(tt_um_tiny_bw_classifier_sequence)
  int n_random=100;
  function new(string name="tt_um_tiny_bw_classifier_sequence"); super.new(name); endfunction
  task cycle(bit asserted=0, bit [1:0] command=0, bit [7:0] data=0);
    tt_um_tiny_bw_classifier_item t=tt_um_tiny_bw_classifier_item::type_id::create("cycle");
    start_item(t);
    t.valid=asserted; t.command=command; t.data=data;
    t.ena=$urandom_range(0,1); t.unused_inputs=$urandom;
    finish_item(t);
  endtask
  task reset_dut();
    tt_um_tiny_bw_classifier_item t=tt_um_tiny_bw_classifier_item::type_id::create("reset");
    start_item(t); t.reset_request=1; finish_item(t);
  endtask
  task command(bit [1:0] cmd, bit [7:0] data=0);
    cycle(0);
    cycle(1,cmd,data);
  endtask
  task address(bit [7:0] value);
    command(0,value);
  endtask
  task write_byte(bit [7:0] addr, bit [7:0] value);
    address(addr); command(1,value);
  endtask
  task read_byte(bit [7:0] addr);
    address(addr); command(3);
  endtask
  task load_model(bit [15:0] image, bit [7:0] packed_weights[16], bit [7:0] bias0, bit [7:0] bias1);
    write_byte(0,image[7:0]); write_byte(1,image[15:8]);
    for(int i=0;i<16;i++) write_byte(8'h10+i,packed_weights[i]);
    write_byte(8'h20,bias0); write_byte(8'h21,bias1);
    // Only image and bias registers are readable; weights are checked by inference.
    read_byte(0); read_byte(1);
    read_byte(8'h20); read_byte(8'h21);
  endtask
  task inference(int endpoint=0, bit inject_busy=1, int rejected_weight_address=-1);
    bit [7:0] busy_write_address;
    case(endpoint)
      0: busy_write_address=8'h00;
      1: busy_write_address=8'h10;
      2: busy_write_address=8'h20;
      3: busy_write_address=8'h01;
    endcase
    command(2);
    for(int age=1;age<=34;age++) begin
      if(age==2) begin
        if(inject_busy) cycle(1,0,busy_write_address);
        else cycle(1,0,8'h3f);
      end else if(age==4) begin
        if(inject_busy) cycle(1,1,8'ha5);
        else cycle(1,3,0);
      end else if(age==6) cycle(1,0,8'h3f);
      else if(age==8) cycle(1,3,0);
      else if(age==10 && inject_busy) cycle(1,2,0);
      else if(age==14) cycle(1,0,(rejected_weight_address<0)?8'h30:rejected_weight_address);
      else if(age==17 && (inject_busy || rejected_weight_address>=0)) cycle(1,3,0);
      else if(age==32) begin
        if(endpoint==0) cycle(1,0,8'h3f);
        else cycle(1,0,0);
      end else if(age==34) begin
        case(endpoint)
          0: cycle(1,3,0);
          1: cycle(1,1,8'hff);
          2: cycle(1,2,0);
          3: cycle(1,3,0);
        endcase
      end else cycle(0);
    end
    read_byte(8'h30); read_byte(8'h31); read_byte(8'h32); read_byte(8'h33);
    read_byte(8'h34); read_byte(8'h3f);
    if(busy_write_address!=8'h10) read_byte(busy_write_address);
    // Weight integrity is checked by scores and subsequent inference, not readback.
    // Non-read cycles must retain the previous read_data and sticky flags.
    repeat(3) cycle(0,1,8'hff);
  endtask
  // One active pixel exposes one weight per class in the two scores.
  task check_reset_weights();
    bit [15:0] probe_image;
    for(int i=0;i<16;i++) begin
      probe_image=16'h0001 << i;
      write_byte(0,probe_image[7:0]); write_byte(1,probe_image[15:8]);
      inference(0,0);
    end
    write_byte(0,0); write_byte(1,0);
  endtask
  task check_write_only_weights();
    bit [7:0] probe_weights[16];
    bit [15:0] probe_image;
    for(int i=0;i<16;i++) probe_weights[i]=(i<<4)|(15-i);
    load_model(16'h0001,probe_weights,0,0);
    for(int i=0;i<16;i++) begin
      probe_image=16'h0001 << i;
      write_byte(0,probe_image[7:0]); write_byte(1,probe_image[15:8]);
      inference(0,0); // Checks signed weight mapping and clears sticky error.
      read_byte((i<8)?0:1); // Nonzero read_data must be replaced by zero.
      read_byte(8'h10+i); // Idle READ: zero + error, without changing weights.
      read_byte(8'h3f);
      inference(0,0,8'h10+i); // Busy READ: zero + error, same E34 completion.
      inference(0,0); // Retained model, legal START clears error again.
    end
    write_byte(0,1); write_byte(1,0);
    inference(1); // Try overwriting weight pair 0 while busy.
    inference(0,0); // Observe the retained first nibble on a later inference.
    write_byte(0,2); inference(0,0); // Observe the retained second nibble.
  endtask
  task check_banked_write_transport();
    bit [7:0] w[16];
    bit [7:0] target;
    `uvm_info("BANKED_WRITE", "Checking top-level transport around pending writes", UVM_LOW)
    reset_dut();
    for(int i=0;i<16;i++) w[i]=0;
    load_model(16'h0003,w,0,0);
    // command() inserts exactly one low-valid clock: the shortest legal gap.
    address(8'h00);
    command(1,8'h12); command(1,8'h34); command(3);
    address(8'h01); command(1,8'ha5); command(3);
    address(8'h20); command(1,8'h7f); inference(0,0);
    address(8'h20); command(1,8'h80); inference(0,0);
    address(8'h10); command(1,8'h21); inference(0,0);
    address(8'h18); command(1,8'h43); inference(0,0);

    // Keep valid high over the commit edge while changing both payload and
    // command. Only the first WRITE is accepted in each bank/destination.
    for(int which=0;which<6;which++) begin
      case(which)
        0: target=8'h10; 1: target=8'h18;
        2: target=8'h00; 3: target=8'h01;
        4: target=8'h20; 5: target=8'h21;
      endcase
      address(target);
      cycle(0,1,8'h00); cycle(1,1,8'h37+which);
      cycle(1,1,8'hc8); cycle(1,0,8'hff); cycle(1,2,8'h00);
      cycle(0,1,8'h96);
      command(3); // Selected address must still equal target.
      read_byte(0); read_byte(1); read_byte(8'h20); read_byte(8'h21);
      // One-hot pixels expose both nibbles of a weight write, without readback.
      write_byte(0,0); write_byte(1,8'h40); inference(0,0);
      write_byte(1,8'h80); inference(0,0);
    end

    // Reset before the next rising edge must cancel an accepted pending write.
    for(int which=0;which<6;which++) begin
      case(which)
        0: target=8'h10; 1: target=8'h18;
        2: target=8'h00; 3: target=8'h01;
        4: target=8'h20; 5: target=8'h21;
      endcase
      reset_dut(); address(target); command(1,8'h77); reset_dut();
      read_byte(0); read_byte(1); read_byte(8'h20); read_byte(8'h21);
      read_byte(8'h3f);
      write_byte(0,0); write_byte(1,8'hc0); inference(0,0);
    end
    reset_dut();
  endtask
  // End-to-end stream experiments: fixed address, interleaved classes,
  // low-address aliases, complete replacement and repeated inference.
  task check_stream_protocol();
    bit [7:0] w[16];
    bit [15:0] probe;
    `uvm_info("STREAM_PROTOCOL","Fixed/aliased/interleaved load and all 32 weights",UVM_LOW)
    reset_dut();
    for(int i=0;i<16;i++) w[i]=(i<<4)|(15-i);
    // Eight byte WRITEs at one address must append, not overwrite one slot.
    for(int bank=0;bank<2;bank++) begin
      address(8'h10+8*bank);
      for(int i=0;i<8;i++) begin
        command(1,w[8*bank+i]);
        // command() rearms valid for the next byte with one low cycle.
      end
    end
    for(int i=0;i<16;i++) begin
      probe=16'h0001<<i;
      write_byte(0,probe[7:0]); write_byte(1,probe[15:8]);
      inference(0,0); inference(0,0);
    end
    // Replace the complete model without reset. Alternate class banks and
    // scramble the low address bits: only class selection has meaning now.
    for(int i=0;i<8;i++) begin
      write_byte(8'h10+((5*i+3)%8),8'hf0-17*i);
      repeat(i%3+1) cycle(0);
      write_byte(8'h18+((3*i+1)%8),8'h0f+17*i);
      repeat(i%2+1) cycle(0);
    end
    for(int i=0;i<16;i++) begin
      probe=16'h0001<<i;
      write_byte(0,probe[7:0]); write_byte(1,probe[15:8]);
      inference(0,0); inference(0,0);
    end
    // A trained model is not needed to test classifier transport: these known
    // weights distinguish a left-column pattern from a right-column pattern.
    for(int bank=0;bank<2;bank++) begin
      address(8'h10+8*bank);
      for(int i=0;i<8;i++) begin
        if(bank==0) command(1,(i%2==0)?8'h02:8'he0);
        else command(1,(i%2==0)?8'h0e:8'h20);
        // command() rearms valid for the next byte with one low cycle.
      end
    end
    write_byte(8'h20,0); write_byte(8'h21,0);
    write_byte(0,8'h11); write_byte(1,8'h11); inference(0,0); // +8 vs -8, class 0
    write_byte(0,8'h88); write_byte(1,8'h88); inference(0,0); // -8 vs +8, class 1
    write_byte(0,0); write_byte(1,0); inference(0,0); // tie, class 0
    reset_dut();
  endtask
  task load_random_stream_model(bit [15:0] image, bit [7:0] w[16], bit [7:0] b0, bit [7:0] b1);
    int used[2]; int bank;
    used[0]=0; used[1]=0;
    write_byte(0,image[7:0]); write_byte(1,image[15:8]);
    for(int n=0;n<16;n++) begin
      if(used[0]==8) bank=1;
      else if(used[1]==8) bank=0;
      else bank=$urandom_range(0,1);
      write_byte(8'h10+bank*8+$urandom_range(0,7),w[bank*8+used[bank]]);
      used[bank]++;
      repeat($urandom_range(0,3)) cycle(0);
    end
    write_byte(8'h20,b0); write_byte(8'h21,b1);
  endtask
  task close_reachable_coverage();
    bit [7:0] w[16];
    `uvm_info("COVERAGE_CLOSURE", "Illegal low addresses and busy bank-1 writes", UVM_LOW)
    reset_dut();
    for(int a=2;a<16;a++) begin
      write_byte(a,8'ha5); read_byte(8'h3f);
    end
    reset_dut();
    for(int i=0;i<16;i++) w[i]=8'h21+i;
    load_model(16'hffff,w,8'h05,8'h09);
    for(int alias_index=0;alias_index<2;alias_index++) begin
      address(alias_index ? 8'h1f : 8'h18);
      command(2);
      command(1,8'hff); // Accepted external WRITE event while busy: must be rejected by core.
      repeat(36) cycle(0);
      read_byte(8'h3f);
      read_byte(8'h30); read_byte(8'h31); read_byte(8'h32); read_byte(8'h33);
      read_byte(8'h34);
      inference(0,0); // Reuse nonzero model to detect a rejected write that altered weights.
    end
    reset_dut();
  endtask
  task body();
    bit [7:0] w[16];
    bit [15:0] image;
    bit [7:0] b0,b1;
    void'($value$plusargs("N_RANDOM=%d",n_random));
    if(n_random<0) `uvm_fatal("BAD_COUNT","N_RANDOM must be nonnegative")
    reset_dut();
    close_reachable_coverage();
    check_banked_write_transport();
    check_stream_protocol();
    check_write_only_weights();
    for(int i=0;i<16;i++) w[i]=0;
    load_model(0,w,0,0); inference(0,0); // zero-image, zero-score tie
    for(int i=0;i<16;i++) w[i]=8'h88;
    load_model(16'hffff,w,8'h80,8'h80); inference(1); // -256 tie
    for(int i=0;i<16;i++) w[i]=(i<8)?8'h88:8'h77;
    load_model(16'hffff,w,8'h80,8'h7f); inference(2); // -256 vs 239
    for(int i=0;i<16;i++) w[i]=(i<8)?8'h77:8'h88;
    load_model(16'hffff,w,8'h7f,8'h80); inference(3); // 239 vs -256
    load_model(16'h0ff0,w,8'hfd,8'h07); inference(0); // mixed signs
    inference(0,0); // reuse same model and image, clears error at legal START
    load_model(16'h0000,w,8'hff,8'h01); inference(0,0); // bias-only -1 vs +1
    write_byte(8'h22,8'h55); read_byte(8'h22); read_byte(8'h3f);
    write_byte(8'h30,8'hff); read_byte(8'hff); read_byte(8'h3f);
    inference(0,0);
    begin // Exercise top-level valid edge filtering.
      write_byte(0,1); write_byte(1,0); // Make weight writes observable in scores.
      address(8'h10);
      cycle(0); cycle(1,1,8'h12);
      cycle(1,1,8'h34); // held valid must not write again
      write_byte(0,0); write_byte(1,8'h40); inference(0,0); // Observe appended low nibble at position 14.
      address(8'h10);
      cycle(1,0,8'h18); // held valid cannot change the selected class bank
      cycle(0); cycle(1,1,8'h56); // rearmed WRITE must still target 0x10
      command(2);
      repeat(36) cycle(1,2,0); // held START across E34 must not restart
      read_byte(8'h30); read_byte(8'h31); read_byte(8'h32); read_byte(8'h33);
      read_byte(8'h34); read_byte(8'h3f);
      for(int i=1;i<4;i++) begin
        write_byte(0,8'h01<<i); inference(0,0);
      end
    end
    command(2); repeat(5) cycle(0); reset_dut(); // asynchronous abort
    read_byte(0); read_byte(1);
    read_byte(8'h20); read_byte(8'h21); read_byte(8'h30); read_byte(8'h31);
    read_byte(8'h32); read_byte(8'h33); read_byte(8'h34); read_byte(8'h3f);
    inference(0,0); // reset model is all zero
    check_reset_weights(); // Every weight must be zero, even if sums cancel.
    load_model(16'hffff,w,8'h03,8'h07); // publish a nonzero score 0 at E17
    command(2); repeat(22) cycle(0); reset_dut(); // abort during class 1
    read_byte(0); read_byte(1);
    read_byte(8'h20); read_byte(8'h21);
    read_byte(8'h30); read_byte(8'h31); read_byte(8'h32); read_byte(8'h33);
    read_byte(8'h34); read_byte(8'h3f); inference(0,0);
    check_reset_weights();
    for(int n=0;n<n_random;n++) begin
      image=$urandom; b0=$urandom; b1=$urandom;
      for(int i=0;i<16;i++) w[i]=$urandom;
      load_random_stream_model(image,w,b0,b1); inference(n%4,(n%3)!=0);
      if(n%5==0) inference(0,0);
    end
    cycle(0);
  endtask
endclass
