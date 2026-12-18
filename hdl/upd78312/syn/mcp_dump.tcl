# Copyright (C) 2026 Sascha Ittner
# SPDX-License-Identifier: GPL-3.0-or-later
# The netlist dump for the multicycle check (tools/mcpgen.py check): sourced by a build script after routing (the
# joined core) or after a synthesis only. Writes netlist_dump.txt:
#   S cell ref pin=driver ...      every sequential cell (flip-flops, block RAM, LUT RAM, SRL): its input pins and
#                                   the leaf pin that drives each (a cell's output pin, <const0> / <const1>, or a port)
#   L cell INIT out in0 in1 ...     every LUT: its INIT, its output pin and the drivers of I0 ... I5
#   E cell                          the members of the multicycle set `en` the constraint file defined
proc drv {p} {
  set n [get_nets -quiet -of_objects $p]
  if {$n eq ""} { return "<open>" }
  set d [get_pins -quiet -leaf -of_objects $n -filter {DIRECTION == OUT}]
  if {$d ne ""} { return [lindex $d 0] }
  set t [get_ports -quiet -of_objects $n]
  if {$t ne ""} { return "<port:[lindex $t 0]>" }
  set nm [get_property NAME $n]
  if {[string match *const0* $nm] || [string match *GND* $nm]} { return "<const0>" }
  if {[string match *const1* $nm] || [string match *VCC* $nm]} { return "<const1>" }
  return "<net:$nm>"
}
set f [open netlist_dump.txt w]
foreach c [get_cells -hierarchical -filter {IS_PRIMITIVE}] {
  set ref [get_property REF_NAME $c]
  if {[string match LUT* $ref]} {
    set ins {}
    for {set i 0} {$i < 6} {incr i} {
      set p [get_pins -quiet $c/I$i]
      if {$p ne ""} { lappend ins [drv $p] }
    }
    puts $f "L $c [get_property INIT $c] $c/O $ins"
  } elseif {[get_property IS_SEQUENTIAL $c] || [string match RAMB* $ref] || [string match RAM*M* $ref] || [string match RAM*X1* $ref] || [string match RAMD* $ref] || [string match RAMS* $ref] || [string match SRL* $ref]} {
    set ps {}
    foreach p [get_pins -quiet -of_objects $c -filter {DIRECTION == IN}] {
      set pn [get_property REF_PIN_NAME $p]
      if {$pn eq "C" || [string match CLK* $pn] || [string match WCLK* $pn]} { continue }
      lappend ps "$pn=[drv $p]"
    }
    puts $f "S $c $ref [join $ps { }]"
  }
}
if {[info exists en]} { foreach c $en { puts $f "E $c" } }
close $f
