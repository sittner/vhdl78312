-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The A/D converter alone (hdl/upd78312/README.md 2.12, 17): upd78312_adc driven through its SFR port at the core's
-- instants (README 1.4: a write's data state is state 1 of the cycle, a read takes the cycle's last state, state 2),
-- the chain's 6-state edges and EXIF2's set pulse from the bench, the four inputs' values and busy lines from the
-- bench. Every expectation is computed here from the manual's rules [M p.165 - 171], cpu.md 6.7's captured latencies
-- and the core's rules for the outside (README 17), never from a run.
--   The bench's clocks (as tb_timers): a state is two clocks (S then H); state n's S ends it; the 6-state edge at the
-- S that ends a state n with n mod 6 = 5. A write `wr` returns m = its data state (the cycle's state 1, so the cycle's
-- first state is m - 1): the start is taken at the first 6-state edge ending a state >= m - 1 + 4 - 1 (cpu.md 6.7;
-- the package's AD_START_ST, `start_of`); the ten steps end at that edge + 10 L (L = 12 at FR = 1, 18 at FR = 0);
-- ADF's pulse and the new ADCR
-- are in the state two behind the end's state (the edge's state + 1 is "the state behind the edge", the pulse one
-- behind it: the timer's form, README 14.3); `ad_start` is high in the state behind the start's state. "Pulse state
-- p" = the pulse is high in state p.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use work.upd78312_periph_pkg.all;

entity tb_adc is
  generic (LOG : string := "adc.log"; MO : boolean := false);   -- MO: unused (the converter has no manual-only part)
end entity;

architecture sim of tb_adc is
  signal clk : std_logic := '0';
  signal s_ce, h_ce : std_logic := '0';
  signal rst_b : std_logic := '0';
  signal rst : std_logic;
  signal done : boolean := false;
  signal n : natural := 0;
  signal e6 : std_logic;
  signal a : unsigned(7 downto 0) := x"00";
  signal wd : unsigned(15 downto 0) := x"0000";
  signal we, wide : std_logic := '0';
  signal rd : unsigned(15 downto 0);
  signal exif2 : std_logic := '0';
  signal an : adc_an_t := (x"11", x"22", x"33", x"44");
  signal busy : std_logic_vector(3 downto 0) := "0000";
  signal st : std_logic_vector(3 downto 0);
  signal adf : std_logic;
  -- the pulses' states: ADF (index 4) and ad_start per channel (0 - 3)
  type evl is array (0 to 4, 0 to 63) of integer;
  type evc is array (0 to 4) of natural;
  shared variable ev : evl;
  shared variable ec : evc;
  signal clear_ev : boolean := false;
begin
  clk <= not clk after 5 ns when not done;
  cl : process (clk)
    variable k : natural := 0;
  begin
    if rising_edge(clk) then
      k := 1 - k;
      if k = 1 then s_ce <= '1'; h_ce <= '0'; else s_ce <= '0'; h_ce <= '1'; end if;
      if s_ce = '1' then n <= n + 1; end if;
    end if;
  end process;
  e6 <= '1' when n mod 6 = 5 else '0';
  rst <= '1' when n < 4 or rst_b = '1' else '0';

  dut : entity work.upd78312_adc
    port map (clk => clk, rst => rst, state_ce => s_ce, e6 => e6, p_a => a, p_wd => wd, p_we => we, p_wide => wide,
              rd => rd, exif2 => exif2, an => an, ad_start => st, ad_busy => busy, adf => adf);
  phm : entity work.tb_adc_phasemon generic map (LOG => LOG & ".phases") port map (clk => clk, fin => done);

  evp : process (clk)
    variable p : std_logic_vector(4 downto 0);
  begin
    if rising_edge(clk) then
      if clear_ev then
        for i in 0 to 4 loop ec(i) := 0; end loop;
      elsif s_ce = '1' then
        p := adf & st;
        for i in 0 to 4 loop
          if p(i) = '1' and ec(i) < 64 then ev(i, ec(i)) := n; ec(i) := ec(i) + 1; end if;
        end loop;
      end if;
    end if;
  end process;

  main : process
    file fl : text open write_mode is LOG;
    variable l : line;
    variable nok, nbad : natural := 0;
    variable m, s, e, b, x : integer;
    variable r : natural;

    procedure to_state(stt : natural) is
    begin
      while n < stt loop wait until rising_edge(clk); end loop;
    end procedure;
    procedure check(c : boolean; name : string) is
    begin
      if c then nok := nok + 1; write(l, "ok   " & name);
      else nbad := nbad + 1; write(l, "FAIL " & name); end if;
      writeline(fl, l);
    end procedure;
    procedure clr_ev is
    begin
      clear_ev <= true; wait until rising_edge(clk); clear_ev <= false; wait until rising_edge(clk);
    end procedure;
    -- a write (the cycle's state 1 = m)
    procedure wr(ad : natural; d : natural; w : std_logic := '0') is
    begin
      to_state(n + 1);
      m := n;
      a <= to_unsigned(ad, 8); wd <= to_unsigned(d, 16); wide <= w; we <= '1';
      to_state(m + 1);
      we <= '0'; wide <= '0';
    end procedure;
    -- a read whose last state (state 2) is the state `at` (0: the next possible); the byte at the address
    procedure rdx(ad : natural; variable rv : out natural; at : natural := 0) is
    begin
      if at = 0 then to_state(n + 1); else to_state(at - 1); end if;
      a <= to_unsigned(ad, 8);
      to_state(n + 1);
      rv := to_integer(rd(7 downto 0));
    end procedure;
    function at_or_after(xx, md, rr : integer) return integer is
      variable y : integer := xx;
    begin
      while y mod md /= rr loop y := y + 1; end loop;
      return y;
    end function;
    -- the start's state (its 6-state edge ends it) behind a write whose data state is mm: "the first 6-state edge at
    -- least 4 states behind the ADM write's first state" (cpu.md 6.7 [C: A28]; the edge counted as the start of the
    -- state behind it). The 4 is written here, not taken from the package's AD_START_ST, so that the bench judges it
    constant START4 : integer := 4;
    function start_of(mm : integer) return integer is
    begin
      return at_or_after(mm - 1 + START4 - 1, 6, 5);
    end function;
    impure function evstr(i : natural) return string is
      variable ll : line;
    begin
      write(ll, string'("["));
      for k in 0 to 63 loop
        exit when k >= ec(i);
        write(ll, integer'image(ev(i, k)) & " ");
      end loop;
      write(ll, string'("]"));
      return ll.all;
    end function;
    procedure expect_ev(i : natural; ex : integer; k : natural; name : string) is
    begin
      check(ec(i) > k and ev(i, k) = ex, name & ": pulse " & integer'image(k) & " in state " & integer'image(ex) &
            " (got " & evstr(i) & ")");
    end procedure;
    procedure expect_none(i : natural; name : string) is
    begin
      check(ec(i) = 0, name & " (got " & evstr(i) & ")");
    end procedure;
    -- the starts in order over all channels: the k-th start (any channel) is in state ex on channel ch
    procedure expect_start(ch : natural; ex : integer; k : natural; name : string) is
    begin
      expect_ev(ch, ex, k, name & " (ad_start(" & integer'image(ch) & "))");
    end procedure;
    variable per : integer;
  begin
    to_state(8);
    -- ---- reset values -------------------------------------------------------------------------------------------
    rdx(16#68#, r); check(r = 0, "reset: ADM = 00H [M p.168]");
    rdx(16#6A#, r); check(r = 16#FF#, "power-up: ADCR = FFH ([O]; not affected by RESET [M p.169])");
    rdx(16#69#, r); check(r = 16#FF#, "FF69H: no register (cpu.md 8 item 25)");
    rdx(16#6B#, r); check(r = 16#FF#, "FF6BH: no register");
    clr_ev;
    to_state(n + 300);
    expect_none(4, "ADM = 00H: no conversion, no ADF");
    wr(16#68#, 16#3E#);                                 -- TRG, FR, ANI = 11, bits 5 / 3 written 1, CS = 0
    rdx(16#68#, r); check(r = 16#16#, "ADM: bits 5 and 3 read 0, the rest as written ([O]; Figure 4-58 [M p.168])");
    wr(16#68#, 0);

    -- ---- select mode, FR = 1 and FR = 0 --------------------------------------------------------------------------
    for fr in 1 downto 0 loop
      if fr = 1 then per := 120; else per := 180; end if;
      clr_ev;
      to_state(n + 3 + fr);                             -- another phase of the write against the chain
      if fr = 1 then wr(16#68#, 16#93#); else wr(16#68#, 16#85#); end if;   -- CS, (FR), select AN1 / AN2
      s := start_of(m);
      e := s + per;
      to_state(e + 2 * per + 4);
      if fr = 1 then x := 1; else x := 2; end if;
      expect_start(x, s + 1, 0, "select FR = " & integer'image(fr) & ": the start one state behind the first " &
                   "6-state edge AD_START_ST behind the write (cpu.md 6.7 [C: A28])");
      expect_ev(4, e + 2, 0, "select FR = " & integer'image(fr) & ": ADF " & integer'image(per) & " states behind " &
                "the start's edge, one state behind the tenth step's (Figure 4-58 [M p.168]; cpu.md 6.7)");
      expect_start(x, e + 1, 1, "select: the next conversion starts at once on the same input [M p.169]");
      expect_ev(4, e + per + 2, 1, "select: the second ADF one period later");
      expect_ev(4, e + 2 * per + 2, 2, "select: the third");
      check(ec(0) + ec(1) + ec(2) + ec(3) - ec(x) = 0, "select: no other channel started");
      -- ADCR changes with ADF: a read whose last state is the pulse's state gives the new value, one state earlier
      -- the old (FR = 1: ADCR held FFH or the other channel's value)
      wr(16#68#, 0);
      if fr = 1 then wr(16#68#, 16#97#); else wr(16#68#, 16#81#); end if;   -- AN3 / AN0 now: another value
      s := start_of(m);
      e := s + per;
      rdx(16#6A#, r, e + 1);
      check(r = to_integer(an(x)), "ADCR keeps the old result while a conversion runs, up to the state in front of " &
            "ADF's pulse (cpu.md 6.7)");
      rdx(16#6A#, b, e + 2);
      if fr = 1 then x := 3; else x := 0; end if;
      check(b = to_integer(an(x)), "ADCR: the new result in ADF's pulse state (ADCR and ADF change together, " &
            "cpu.md 6.7; the value at the end, hdl/upd78312/README.md 17.3)");
      wr(16#68#, 0);
    end loop;

    -- ---- scan mode, FR = 1 (AN0 - AN2) and FR = 0 (AN0 - AN3) ---------------------------------------------------
    for fr in 1 downto 0 loop
      if fr = 1 then per := 120; else per := 180; end if;
      clr_ev;
      if fr = 1 then wr(16#68#, 16#94#); else wr(16#68#, 16#86#); end if;   -- CS, (FR), ANI = 10 / 11, MS = 0
      s := start_of(m);
      for k in 0 to 4 loop
        if fr = 1 then x := k mod 3; else x := k mod 4; end if;
        rdx(16#6A#, r, s + k * per + 2 + 2);
        if k > 0 then
          check(r = to_integer(an((x + 3 - fr) mod (4 - fr))), "scan FR = " & integer'image(fr) & ": ADCR = the " &
                "previous input's value behind ADF " & integer'image(k - 1) & " [M p.169]");
        end if;
      end loop;
      to_state(s + 5 * per + 4);
      for k in 0 to 4 loop
        if fr = 1 then x := k mod 3; else x := k mod 4; end if;
        expect_start(x, s + k * per + 1, k / (4 - fr), "scan FR = " & integer'image(fr) & ": conversion " &
                     integer'image(k) & " on AN" & integer'image(x) & " (AN0 ... ANI in order [M p.169])");
        expect_ev(4, s + (k + 1) * per + 2, k, "scan FR = " & integer'image(fr) & ": ADF of conversion " &
                  integer'image(k));
      end loop;
      wr(16#68#, 0);
    end loop;

    -- ---- the start constant: every phase of the write against the chain (cpu.md 6.7 [C: A28]) ---------------------
    for ph in 0 to 5 loop
      clr_ev;
      to_state(at_or_after(n + 1, 6, ph));
      wr(16#68#, 16#91#);                               -- CS, FR, select AN0
      s := start_of(m);
      to_state(s + 4);
      expect_start(0, s + 1, 0, "the start with the write's data state at chain phase " & integer'image(m mod 6) &
                   ": the first 6-state edge whose state is " & integer'image(START4 - 1) & " or more behind the " &
                   "cycle's first state");
      wr(16#68#, 0);
    end loop;

    -- ---- ADM rewritten in a conversion: stopped, initialised, no ADF, ADCR kept [M p.169] ---------------------------
    wr(16#68#, 16#93#);                                  -- AN1
    s := start_of(m);
    to_state(s + 125 + 4);                               -- behind the first ADF: ADCR = AN1's value
    clr_ev;
    to_state(s + 120 + 60);
    wr(16#68#, 16#97#);                                  -- AN3, in the middle of the second conversion
    b := start_of(m);
    to_state(s + 240 + 6);
    expect_none(4, "ADM rewritten in a conversion: no ADF at the old conversion's end [M p.169]");
    rdx(16#6A#, r);
    check(r = 16#22#, "ADM rewritten in a conversion: ADCR not updated [M p.169]");
    to_state(b + 124);
    expect_start(3, b + 1, 0, "ADM rewritten: the new conversion from the new write's start");
    expect_ev(4, b + 122, 0, "ADM rewritten: ADF a whole conversion behind the new start");
    clr_ev;
    to_state(n + 30);
    wr(16#68#, 16#17#);                                  -- CS = 0 inside a conversion
    to_state(n + 400);
    expect_none(4, "CS = 0 in a conversion: stopped, no ADF [M p.167]");
    expect_none(3, "CS = 0: no start");
    rdx(16#6A#, r);
    check(r = 16#44#, "CS = 0: ADCR keeps the last result");
    -- a 16-bit write at FF68H: ADM takes the low byte (the byte rule, README 1.4); a write of ADCR goes nowhere
    clr_ev;
    wr(16#68#, 16#5591#, '1');
    s := start_of(m);
    to_state(s + 124);
    expect_start(0, s + 1, 0, "a 16-bit write at FF68H: ADM = the low byte (91H), a start");
    wr(16#6A#, 16#00#);
    rdx(16#6A#, r);
    check(r = 16#11#, "ADCR is read only: a write goes nowhere [M p.73]");
    wr(16#68#, 0);

    -- ---- TRG: EXIF2's set pulse starts, every later one re-initialises [M p.167, p.169; cpu.md 6.7] ----------------
    clr_ev;
    wr(16#68#, 16#D4#);                                  -- CS, TRG, FR, scan AN0 - AN2
    to_state(n + 300);
    expect_none(0, "TRG = 1: nothing runs before EXIF2 [M p.167]");
    expect_none(4, "TRG = 1: no ADF before EXIF2");
    x := at_or_after(n + 1, 6, 2);                       -- the pulse in a state that is not an edge's
    to_state(x);
    exif2 <= '1';
    to_state(x + 1);
    exif2 <= '0';
    s := at_or_after(x, 6, 5);
    to_state(s + 120 + 70);
    expect_start(0, s + 1, 0, "TRG: the start at the first 6-state edge at or behind EXIF2's pulse (cpu.md 6.7)");
    expect_ev(4, s + 122, 0, "TRG: ADF a conversion later");
    expect_start(1, s + 121, 0, "TRG: performed consecutively, scan on to AN1 [M p.167]");
    -- a second pulse inside AN1's conversion, in an edge's state: re-initialised at that edge, scan from AN0
    x := at_or_after(n + 1, 6, 5);
    to_state(x);
    exif2 <= '1';
    to_state(x + 1);
    exif2 <= '0';
    to_state(x + 130);
    check(ec(4) = 2, "TRG: the second pulse drops the conversion in hand (no ADF at its end: the first conversion's " &
          "and the restart's only) (got " & evstr(4) & ")");
    expect_start(0, x + 1, 1, "TRG: a pulse in an edge's state restarts at that edge, scan from AN0 ([M p.169]: " &
                 "initialised)");
    expect_ev(4, x + 122, 1, "TRG: ADF a conversion behind the restart");
    wr(16#68#, 0);
    clr_ev;
    wr(16#68#, 16#54#);                                  -- TRG with CS = 0
    to_state(n + 3);
    exif2 <= '1';
    to_state(n + 1);
    exif2 <= '0';
    to_state(n + 300);
    expect_none(0, "TRG with CS = 0: EXIF2 starts nothing [M p.168]");
    wr(16#68#, 0);

    -- ---- the stretch by busy (README 17) -------------------------------------------------------------------------
    -- (a) busy rises inside the conversion and falls after the chip's time, off an edge: the end where it is seen low
    wr(16#68#, 16#97#);                                  -- ADCR = AN3's value first
    s := start_of(m);
    to_state(s + 125);
    wr(16#68#, 0);
    clr_ev;
    wr(16#68#, 16#94#);                                  -- scan AN0 - AN2, FR = 1
    s := start_of(m);
    e := s + 120;
    to_state(s + 3);
    busy(0) <= '1';
    busy(1) <= '1';                                      -- another channel's busy: not looked at for AN0
    b := at_or_after(e + 20, 6, 2);                      -- the first state that samples busy(0) = 0
    to_state(b);
    busy(0) <= '0';
    x := at_or_after(b, 6, 5);                           -- the next start: the first 6-state edge at or behind b
    rdx(16#6A#, r, b + 1);
    check(r = 16#44#, "stretch: ADCR not loaded at the chip's time while busy is high");
    to_state(x + 4);
    busy(1) <= '0';
    check(ec(4) = 0 or ev(4, 0) = b + 2, "stretch: no ADF at the chip's time (got " & evstr(4) & ")");
    expect_ev(4, b + 2, 0, "stretch: ADF one state behind the S that samples busy low (the end, hdl/upd78312/README.md 17.3)");
    rdx(16#6A#, r);
    check(r = 16#11#, "stretch: ADCR = AN0's value at the end");
    expect_start(1, x + 1, 0, "stretch: the next conversion at the first 6-state edge at or behind the end, " &
                 "the scan advanced to AN1");
    to_state(x + 124);
    expect_ev(4, x + 122, 1, "behind a stretch: the next conversion a chip's time long");
    -- (b) busy rising too late (first high in the state behind the chip's end): ignored
    wr(16#68#, 0);
    clr_ev;
    wr(16#68#, 16#93#);                                  -- select AN1
    s := start_of(m);
    e := s + 120;
    to_state(e + 1);
    busy(1) <= '1';
    to_state(e + 5);
    expect_ev(4, e + 2, 0, "busy rising behind the chip's time: ignored, the end at the tenth step");
    expect_start(1, e + 1, 1, "busy rising behind the chip's time: the next start at once");
    busy(1) <= '0';
    -- (g) another channel's busy high across the end: not looked at
    to_state(n + 10);
    wr(16#68#, 0);
    clr_ev;
    wr(16#68#, 16#93#);                                  -- select AN1
    s := start_of(m);
    to_state(s + 3);
    busy(2) <= '1';
    to_state(s + 130);
    busy(2) <= '0';
    expect_ev(4, s + 122, 0, "busy of a channel not converted: no stretch (the selected channel's busy only)");
    -- (c) busy high and low again inside the conversion: no stretch
    to_state(n + 10);
    wr(16#68#, 0);
    clr_ev;
    wr(16#68#, 16#93#);
    s := start_of(m);
    to_state(s + 10);
    busy(1) <= '1';
    to_state(s + 100);
    busy(1) <= '0';
    to_state(s + 125);
    expect_ev(4, s + 122, 0, "busy high and low inside the chip's time: the end at the tenth step");
    -- (d) busy high at the end's edge itself: a stretch
    wr(16#68#, 0);
    clr_ev;
    wr(16#68#, 16#93#);
    s := start_of(m);
    e := s + 120;
    to_state(e);
    busy(1) <= '1';                                      -- high from the end's state on
    b := e + 6;                                          -- an edge's state: the restart at once
    to_state(b);
    busy(1) <= '0';
    to_state(b + 5);
    expect_ev(4, b + 2, 0, "busy high in the tenth step's state: stretched to the state that samples it low");
    x := at_or_after(b, 6, 5);
    expect_start(1, x + 1, 1, "a stretch ending in an edge's state: the next start at that edge");
    -- (e) an ADM write inside a stretch: stopped, no ADF, ADCR kept
    wr(16#68#, 0);
    wr(16#68#, 16#91#);                                  -- AN0 to set ADCR = 11H first
    s := start_of(m);
    to_state(s + 125);
    wr(16#68#, 0);
    clr_ev;
    wr(16#68#, 16#93#);
    s := start_of(m);
    e := s + 120;
    to_state(s + 3);
    busy(1) <= '1';
    to_state(e + 30);
    wr(16#68#, 16#00#);                                  -- inside the stretch
    to_state(n + 10);
    busy(1) <= '0';
    to_state(n + 300);
    expect_none(4, "an ADM write inside a stretch: stopped, no ADF (as on the chip [M p.169])");
    rdx(16#6A#, r);
    check(r = 16#11#, "an ADM write inside a stretch: ADCR not updated");
    -- (f) an EXIF2 restart inside a stretch (TRG = 1): re-initialised
    clr_ev;
    wr(16#68#, 16#D3#);
    x := at_or_after(n + 1, 6, 5);
    to_state(x);
    exif2 <= '1';
    busy(1) <= '1';
    to_state(x + 1);
    exif2 <= '0';
    to_state(x + 140);
    exif2 <= '1';
    b := n;
    to_state(n + 1);
    exif2 <= '0';
    busy(1) <= '0';
    s := at_or_after(b, 6, 5);
    to_state(s + 124);
    expect_ev(4, s + 122, 0, "EXIF2 inside a stretch: re-initialised, the only ADF a conversion behind the restart");
    expect_start(1, s + 1, 1, "EXIF2 inside a stretch: the restart at the first edge at or behind the pulse");
    wr(16#68#, 0);

    -- ---- /RESET: ADM cleared, the conversion stopped, ADCR kept [M p.168 - 169] ------------------------------------
    wr(16#68#, 16#93#);
    s := start_of(m);
    to_state(s + 125);
    rdx(16#6A#, r);
    check(r = 16#22#, "in front of /RESET: ADCR = AN1's value");
    clr_ev;
    to_state(n + 20);
    rst_b <= '1';
    to_state(n + 3);
    rst_b <= '0';
    to_state(n + 300);
    expect_none(4, "/RESET: the conversion stopped, no ADF");
    rdx(16#68#, r); check(r = 0, "/RESET: ADM = 00H [M p.168]");
    rdx(16#6A#, r); check(r = 16#22#, "/RESET: ADCR not affected [M p.169]");

    write(l, "tb_adc: " & integer'image(nok) & " / " & integer'image(nok + nbad) & " checks pass");
    writeline(fl, l);
    done <= true;
    wait;
  end process;
end architecture;
