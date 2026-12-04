read_lef {@PDK_ROOT@/sky130A/libs.ref/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef}
read_lef -library {@PDK_ROOT@/sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef}
read_lef -library {@PDK_ROOT@/sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_ef_sc_hd.lef}
read_def {@PROJECT_ROOT@/experiments/signoff_fix_20261128/resume_20261129/final_version/merged.def}
check_placement
write_db {@PROJECT_ROOT@/experiments/signoff_fix_20261128/resume_20261129/final_version/candidate.odb}
write_verilog {@PROJECT_ROOT@/experiments/signoff_fix_20261128/resume_20261129/final_version/actual.v}
set_thread_count 1
drt::check_drc -output_file {@PROJECT_ROOT@/experiments/signoff_fix_20261128/resume_20261129/final_version/fresh_drc.rpt}
exit
