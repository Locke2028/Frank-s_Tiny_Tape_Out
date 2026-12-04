set_propagated_clock [all_clocks]
check_setup -verbose
report_clock_properties
report_units
write_sdc applied.sdc
proc path_report {file args} {
    report_checks {*}$args -format full_clock_expanded -fields {input_pin slew capacitance} -digits 6 > $file
}
foreach {label side} {setup max hold min} {
    path_report $label.rpt -path_delay $side
    path_report data_in_$side.rpt -path_delay $side -from [get_ports {ui_in* uio_in* ena}] -to [all_registers -data_pins]
    path_report output_$side.rpt -path_delay $side -to [all_outputs]
    path_report reg2reg_$side.rpt -path_delay $side -from [all_registers -clock_pins] -to [all_registers -data_pins]
    path_report async_$side.rpt -path_delay $side -path_group asynchronous
    path_report raw_reset_$side.rpt -path_delay $side -from [get_ports rst_n]
    dict for {name pins} $reset_groups {
        set endpoints [get_pins -quiet $pins]
        if {[llength $endpoints] != [llength $pins]} {error "Wrong number of reset pins $name"}
        path_report [format "reset_%s_%s.rpt" $name $side] -path_delay $side -to $endpoints -path_group asynchronous
    }
    if {$dump_violators} {
        path_report bad_$side.rpt -path_delay $side -slack_max 0 -group_path_count 350 -endpoint_path_count 1
    }
    foreach gate {weight0 weight1 pixels biases scores mac} {
        set pin [get_pins -quiet "u_core.u_gate_$gate.u_icg/GATE"]
        if {[llength $pin] != 1} {error "Expected physical ICG gate $gate"}
        path_report [format "gate_%s_%s.rpt" $gate $side] -to $pin -path_delay $side
    }
}
foreach rule {max_slew max_capacitance max_fanout min_pulse_width min_period recovery removal} {
    puts "RULE $rule"
    report_check_types -$rule -digits 6
    puts ENDRULE
}
report_check_types -max_slew -max_capacitance -max_fanout -min_pulse_width -min_period -recovery -removal -violators -digits 6 > violations.rpt
puts "ENDPOINTS [sta::endpoint_violation_count max] [sta::endpoint_violation_count min]"
puts "CLOCK_PINS [llength [all_registers -clock_pins]]"
puts PIN_SLEWS
foreach p [all_inputs] {report_slews [get_full_name $p]}
puts LEAF_SLEWS
foreach p [all_registers -clock_pins] {report_slews [get_full_name $p]}
puts END_SLEWS
exit
