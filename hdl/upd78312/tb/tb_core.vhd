-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The joined core from /RESET with a 64 KiB memory model behind the core's bus (README 1; gate 1): IMG = the external memory
-- image (one hex byte per line, 65536 lines). Writes LOG, one line per cycle with an ALE (the capture view):
--   t kind addr data tbc hi rom lo
-- t = the crystal periods (xtal_ce) from /RESET's release to the marker's fall (ALE's fall: H of the cycle's second
-- state), kind - / R / W, addr = the byte the pins show, data = the byte of the strobe (-- none), tbc = the time base (the core's state
-- number since the release) in the state the marker falls in, hi = the cycle's address high byte (hex), rom = 1 when code ran from the
-- internal ROM (PC below 2000H) in a state since the cycle before, lo = the cycle's address low byte (the core's CA,
-- also where the capture view shows FFH before MM selects the bus). Further lines (gate 1's floating offset):
--   t F -- -- tbc 00 0      a refresh cycle starts (no ALE)
--   t M rfm -- tbc 00 0     RFM changed (rfm hex)
-- DINW: bus_din carries the memory's byte only in the clock that ends at H while a read strobe is low (the core's
-- bus contract: the read data are taken at the H of the cycle's last state, cpu.md 7), EEH otherwise.
-- XP: clocks per crystal period (xtal_ce one clock in XP; 1 = xtal_ce always '1': two clocks per state at fXX / 2).
-- The request stimulus (gate 3; the peripherals are not built): a write of d to FD80H + i (i = 0 ... 14, the
-- controller's sources in their fixed order) raises p_flag(i), the controller's request input, for the one state
-- that ends d states after the write's strobe begins; logged as "t P i -- tbc 00 0".
-- The NMI stimulus: a write of d to FD8FH lowers nmi_n for NMIW states from the state that ends d
-- states after the write's strobe begins (the falling edge at that state's start); logged as "t N 00 -- tbc 00 0".
-- /EA: EAL = true holds ea_n low from /RESET; a write of d to FD90H sets ea_n to d's bit 0 from the next state on;
-- logged as "t E 0v -- tbc 00 0". A write to FD91H ends the run (the end line follows).
-- TRACE (optional) one line per state for debugging. Stops after NST states or when the simulator dies (the runner
-- checks the end line).
-- COV (optional; gate 2's coverage, tools/coverage.py): at the end one line per item run:
--   C n   class n started (the class ROMs' address at a row's start: a decoded class or an entry class)
--   A n   the micro-ROM address n ran (a word that is not a row's first word; the first word is its class's start)
--   W n   ROM B's word n was read for a word that runs (n < 249: not the reset words, not "end" / "no word")
--   B 2e+s   branch entry e decided (s = 1: the condition held, 0: it did not), in a state whose word ran
--   S c n    a row of class c ran with n words (the row's states when no word stands, cpu.md 4.4; n < 64)
--   and, in COV & ".rows" (gate 2's state counts per instruction), one line per row in the order run:
--   c n pc   class c, n words, pc = the PC (decimal) in the state the row started
-- SDEV: the SFR scratch device (gate 2; off: p_rd = 0000H): every SFR address the core does not own
-- (the port group p_*) is a byte of RAM, 00H after /RESET: p_rd = the bytes at p_a + 1 and p_a; a write in its data
-- state stores p_wd's low byte at p_a and, for a 16-bit access (the port group's p_wide), its high byte
-- at p_a + 1.
-- WDEV (README 2.7): the wait device drives bus_wait (off: bus_wait = '0', the chip). Programmed by
-- external writes: FD95H / FD96H = r (low, high byte), FD97H / FD98H = L: in every external cycle that starts (bus_as
-- rises, clock A) after the arming write's strobe, bus_wait is high in clocks A + r ... A + r + L - 1 (never behind the
-- clock in which the strobe is seen low); FD99H = mode (bit 0 armed); FD9AH =
-- the section number, FD9BH = the section's m, FD9CH = its p (crystal periods per phase): while armed the device
-- places bus_din by README 4.5's table: D_j = A - 1 + (4 + 2m + 2j) p XP, k = the first j with bus_wait low in clock
-- D_j, bus_din = the memory's byte only in clocks D_k + 1 ... D_k + p XP (the last state's first half), EEH
-- otherwise. One line per armed external cycle into LOG & ".wait":
--   sec A kind addr data r0 r1 wf wl ahold whold tbcA tbc1 k_fetch k_hi dbl rfb
-- A = the clock of bus_as's rise (counted from the start); r0 / r1 = the strobe's first high / first low clock, wf / wl
-- = bus_wait's first / last high clock in A ... r1 (-1: none), all relative to A; ahold / whold = bus_a / bus_we
-- unchanged A ... r1; tbcA / tbc1 = the time base in clocks A and r1; k_fetch, k_hi, dbl (a doubled first state in
-- front of T1), rfb (a refresh cycle in the state in front of T1): the bus unit's own registers, for the kind only.
-- A cycle whose strobe does not fall within 4096 clocks ends the run with "wait: no end" in the log (the run's end line
-- follows). WSTUCK (with WDEV): once armed, bus_wait stays high in every external cycle (a memory that never answers).
-- WCPL (with WDEV): bus_wait is also high in every clock outside an external cycle's span (A ... the strobe's fall),
-- from /RESET on: every internal cycle, internal-ROM fetch, J address state and refresh sees it high.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use work.upd78312_tab_pkg.all;
use work.upd78312_maskrom_pkg.all;                -- the mask ROM image, generated into build/ (never committed)

entity tb_core is
  generic (IMG : string := "img.hex"; LOG : string := "core.log"; TRACE : string := ""; NST : natural := 1000;
           DINW : boolean := false; XP : positive := 4; EAL : boolean := false; NMIW : positive := 4;
           COV : string := ""; SDEV : boolean := false; WDEV : boolean := false;
           WCPL : boolean := false; WSTUCK : boolean := false);
end entity;

architecture sim of tb_core is
  signal clk : std_logic := '0';
  signal reset_n : std_logic := '0';
  signal bus_a : unsigned(15 downto 0);
  signal bus_as, bus_we, bus_rd, bus_wr, ce, lg_ale : std_logic;
  signal bus_wait : std_logic := '0';
  signal win_ok : boolean := true;
  signal wstop : boolean := false;                  -- WDEV: a waited cycle without an end stops the run                  -- WDEV: bus_din's window (the header)
  signal bus_dout, bus_din, lg_a, p_a : unsigned(7 downto 0);
  signal xtal, hce : std_logic := '0';
  signal din_m : unsigned(7 downto 0) := x"00";
  signal p_wd : unsigned(15 downto 0);
  signal p_we, p_wide : std_logic;
  signal pc : unsigned(15 downto 0);
  type mem_t is array (0 to 65535) of unsigned(7 downto 0);
  shared variable mem : mem_t;
  signal done : boolean := false;
  signal pflag : std_logic_vector(14 downto 0) := (others => '0');
  signal nmi_n : std_logic := '1';
  function lo_if(b : boolean) return std_logic is
  begin
    if b then return '0'; else return '1'; end if;
  end function;
  signal ea_n : std_logic := lo_if(EAL);
  type dev_t is array (0 to 255) of unsigned(7 downto 0);
  signal dev : dev_t := (others => x"00");
  signal p_rd : unsigned(15 downto 0);
begin
  -- the SFR scratch device (the header)
  p_rd <= dev((to_integer(p_a) + 1) mod 256) & dev(to_integer(p_a)) when SDEV else x"0000";
  devp : process (clk)
  begin
    if rising_edge(clk) then
      if ce = '1' and p_we = '1' then
        dev(to_integer(p_a)) <= p_wd(7 downto 0);
        if p_wide = '1' then dev((to_integer(p_a) + 1) mod 256) <= p_wd(15 downto 8); end if;
      end if;
    end if;
  end process;
  clk <= not clk after 5 ns when not done;
  -- the crystal enable: one clock in XP
  xg : process (clk)
    variable n : natural := 0;
  begin
    if rising_edge(clk) then
      if n = XP - 1 then n := 0; xtal <= '1'; else n := n + 1; xtal <= '0'; end if;
      if XP = 1 then xtal <= '1'; end if;
    end if;
  end process;
  bus_din <= din_m when (not DINW or (bus_rd = '1' and hce = '1')) and win_ok else x"EE";

  dut : entity work.upd78312_core
    generic map (MROM_INIT => true, MROM_IMG => MASKROM_IMG)
    port map (clk => clk, reset_n => reset_n, xtal_ce => xtal, nmi_n => nmi_n, ea_n => ea_n, bus_a => bus_a,
              bus_as => bus_as, bus_we => bus_we, bus_rd => bus_rd, bus_wr => bus_wr, bus_dout => bus_dout,
              bus_din => bus_din, bus_wait => bus_wait, p_a => p_a, p_wd => p_wd, p_we => p_we, p_wide => p_wide, p_rd => p_rd, p_flag => pflag,
              state_ce => ce, h_ce => hce, lg_ale => lg_ale, lg_a => lg_a, dbg_pc => pc);

  -- the phase monitor (tools/phasemon.py, generated from phases.txt): its log beside LOG
  mon : entity work.tb_phasemon generic map (LOG => LOG & ".phases") port map (clk => clk, fin => done);

  -- the coverage (generic COV; off when empty): read at every S from the sequencer's own signals
  covp : process
    type ba is array (natural range <>) of boolean;
    variable cls : ba(0 to 511) := (others => false);
    variable adr : ba(0 to 2047) := (others => false);
    variable wrd : ba(0 to 255) := (others => false);
    variable brt : ba(0 to 127) := (others => false);
    variable sct : ba(0 to 512 * 64 - 1) := (others => false);
    variable cur, cnt, rpc : natural := 0;
    file fc, fr : text;
    variable l, lr : line;
    alias x_aq is << signal dut.seq.aq : unsigned(8 downto 0) >>;
    alias x_start is << signal dut.seq.start : std_logic >>;
    alias x_cls is << signal dut.seq.cls_a : unsigned(8 downto 0) >>;
    alias x_romb_en is << signal dut.seq.romb_en : std_logic >>;
    alias x_romb_a is << signal dut.seq.romb_a : unsigned(7 downto 0) >>;
    alias x_adv is << signal dut.seq.adv : std_logic >>;
    alias x_go is << signal dut.seq.go : std_logic >>;
    alias x_upc is << signal dut.seq.upc : unsigned(10 downto 0) >>;
    alias x_first is << signal dut.seq.firstr : std_logic >>;
    alias x_srow is << signal dut.seq.row_end : std_logic >>;
  begin
    if COV'length = 0 then wait; end if;
    file_open(fr, COV & ".rows", write_mode);
    loop
      wait on clk, done;                            -- the clock stops with `done`
      if rising_edge(clk) and ce = '1' then
        -- a row's words: counted from its first word to the word that ends it
        if x_adv = '1' then
          cnt := cnt + 1;
          if x_srow = '1' then
            sct(cur * 64 + minimum(cnt, 63)) := true;
            write(lr, integer'image(cur) & " " & integer'image(cnt) & " " & integer'image(rpc)); writeline(fr, lr);
          end if;
        end if;
        if x_start = '1' then cur := to_integer(x_cls); cnt := 0; rpc := to_integer(pc); end if;
        if x_start = '1' then cls(to_integer(x_cls)) := true; end if;
        if x_adv = '1' and x_first = '0' then adr(to_integer(x_upc)) := true; end if;
        if x_romb_en = '1' and x_adv = '1' and x_srow = '0' and to_integer(x_romb_a) < 249 then
          wrd(to_integer(x_romb_a)) := true;
        end if;
        if x_adv = '1' and x_aq(8) = '1' then
          if x_go = '1' then brt(2 * (to_integer(x_aq) mod 64) + 1) := true;
          else brt(2 * (to_integer(x_aq) mod 64)) := true; end if;
        end if;
      end if;
      if done then
        file_open(fc, COV, write_mode);
        for i in cls'range loop if cls(i) then write(l, string'("C ") & integer'image(i)); writeline(fc, l); end if; end loop;
        for i in adr'range loop if adr(i) then write(l, string'("A ") & integer'image(i)); writeline(fc, l); end if; end loop;
        for i in wrd'range loop if wrd(i) then write(l, string'("W ") & integer'image(i)); writeline(fc, l); end if; end loop;
        for i in brt'range loop if brt(i) then write(l, string'("B ") & integer'image(i)); writeline(fc, l); end if; end loop;
        for i in sct'range loop
          if sct(i) then write(l, string'("S ") & integer'image(i / 64) & " " & integer'image(i mod 64)); writeline(fc, l); end if;
        end loop;
        file_close(fc);
        file_close(fr);
        wait;
      end if;
    end loop;
  end process;

  -- the wait device (generic WDEV; the header)
  wdev_p : process
    file fw : text;
    variable l : line;
    variable clkn : natural := 0;
    variable r, lw, mode, sec, mm, pp : natural := 0;
    variable pend_r, pend_l, pend_mode : natural := 0;
    variable arm_pending : boolean := false;
    variable armed, carm : boolean := false;
    variable incyc : boolean := false;
    variable a0, rel, r0, r1, wf, wl, kk, dk, tbca : integer := 0;
    variable cr, cl : natural := 0;                 -- this cycle's r, L
    variable ca : unsigned(15 downto 0);
    variable cwe, ahold, whold, isw, kf, kh, dbl, rfb, found : boolean := false;
    variable data : natural := 0;
    variable asp, wrp2 : std_logic := '0';
    variable dblh0, dblh1, rfh0, rfh1 : boolean := false;
    variable pcx : natural;
    function b(x : boolean) return string is begin if x then return "1"; else return "0"; end if; end function;
    alias x_tbc is << signal dut.sys.tbc_r : unsigned(19 downto 0) >>;
    alias x_kf is << signal dut.biu.k_fetch : std_logic >>;
    alias x_kh is << signal dut.biu.k_hi : std_logic >>;
    alias x_rf is << signal dut.biu.rf_act : std_logic >>;
    alias x_run is << signal dut.run : std_logic >>;
    alias x_uw is << signal dut.uw : uw_t >>;
  begin
    if not WDEV then wait; end if;
    file_open(fw, LOG & ".wait", write_mode);
    if WCPL then bus_wait <= '1'; end if;
    loop
      wait until rising_edge(clk) or done;
      exit when done;
      clkn := clkn + 1;
      -- the program's writes (at the strobe's first clock)
      if bus_wr = '1' and wrp2 = '0' then
        case to_integer(bus_a) is
          when 16#FD95# => pend_r := (pend_r / 256) * 256 + to_integer(bus_dout);
          when 16#FD96# => pend_r := (pend_r mod 256) + 256 * to_integer(bus_dout);
          when 16#FD97# => pend_l := (pend_l / 256) * 256 + to_integer(bus_dout);
          when 16#FD98# => pend_l := (pend_l mod 256) + 256 * to_integer(bus_dout);
          when 16#FD99# => pend_mode := to_integer(bus_dout); arm_pending := true;
          when 16#FD9A# => sec := to_integer(bus_dout);
          when 16#FD9B# => mm := to_integer(bus_dout);
          when 16#FD9C# => pp := to_integer(bus_dout);
          when others => null;
        end case;
      end if;
      -- the mode acts from the clock behind the arming write's strobe
      if wrp2 = '1' and bus_wr = '0' and arm_pending then
        arm_pending := false; mode := pend_mode; r := pend_r; lw := pend_l;
        armed := mode mod 2 = 1;
      end if;
      wrp2 := bus_wr;
      -- the state history: a doubled first state / a refresh in the state in front of T1
      if ce = '1' then
        dblh1 := dblh0; rfh1 := rfh0;
        dblh0 := x_run = '1' and x_uw.dbl = "1"; rfh0 := x_rf = '1';
      end if;
      -- an external cycle starts: bus_as rose in the clock that just ended (clock A); its span runs to the strobe's fall
      if bus_as = '1' and asp = '0' then
        incyc := true; carm := armed; a0 := clkn; rel := 0; r0 := -1; r1 := -1; wf := -1; wl := -1; kk := 0;
        found := false; cr := r; cl := lw; ca := bus_a; cwe := bus_we = '1'; ahold := true; whold := true;
        tbca := to_integer(x_tbc); kf := x_kf = '1'; kh := x_kh = '1'; dbl := dblh1; rfb := rfh1;
        isw := bus_we = '1'; data := 0;
      elsif incyc then
        rel := clkn - a0;
        if bus_a /= ca then ahold := false; end if;
        if (bus_we = '1') /= cwe then whold := false; end if;
      end if;
      asp := bus_as;
      if incyc then
        -- bus_wait as it was in the clock that just ended
        if bus_wait = '1' and r1 < 0 then
          if wf < 0 then wf := rel; end if;
          wl := rel;
        end if;
        pcx := pp * XP;
        dk := (4 + 2 * mm + 2 * kk) * pcx - 1;
        if not found and rel = dk then
          if bus_wait = '1' then kk := kk + 1; else found := true; end if;
        end if;
        if (bus_rd = '1' or bus_wr = '1') and r0 < 0 then r0 := rel; end if;
        if bus_wr = '1' then data := to_integer(bus_dout); end if;
        if bus_rd = '1' then data := to_integer(bus_din); end if;
        if r0 >= 0 and r1 < 0 and bus_rd = '0' and bus_wr = '0' then
          r1 := rel;
          if carm then
            write(l, integer'image(sec) & " " & integer'image(a0) & " " & string'(b(isw)) & " " &
                  to_hstring(ca) & " " & to_hstring(to_unsigned(data, 8)) & " " & integer'image(r0) & " " &
                  integer'image(r1) & " " & integer'image(wf) & " " & integer'image(wl) & " " & b(ahold) & " " &
                  b(whold) & " " & integer'image(tbca) & " " & integer'image(to_integer(x_tbc)) & " " & b(kf) & " " &
                  b(kh) & " " & b(dbl) & " " & b(rfb));
            writeline(fw, l);
          end if;
          incyc := false;
        end if;
        if incyc and rel > 4096 then
          write(l, string'("wait: no end")); writeline(fw, l);
          report "wait device: a cycle without an end" severity note;
          wstop <= true;
          incyc := false;
        end if;
      end if;
      -- bus_wait and bus_din's window for the next clock
      if incyc then
        if carm and ((cl > 0 and rel + 1 >= cr and rel + 1 < cr + cl) or WSTUCK) then bus_wait <= '1'; else bus_wait <= '0'; end if;
        -- the clocks D_k + 1 ... D_k + p XP (k as the coming clock's decision finds it)
        win_ok <= not carm or (found and rel + 1 > dk and rel + 1 <= dk + pcx);
      else
        if WCPL then bus_wait <= '1'; else bus_wait <= '0'; end if;
        win_ok <= true;
      end if;
    end loop;
    file_close(fw);
    wait;
  end process;

  run : process
    file fi : text;
    file fl : text;
    file ft : text;
    variable ln, lo : line;
    variable b : std_logic_vector(7 downto 0);
    variable t : natural := 0;
    variable st : natural := 0;
    variable have : boolean := false;
    variable kind : character := '-';
    variable ca, cd : natural := 0;
    variable cdv : boolean := false;
    variable ct : natural := 0;
    variable cs_t, ch_hi, ch_lo : natural := 0;
    variable crom, romseen, rfa_p : boolean := false;
    variable lgp : std_logic := '0';
    variable lgap : natural := 0;
    variable rfm_p : natural := 16#10#;
    type sch_t is array (0 to 14) of natural;
    variable sch : sch_t := (others => 0);
    variable nsch, nlow : natural := 0;
    variable eav : integer := -1;
    variable wrp : boolean := false;
    variable stopr : boolean := false;            -- a write to FD91H ends the run (gate 2)
    variable tr : boolean;
    alias x_ca is << signal dut.biu.ca : unsigned(15 downto 0) >>;
    function hx(v : natural; n : natural) return string is
      constant H : string(1 to 16) := "0123456789ABCDEF";
      variable s : string(1 to n);
      variable x : natural := v;
    begin
      for i in n downto 1 loop s(i) := H(x mod 16 + 1); x := x / 16; end loop;
      return s;
    end function;
    procedure flush is
    begin
      if have then
        write(lo, integer'image(ct) & " " & kind & " " & hx(ca, 2) & " ");
        if cdv then write(lo, hx(cd, 2)); else write(lo, string'("--")); end if;
        write(lo, " " & integer'image(cs_t) & " " & hx(ch_hi, 2) & " " & integer'image(boolean'pos(crom)) & " " &
              hx(ch_lo, 2));
        writeline(fl, lo);
      end if;
    end procedure;
  begin
    file_open(fi, IMG, read_mode);
    for a in 0 to 65535 loop
      readline(fi, ln);
      hread(ln, b);
      mem(a) := unsigned(b);
    end loop;
    file_close(fi);
    file_open(fl, LOG, write_mode);
    tr := TRACE'length > 0;
    if tr then file_open(ft, TRACE, write_mode); end if;
    for i in 0 to 40 loop wait until rising_edge(clk); end loop;
    reset_n <= '1';
    while st < NST and not stopr and not wstop loop
      wait until rising_edge(clk);
      din_m <= mem(to_integer(bus_a));
      if xtal = '1' and reset_n = '1' then t := t + 1; end if;
      -- the strobes: the byte of the cycle in hand (a write stores at the end of its strobe states)
      if bus_rd = '1' and have then kind := 'R'; cd := to_integer(bus_din); cdv := true; end if;
      if bus_wr = '1' and not wrp and bus_a(15 downto 4) = x"FD8" and bus_a(3 downto 0) /= x"F" then
        sch(to_integer(bus_a(3 downto 0))) := to_integer(bus_dout) + 1;
      end if;
      if bus_wr = '1' and not wrp and bus_a = x"FD8F" then nsch := to_integer(bus_dout) + 1; end if;
      if bus_wr = '1' and not wrp and bus_a = x"FD90" then eav := to_integer(bus_dout(0 downto 0)); end if;
      if bus_wr = '1' and not wrp and bus_a = x"FD91" then stopr := true; end if;
      if ce = '1' then
        -- NMI: low for NMIW states; /EA from the next state
        if nlow > 0 then
          nlow := nlow - 1;
          if nlow = 0 then nmi_n <= '1'; end if;
        end if;
        if nsch > 0 then
          nsch := nsch - 1;
          if nsch = 0 then
            nmi_n <= '0'; nlow := NMIW;
            write(lo, integer'image(t) & " N 00 -- " &
                  integer'image(to_integer(<< signal dut.sys.tbc_r : unsigned(19 downto 0) >>)) & " 00 0");
            writeline(fl, lo);
          end if;
        end if;
        if eav >= 0 then
          if eav = 1 then ea_n <= '1'; else ea_n <= '0'; end if;
          write(lo, integer'image(t) & " E 0" & integer'image(eav) & " -- " &
                integer'image(to_integer(<< signal dut.sys.tbc_r : unsigned(19 downto 0) >>)) & " 00 0");
          writeline(fl, lo);
          eav := -1;
        end if;
        for i in 0 to 14 loop
          pflag(i) <= '0';
          if sch(i) > 0 then
            sch(i) := sch(i) - 1;
            if sch(i) = 0 then
              pflag(i) <= '1';
              write(lo, integer'image(t) & " P " & hx(i, 2) & " -- " &
                    integer'image(to_integer(<< signal dut.sys.tbc_r : unsigned(19 downto 0) >>)) & " 00 0");
              writeline(fl, lo);
            end if;
          end if;
        end loop;
      end if;
      wrp := bus_wr = '1';
      if bus_wr = '1' and have then
        kind := 'W'; cd := to_integer(bus_dout); cdv := true;
        mem(to_integer(bus_a)) := bus_dout;
      end if;
      -- the capture view: the marker falls (at H)
      if lgp = '1' and lg_ale = '0' then
        flush;
        have := true; kind := '-'; ca := lgap; cdv := false;
        ct := t;
        cs_t := to_integer(<< signal dut.sys.tbc_r : unsigned(19 downto 0) >>);
        ch_hi := to_integer(x_ca) / 256;
        ch_lo := to_integer(x_ca) mod 256;
        crom := romseen; romseen := false;
      end if;
      lgp := lg_ale; lgap := to_integer(lg_a);
      if ce = '1' then
        if pc < 16#2000# then romseen := true; end if;
        -- a refresh cycle starts in the next state; RFM changed
        if << signal dut.biu.rf_act : std_logic >> = '1' and not rfa_p then
          write(lo, integer'image(t) & " F -- -- " &
                integer'image(to_integer(<< signal dut.sys.tbc_r : unsigned(19 downto 0) >>)) & " 00 0");
          writeline(fl, lo);
        end if;
        rfa_p := << signal dut.biu.rf_act : std_logic >> = '1';
        if to_integer(<< signal dut.sys.rfm_r : unsigned(7 downto 0) >>) /= rfm_p then
          rfm_p := to_integer(<< signal dut.sys.rfm_r : unsigned(7 downto 0) >>);
          write(lo, integer'image(t) & " M " & hx(rfm_p, 2) & " -- " &
                integer'image(to_integer(<< signal dut.sys.tbc_r : unsigned(19 downto 0) >>)) & " 00 0");
          writeline(fl, lo);
        end if;
        if tr then
          write(lo, integer'image(st) & " " & integer'image(t) & " pc=" & hx(to_integer(pc), 4) &
                " upc=" & integer'image(to_integer(<< signal dut.seq.upc : unsigned(10 downto 0) >>)) &
                " run=" & std_logic'image(<< signal dut.run : std_logic >>) &
                " bk=" & integer'image(to_integer(<< signal dut.uw : uw_t >>.bk)) &
                " k=" & integer'image(to_integer(<< signal dut.uw : uw_t >>.k)) &
                " dbl=" & integer'image(to_integer(<< signal dut.uw : uw_t >>.dbl)) &
                " qv=" & integer'image(to_integer(<< signal dut.biu.qn : unsigned(1 downto 0) >>)) &
                " spc=" & hx(to_integer(<< signal dut.biu.spc : unsigned(15 downto 0) >>), 4) &
                " cact=" & std_logic'image(<< signal dut.biu.cact : std_logic >>) &
                " cs=" & integer'image(to_integer(<< signal dut.biu.cs : unsigned(3 downto 0) >>)) &
                " rf=" & std_logic'image(<< signal dut.biu.rf_act : std_logic >>) &
                std_logic'image(<< signal dut.biu.rf_pend : std_logic >>) &
                " own=" & std_logic'image(<< signal dut.biu.own : std_logic >>) &
                " occ=" & integer'image(to_integer(<< signal dut.biu.occ : unsigned(2 downto 0) >>)) &
                " tbc=" & integer'image(to_integer(<< signal dut.sys.tbc_r : unsigned(19 downto 0) >>)) &
                " il1=" & hx(to_integer(<< signal dut.seq.il1 : unsigned(7 downto 0) >>), 2) &
                " psw=" & hx(to_integer(<< signal dut.dp.psw_r : unsigned(15 downto 0) >>), 4) &
                " bp=" & hx(to_integer(<< signal dut.dp.bp_r : unsigned(7 downto 0) >>), 2) &
                " ale=" & std_logic'image(lg_ale) & " a=" & hx(to_integer(lg_a), 2));
          writeline(ft, lo);
        end if;
        st := st + 1;
      end if;
    end loop;
    flush;
    write(lo, string'("end ") & integer'image(st));
    writeline(fl, lo);
    file_close(fl);
    if tr then file_close(ft); end if;
    done <= true;
    wait for 1 ns;
    std.env.finish;
  end process;
end architecture;
