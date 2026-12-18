-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The timer side's units alone (hdl/upd78312/README.md 2.12, 12 - 15): upd78312_extint, upd78312_tbase,
-- upd78312_timer, upd78312_count, joined as in upd78312_chip, driven through their SFR port at the core's instants
-- (README 1.4: a write's data state is state 1 of the cycle, a read takes the cycle's last state; a timer / count unit
-- register's cycle ends on its unit's edge, upd78312_biu's rule). Every expectation is computed here from the manual's
-- rules and cpu.md's captured latencies (the page in each check's name), never from a run.
--   The bench's clocks: a state is two clocks (S then H); state n's S ends it; the clock chain as system control
-- makes it (cpu.md 2.4): ch = n mod 6, a 3-state edge at the S that starts a state k with k mod 3 = 0, a 6-state edge
-- where k mod 6 = 0; the time base TBC = n + TB0 (the S register, so TBCk falls at the S that starts a state k with
-- (k + TB0) mod 2^(k+1) = 0). "Pulse state p": the set pulse is high in state p (the controller takes it at the S that
-- ends p). MO = the generic MANUAL_ONLY.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use work.upd78312_periph_pkg.all;

entity tb_timers is
  generic (LOG : string := "timers.log"; MO : boolean := false);
end entity;

architecture sim of tb_timers is
  constant TB0 : natural := 16#FF000#;        -- the time base's value in state 0 (TBC19's fall inside the run)
  signal clk : std_logic := '0';
  signal s_ce, h_ce, rst : std_logic := '0';
  signal done : boolean := false;
  signal n : natural := 0;
  signal e3, e6 : std_logic;
  signal tbc : unsigned(19 downto 0);
  signal a : unsigned(7 downto 0) := x"00";
  signal wd : unsigned(15 downto 0) := x"0000";
  signal we, wide : std_logic := '0';
  signal rd_e, rd_b, rd_t, rd_c, rd : unsigned(15 downto 0);
  signal inte : std_logic_vector(2 downto 0) := "111";
  signal ci, ctrl, clr : std_logic_vector(1 downto 0) := "00";
  signal exif, tmf : std_logic_vector(2 downto 0);
  signal crf, frcc_pwm : std_logic_vector(3 downto 0);
  signal frcc_u : unsigned(3 downto 0);
  signal tbf, wdt, prc, nmi_es, to0, to1 : std_logic;
  -- the pulses' states: per source (0 - 3 CRF00 - CRF11, 4 - 6 EXIF0 - 2, 7 - 9 TMF0 - 2, 10 TBF, 11 the watchdog)
  type evl is array (0 to 11, 0 to 63) of integer;
  type evc is array (0 to 11) of natural;
  shared variable ev : evl;
  shared variable ec : evc;
  signal clear_ev : boolean := false;
  signal to_log : std_logic_vector(1 downto 0);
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
  e3 <= '1' when n mod 3 = 2 else '0';
  e6 <= '1' when n mod 6 = 5 else '0';
  tbc <= to_unsigned((n + TB0) mod 2 ** 20, 20);
  rst <= '1' when n < 4 else '0';

  ext : entity work.upd78312_extint
    port map (clk => clk, rst => rst, state_ce => s_ce, h_ce => h_ce, p_a => a, p_wd => wd, p_we => we, p_wide => wide,
              rd => rd_e, inte => inte, exif => exif, nmi_es => nmi_es);
  tbs : entity work.upd78312_tbase
    port map (clk => clk, rst => rst, state_ce => s_ce, tbc => tbc, p_a => a, p_wd => wd, p_we => we, p_wide => wide,
              rd => rd_b, tbf => tbf, wdt => wdt, prc => prc);
  tmr : entity work.upd78312_timer
    generic map (MANUAL_ONLY => MO)
    port map (clk => clk, rst => rst, state_ce => s_ce, e6 => e6, tbc => tbc(6 downto 0), p_a => a, p_wd => wd,
              p_we => we, p_wide => wide, rd => rd_t, exif2 => exif(2), tmf => tmf, to0 => to0, to1 => to1);
  cnt : entity work.upd78312_count
    generic map (MANUAL_ONLY => MO)
    port map (clk => clk, rst => rst, state_ce => s_ce, e3 => e3, tbc => tbc, p_a => a, p_wd => wd, p_we => we,
              p_wide => wide, rd => rd_c, ci => ci, ctrl => ctrl, clr => clr, tbf => tbf, exif => exif(1 downto 0),
              crf => crf, frcc_pwm => frcc_u);
  rd <= rd_e and rd_b and rd_t and rd_c;
  phm : entity work.tb_timers_phasemon generic map (LOG => LOG & ".phases") port map (clk => clk, fin => done);
  to_log <= to1 & to0;

  -- the pulses' states (taken at the S that ends the state they are high in)
  evp : process (clk)
    variable p : std_logic_vector(11 downto 0);
  begin
    if rising_edge(clk) then
      if clear_ev then
        for i in 0 to 11 loop ec(i) := 0; end loop;
      elsif s_ce = '1' then
        p := wdt & tbf & tmf & exif & crf;
        for i in 0 to 11 loop
          if p(i) = '1' and ec(i) < 64 then ev(i, ec(i)) := n; ec(i) := ec(i) + 1; end if;
        end loop;
      end if;
    end if;
  end process;

  main : process
    file fl : text open write_mode is LOG;
    variable l : line;
    variable nok, nbad : natural := 0;
    variable m, e0, s, v, k0 : integer;

    procedure to_state(st : natural) is
    begin
      while n < st loop wait until rising_edge(clk); end loop;
    end procedure;
    procedure check(c : boolean; name : string) is
    begin
      if c then nok := nok + 1; write(l, "ok   " & name);
      else nbad := nbad + 1; write(l, "FAIL " & name); end if;
      writeline(fl, l);
    end procedure;
    procedure note(s : string) is
    begin
      write(l, "     " & s); writeline(fl, l);
    end procedure;
    procedure clr_ev is
    begin
      clear_ev <= true; wait until rising_edge(clk); clear_ev <= false; wait until rising_edge(clk);
    end procedure;
    -- a write; returns the state of its data state (the cycle's state 1)
    procedure wr(ad : natural; d : natural; w : std_logic := '0') is
    begin
      to_state(n + 1);
      m := n;
      a <= to_unsigned(ad, 8); wd <= to_unsigned(d, 16); wide <= w; we <= '1';
      to_state(m + 1);
      we <= '0'; wide <= '0';
      to_state(m + 12);                     -- behind the longest unit cycle
    end procedure;
    -- a read: the address from state 1; the value of the cycle's last state (an ordinary SFR: state 2; a unit
    -- register: the state that ends on its unit's edge, from state umin on)
    procedure rdx(ad : natural; variable r : out natural; wide16 : boolean := false) is
      variable last : natural;
      variable ua : unsigned(7 downto 0);
    begin
      to_state(n + 1);
      m := n;
      a <= to_unsigned(ad, 8);
      ua := to_unsigned(ad, 8);
      if ua(7 downto 3) = "10001" then                       -- TMn / MDn: a 6-state edge from state 4 on
        last := m + 3; while last mod 6 /= 5 loop last := last + 1; end loop;
      elsif ua(7 downto 2) = "100000" then                   -- TMCn: from state 2 on
        last := m + 1; while last mod 6 /= 5 loop last := last + 1; end loop;
      elsif ua(7 downto 3) = "00001" or ua(7 downto 2) = "000111" or ua(7 downto 1) = "0111001" or
            ua(7 downto 1) = "0111101" then                  -- the count unit: a 3-state edge from state 2 on
        last := m + 1; while last mod 3 /= 2 loop last := last + 1; end loop;
      else
        last := m + 1;
      end if;
      to_state(last);
      if wide16 then r := to_integer(rd); else r := to_integer(rd(7 downto 0)); end if;
      to_state(last + 2);
    end procedure;
    -- the first state s >= x with s mod md = r
    function at_or_after(x, md, r : integer) return integer is
      variable y : integer := x;
    begin
      while y mod md /= r loop y := y + 1; end loop;
      return y;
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
    procedure expect_ev(i : natural; e : integer; k : natural; name : string) is
    begin
      check(ec(i) > k and ev(i, k) = e, name & ": pulse " & integer'image(k) & " in state " & integer'image(e) &
            " (got " & evstr(i) & ")");
    end procedure;
    variable r : natural;
    variable b, nn : integer;
  begin
    to_state(8);
    -- ---- reset values -------------------------------------------------------------------------------------------
    rdx(16#80#, r); check(r = 0, "reset: TMC0 = 00H [M p.131]");
    rdx(16#82#, r); check(r = 0, "reset: TMC1 = 00H [M p.132]");
    rdx(16#48#, r); check(r = 0, "reset: INTM = 00H [M p.179]");
    rdx(16#46#, r); check(r = 0, "reset: TBM = 00H [M p.174]");
    rdx(16#42#, r); check(r = 0, "reset: WDM = 00H [M p.176]");
    rdx(16#72#, r); check(r = 0, "reset: UDCC0 = 00H [M p.100]");
    rdx(16#7A#, r); check(r = 0, "reset: UDCC1 = 00H [M p.100]");
    rdx(16#74#, r); check(r = 0, "reset: CRC = 00H [M p.103]");
    rdx(16#70#, r); check(r = 0, "reset: CUIM = 00H [M p.104]");
    rdx(16#64#, r); check(r = 0, "reset: CPTM = 00H [M p.122]");
    rdx(16#60#, r); check(r = 0, "reset: FRCC = 00H [M p.122]");
    rdx(16#81#, r); check(r = 16#FF#, "FF81H: no register (cpu.md 8 item 25)");
    check(nmi_es = '0' and prc = '0', "reset: ESNMI = 0, PRC = 0 [M p.179, p.176]");

    -- ---- the taps at state 4096 (every TBCk with k <= 19 falls there: TB0 = FF000H) -----------------------------
    wr(16#46#, 3);                                     -- TBM = 11: TBC19
    wr(16#60#, 16#00#);
    clr_ev;
    to_state(4096 - 6);
    rdx(16#60#, r);
    check(r = 0, "FRCC: OVF 0 in front of TBC17's carry");
    to_state(4096 + 4);
    expect_ev(10, 4096 + 1, 0, "TBM = 3: TBF one state behind TBC19's fall [M p.174; cpu.md 6.1]");
    rdx(16#60#, r);
    check(r = 16#80#, "FRCC: OVF set by TBC17's carry (CCLK = 0) [M p.124]");
    wr(16#60#, 16#00#);

    -- ---- timer 1, interval, fCLK / 6 ----------------------------------------------------------------------------
    for t in 0 to 2 loop
      case t is
        when 0 => nn := 0; when 1 => nn := 1; when others => nn := 5;
      end case;
      wr(16#8C#, 16#1234#, '1');                     -- TM1 not 0000H
      wr(16#8E#, nn, '1');                           -- MD1 = N
      clr_ev;
      wr(16#82#, 16#80#);                            -- TS1, fCLK / 6
      e0 := at_or_after(m + 1, 6, 5) + 1;            -- the edge the TMC1 cycle ends on (README 14.2)
      b := e0 + 6 * (nn + 1);
      to_state(e0 + 6 * (nn + 1) * 3 + 10);
      expect_ev(9, b + 1, 0, "timer 1 fCLK/6, MD1 = " & integer'image(nn) & ": TMF2 at the edge + 6 (MD + 1) + 1 " &
                "[M p.133 - 134; cpu.md 6.3]");
      expect_ev(8, b + 1, 0, "timer 1 fCLK/6, MD1 = " & integer'image(nn) & ": TMF1 with TMF2 (Figure 4-41 (a) " &
                "[M p.137])");
      expect_ev(9, b + 1 + 6 * (nn + 1), 1, "timer 1: the period MD + 1 count clocks [M p.133]");
      expect_ev(9, b + 1 + 12 * (nn + 1), 2, "timer 1: the third period");
      wr(16#82#, 16#00#);
    end loop;
    -- MD1 = FFFFH: the reload at the borrow puts FFFFH into TM1, the next count FFFEH (the boundary)
    wr(16#8E#, 1, '1');
    wr(16#82#, 16#80#);
    e0 := at_or_after(m + 1, 6, 5) + 1;
    wr(16#8E#, 16#FFFF#, '1');                       -- inside the first period (TM1 = 1 ... 0)
    to_state(e0 + 12 + 1);                           -- behind the borrow at e0 + 12
    rdx(16#8C#, r, true);
    check(r >= 16#FFF0#, "MD1 = FFFFH: TM1 reloaded with FFFFH at the borrow, counting down = " &
          integer'image(r));
    wr(16#82#, 16#00#);
    -- a read of TM1 while counting: the value of the cycle's last state
    wr(16#8E#, 100, '1');
    wr(16#82#, 16#80#);
    e0 := at_or_after(m + 1, 6, 5) + 1;
    to_state(e0 + 6 * 10 + 2);
    rdx(16#8C#, r, true);
    -- the read's last state ends on edge L: TM1 = 100 - (the edges from e0 + 6 to L - 6)
    check(r = 100 - ((at_or_after(m + 3, 6, 5) + 1 - 6) - e0) / 6, "TM1 read while counting: the count before the " &
          "edge its cycle ends on (cpu.md 6.1) = " & integer'image(r));
    -- TS = 0 stops, TM keeps its value [M p.133]
    wr(16#82#, 16#00#);
    rdx(16#8C#, v, true);
    to_state(n + 40);
    rdx(16#8C#, r, true);
    check(r = v, "TS1 = 0: TM1 holds its value [M p.133, Figure 4-40]");
    -- a write of MD while counting: not before the next reload [M p.133: MD retains the interval preset into TM]
    wr(16#8C#, 16#1234#, '1');
    wr(16#8E#, 3, '1');
    clr_ev;
    wr(16#82#, 16#80#);
    e0 := at_or_after(m + 1, 6, 5) + 1;
    to_state(e0 + 8);
    wr(16#8E#, 7, '1');                               -- MD1 = 7 inside the first period (TM1 counts 3 ... 0)
    to_state(e0 + 6 * 4 + 6 * 8 + 6 * 8 + 4);
    expect_ev(9, e0 + 6 * 4 + 1, 0, "MD1 written while counting: the period in hand keeps MD + 1 = 4");
    expect_ev(9, e0 + 6 * 4 + 6 * 8 + 1, 1, "MD1 written while counting: the next period is the new MD + 1 = 8");
    -- a write of TM while counting reaches the counter and is counted at its edge (cpu.md 6.3 [C: A9])
    clr_ev;
    wr(16#8C#, 10, '1');
    e0 := at_or_after(m + 3, 6, 5) + 1;               -- TM1's cycle: a 6-state edge from state 4 on
    to_state(e0 + 6 * 12);
    expect_ev(9, e0 + 6 * 10 + 1, 0, "TM1 = 10 written while counting: 9 behind its edge, the borrow 10 edges later");
    -- NOTE 2: a start with TM = 0000H borrows at once [M p.134; cpu.md 6.3 [C: A8, A10]]
    wr(16#82#, 16#00#);
    wr(16#8C#, 0, '1');
    clr_ev;
    wr(16#82#, 16#80#);
    e0 := at_or_after(m + 1, 6, 5) + 1;
    to_state(e0 + 10);
    expect_ev(9, e0 + 1, 0, "TS1 with TM1 = 0000H: the flag at the start's edge (NOTE 2 [M p.134])");
    -- a second TS = 1 restarts from MD (NOTE 1 [M p.133])
    clr_ev;
    to_state(e0 + 6 * 2 + 1);
    wr(16#82#, 16#80#);
    k0 := at_or_after(m + 1, 6, 5) + 1;
    to_state(k0 + 6 * 9 + 4);
    expect_ev(9, k0 + 6 * 8 + 1, 0, "TS1 written 1 again: preset from MD (MD1 = 7: 8 clocks) (NOTE 1 [M p.133])");
    wr(16#82#, 16#00#);

    -- ---- TO1: Q toggled by TMF2's set while ENTO1 = 1, TO = Q xor not ALV (cpu.md 6.3 [C: A15]) ------------------
    wr(16#8C#, 16#1234#, '1');
    wr(16#8E#, 2, '1');
    wr(16#82#, 16#04#);                                -- ALV = 1, ENTO1 = 0
    check(to1 = '0', "ENTO1 = 0, ALV = 1: TO1 inactive (low) [M p.132, p.134]");
    wr(16#82#, 16#00#);
    check(to1 = '1', "ENTO1 = 0, ALV = 0: TO1 inactive (high)");
    clr_ev;
    wr(16#82#, 16#8C#);                                -- TS1, ENTO1, ALV = 1
    e0 := at_or_after(m + 1, 6, 5) + 1;
    to_state(e0 + 17);                                 -- the first borrow at the S that starts e0 + 18
    check(to1 = '0', "TO1 before the first borrow: inactive");
    to_state(e0 + 18);
    check(to1 = '1', "TO1 toggled at the borrow's edge (the state of TMF2's edge; cpu.md 6.3 [C: A15])");
    to_state(e0 + 36);
    check(to1 = '0', "TO1 toggled again at the next borrow");
    wr(16#82#, 16#84#);
    check(to1 = '0', "ENTO1 = 0: TO1 back to inactive (Q cleared)");
    wr(16#82#, 16#00#);

    -- ---- timer 0: fCLK / 128 (TBC6's fall), TMF0, TO0 (MANUAL_ONLY) ---------------------------------------------
    wr(16#88#, 16#1234#, '1');
    wr(16#8A#, 1, '1');
    clr_ev;
    wr(16#80#, 16#C8#);                                -- TS0, TCLK0 = fCLK/128, ENTO0
    e0 := at_or_after(m + 1, 6, 5) + 1;
    k0 := at_or_after(e0, 128, (2 ** 20 - TB0) mod 128);   -- the first TBC6 fall at or behind the start's edge
    to_state(k0 + 256 + 2);
    if MO then check(to0 = '0', "TO0 (ENTO0, ALV = 0): toggled from inactive high at TMF0's borrow (MANUAL_ONLY)");
    else check(to0 = '1', "TO0 known from the manual only: off, TO0 stays inactive high (cpu.md 7)"); end if;
    to_state(k0 + 128 * 4 + 4);
    expect_ev(7, k0 + 256 + 1, 0, "timer 0 fCLK/128, MD0 = 1: started at TBC6's fall, TMF0 2 falls later " &
              "[M p.131; cpu.md 6.2]");
    expect_ev(7, k0 + 512 + 1, 1, "timer 0 fCLK/128: the period 2 x 128 states");
    wr(16#80#, 16#00#);

    -- ---- TRG: EXIF2's set pulse starts timer 0 (TRG = 1, interval) [M p.131, p.133] -----------------------------
    wr(16#48#, 16#40#);                                -- ES2 = 1: INTE2's rising edge
    wr(16#88#, 16#1234#, '1');
    wr(16#8A#, 4, '1');
    wr(16#80#, 16#02#);                                -- TRG = 1, TS0 = 0
    inte(2) <= '0';
    to_state(n + 10);
    clr_ev;
    to_state(n + 3);
    k0 := n; inte(2) <= '1';                           -- the pin rises behind S of state k0
    to_state(k0 + 60);
    expect_ev(6, k0 + 3, 0, "INTE2 rising (ES2 = 1): EXIF2's pulse 3 states behind the S the pin rose behind (H " &
              "samples k0 + 1, k0 + 2; cpu.md 6.9 [C: q54]; README 12.3)");
    e0 := at_or_after(k0 + 3, 6, 5) + 1;               -- the first 6-state edge that ends the pulse's state or later
    expect_ev(7, e0 + 6 * 5 + 1, 0, "TRG: timer 0 started at the count clock of EXIF2's pulse, TMF0 5 clocks later");
    rdx(16#80#, r);
    check(r = 16#82#, "TRG: TMC0's TS0 reads 1 (set by hardware [M p.133])");
    wr(16#80#, 16#00#);
    inte(2) <= '1';

    -- ---- timer 0 one-shot: TM0 on fCLK/12, MD0 on fCLK/128 (cpu.md 6.3 [C: A11 - A14]) ---------------------------
    wr(16#80#, 16#11#);                                -- MOD = 1, MCLK0 = fCLK/128, TCLK0 = fCLK/12
    clr_ev;
    wr(16#88#, 3, '1');                                -- TM0 = 3 while it stands: loaded and started
    e0 := at_or_after(m + 3, 6, 5) + 1;
    k0 := at_or_after(e0, 12, 0);                      -- the fCLK/12 edges: k mod 12 = 0
    to_state(k0 + 12 * 5);
    expect_ev(7, k0 + 12 * 3 + 1, 0, "one-shot TM0 = 3 on fCLK/12: TMF0 at the borrow out of 0000H, N + 1 clocks");
    check(ec(7) = 1, "one-shot: one TMF0 only (the counter stops [M p.135])");
    rdx(16#88#, r, true);
    check(r = 0, "one-shot: TM0 keeps 0000H [M p.135]");
    rdx(16#80#, r);
    check(r = 16#11#, "one-shot: TS0 reads 0 behind the borrow (TMC0 reads the run bits live, cpu.md 6.3)");
    clr_ev;
    wr(16#88#, 20, '1');
    e0 := at_or_after(m + 3, 6, 5) + 1;
    k0 := at_or_after(e0, 12, 0);
    wr(16#88#, 2, '1');                                -- ignored: TM0 runs (cpu.md 6.3 [C: A12])
    rdx(16#80#, r);
    check(r = 16#91#, "one-shot: TS0 reads 1 while TM0 runs");
    to_state(k0 + 12 * 22);
    expect_ev(7, k0 + 12 * 20 + 1, 0, "one-shot: a write while TM0 runs is ignored (20 + 1 clocks, not 2 + 1)");
    clr_ev;
    wr(16#8A#, 1, '1');                                -- MD0 = 1 on fCLK/128: MS0
    e0 := at_or_after(m + 3, 6, 5) + 1;
    k0 := at_or_after(e0, 128, (2 ** 20 - TB0) mod 128);
    rdx(16#80#, r);
    check(r = 16#31#, "one-shot: MS0 reads 1 while MD0 runs [M p.131]");
    to_state(k0 + 128 * 3);
    expect_ev(8, k0 + 128 + 1, 0, "one-shot MD0 = 1 on fCLK/128: TMF1 from MD0 at the borrow out of 0000H, N + 1 = " &
              "2 falls from the load (Figure 4-41 (b) [M p.137])");
    check(ec(7) = 0, "one-shot: MD0's borrow sets no TMF0");
    wr(16#80#, 16#00#);

    -- ---- external interrupts: edges and the noise remover (cpu.md 6.9; [M p.178 - 179]) -------------------------
    wr(16#48#, 16#00#);                                -- every edge falling
    clr_ev;
    k0 := n; inte(0) <= '0';
    to_state(k0 + 10);
    expect_ev(4, k0 + 3, 0, "INTE0 falling (ES0 = 0): EXIF0 at the rise + 3 (the second H sample)");
    k0 := n; inte(0) <= '1';
    to_state(k0 + 10);
    check(ec(4) = 1, "INTE0 rising with ES0 = 0: no request");
    wr(16#48#, 16#04#);                                -- ES0 = 1: both edges
    k0 := n; inte(0) <= '0';
    to_state(k0 + 10);
    k0 := n; inte(0) <= '1';
    to_state(k0 + 10);
    expect_ev(4, k0 + 3, 2, "INTE0 both edges (ES0 = 1): the rising edge too [M p.179]");
    -- INTE1 falling / both; INTE2 falling
    wr(16#48#, 16#00#);
    clr_ev;
    k0 := n; inte(1) <= '0'; to_state(k0 + 10); inte(1) <= '1'; to_state(n + 10);
    check(ec(5) = 1 and ev(5, 0) = k0 + 3, "INTE1 falling (ES1 = 0): one request " & evstr(5));
    wr(16#48#, 16#10#);
    k0 := n; inte(1) <= '0'; to_state(k0 + 10); inte(1) <= '1'; to_state(n + 10);
    check(ec(5) = 3, "INTE1 both edges (ES1 = 1): two more " & evstr(5));
    wr(16#48#, 16#00#);
    k0 := n; inte(2) <= '0'; to_state(k0 + 10); inte(2) <= '1'; to_state(n + 10);
    check(ec(6) = 1 and ev(6, 0) = k0 + 3, "INTE2 falling (ES2 = 0): one request, not at the rise " & evstr(6));
    -- the remover: a low pulse of one state (one H sample) is removed, one of two states (two samples) passes
    clr_ev;
    to_state(n + 1); inte(0) <= '0'; to_state(n + 1); inte(0) <= '1'; to_state(n + 12);
    check(ec(4) = 0, "INTE0: a pulse of one state (one sample) is noise (cpu.md 6.9 [C: q54])");
    to_state(n + 1); inte(0) <= '0'; to_state(n + 2); inte(0) <= '1'; to_state(n + 12);
    check(ec(4) = 1, "INTE0: a pulse of two states (two samples in a row) is a request");
    -- INTM written with a pin low: an edge selection makes no edge
    inte(2) <= '0'; to_state(n + 10);
    clr_ev;
    wr(16#48#, 16#40#); wr(16#48#, 16#00#); to_state(n + 10);
    check(ec(6) = 0, "an INTM write makes no edge (README 12.1) [O]");
    inte(2) <= '1'; to_state(n + 10);
    wr(16#48#, 16#01#);
    check(nmi_es = '1', "ESNMI = 1 to the controller: NMI's rising edge [M p.179]");
    rdx(16#48#, r);
    check(r = 16#01#, "INTM reads back with bits 7, 5, 3, 1 at 0");
    wr(16#48#, 16#FF#);
    rdx(16#48#, r);
    check(r = 16#55#, "INTM = FFH reads 55H (the unused bits 0 [M p.179])");
    wr(16#48#, 16#00#);

    -- ---- the time base's TBF (TBM) [M p.174] and the watchdog [M p.176 - 177] -----------------------------------
    -- the watchdog: RUN, WDI = 000 (TBC6): the request at the 256th fall [C: A4]
    clr_ev;
    wr(16#42#, 16#80#);
    k0 := at_or_after(m + 1, 128, (2 ** 20 - TB0) mod 128);   -- the first TBC6 fall behind the write's store
    to_state(k0 + 128 * 256 + 4);
    expect_ev(11, k0 + 128 * 255, 0, "watchdog on TBC6: the request in the state behind the 256th fall " &
              "(cpu.md 6.2 [C: A4])");
    -- the window: RUN written again while bits 7 - 4 are 0 (fewer than 16 counts): a request at once [M p.177]
    clr_ev;
    wr(16#42#, 16#80#);
    k0 := m;
    expect_ev(11, k0 + 1, 0, "watchdog: RUN = 1 again within 16 counts requests at once [M p.177; C: A4]");
    to_state(n + 128 * 17);
    clr_ev;
    wr(16#42#, 16#80#);
    to_state(n + 4);
    check(ec(11) = 0, "watchdog: RUN = 1 again after 16 counts clears it, no request");
    wr(16#42#, 16#16#);
    rdx(16#42#, r);
    check(r = 16#16# and prc = '1', "WDM reads back as written; PRC to the controller (cpu.md 6.2 [C: P20])");
    wr(16#42#, 16#00#);

    -- ---- the count unit ---------------------------------------------------------------------------------------
    wr(16#1C#, 16#FFFE#, '1');                        -- UDC0 near the wrap
    wr(16#08#, 2, '1');                               -- CR00 = 2: CRF00 compare
    wr(16#0A#, 16#5000#, '1');                        -- CR01 far
    clr_ev;
    wr(16#72#, 16#80#);                               -- CS0, up, internal fCLK/3, normal
    e0 := at_or_after(m + 2, 3, 2) + 1;               -- the edge that takes CS (cycle state 3 or later)
    to_state(e0 + 3 * 6);
    rdx(16#1C#, r, true);
    expect_ev(0, e0 + 3 * 4 + 1, 0, "UDC0 up from FFFEH on fCLK/3 from the edge after CS (cpu.md 6.4 [C: A17]): " &
              "the wrap, CRF00 one state behind the count that makes UDC0 = CR00 = 2 (cpu.md 6.4 [C: A18])");
    -- UDC1 down, CRF10 one count clock later (cpu.md 6.4 [C: A18])
    wr(16#1E#, 10, '1');
    wr(16#0C#, 7, '1');
    clr_ev;
    wr(16#7A#, 16#90#);                               -- CS1, down
    e0 := at_or_after(m + 2, 3, 2) + 1;
    to_state(e0 + 3 * 6);
    expect_ev(2, e0 + 3 * 3 + 3 + 1, 0, "UDC1 down 10 -> 7 at the third count; CRF10 one count clock later");
    wr(16#7A#, 16#00#);
    wr(16#72#, 16#00#);
    -- modulo mode, up: CR01 = 4: 0 1 2 3 4 0 ... (period N + 1), CRF01 at the count that reaches CR01 [M p.108;
    -- cpu.md 6.4 [C: A17]]
    wr(16#1C#, 0, '1');
    wr(16#0A#, 4, '1');
    wr(16#08#, 16#7777#, '1');
    clr_ev;
    wr(16#72#, 16#81#);
    e0 := at_or_after(m + 2, 3, 2) + 1;
    to_state(e0 + 3 * 12);
    expect_ev(1, e0 + 3 * 4 + 1, 0, "modulo up, CR01 = 4: CRF01 at the count to 4");
    expect_ev(1, e0 + 3 * 9 + 1, 1, "modulo up: the period N + 1 = 5 counts (the clear in place of a count)");
    -- a write of UDC0 while counting: counted at its edge, never the terminal condition (cpu.md 6.4 [C: A17, A19])
    clr_ev;
    wr(16#1C#, 4, '1');
    k0 := at_or_after(m + 2, 3, 2) + 1;
    to_state(k0 + 3 * 4);
    rdx(16#1C#, r, true);
    check(ec(1) = 0 and r >= 6 and r <= 9, "UDC0 = CR01 written while counting: counted at its edge, no clear and " &
          "no CRF01 (compare register value + 1 [M p.110]; cpu.md 6.4 [C: A19]) = " & integer'image(r));
    wr(16#72#, 16#00#);
    -- modulo down: from 2: 1 0 then CR01 preset (CRF01 at the count to 0)
    wr(16#1C#, 2, '1');
    wr(16#0A#, 3, '1');
    clr_ev;
    wr(16#72#, 16#91#);
    e0 := at_or_after(m + 2, 3, 2) + 1;
    to_state(e0 + 8);                                 -- the read ends on the edge e0 + 12: UDC0 of state e0 + 11
    rdx(16#1C#, r, true);
    expect_ev(1, e0 + 3 * 2 + 1, 0, "modulo down: CRF01 at the count to 0000H");
    check(r = 3, "modulo down: CR01 preset at the next count clock in place of a count [M p.108] = " &
          integer'image(r));
    rdx(16#72#, r);
    if MO then check(r = 16#B1#, "modulo down: CUF set by the preset (MANUAL_ONLY) [M p.102] = " & integer'image(r));
    else check(r = 16#91#, "COV / CUF known from the manual only: off (cpu.md 7) = " & integer'image(r)); end if;
    wr(16#72#, 16#00#);
    -- CLR1: the capture at the remover's output CU_CLR_DELAY states behind the rise, the clear at the next count
    -- clock (cpu.md 6.4 [C: A20, A21])
    wr(16#1E#, 0, '1');
    wr(16#74#, 16#10#);                               -- CM10 = 1: CR10 captures on CLR1
    clr_ev;
    wr(16#7A#, 16#84#);                               -- CS1, ENCLR, up
    e0 := at_or_after(m + 2, 3, 2) + 1;
    to_state(e0 + 3 * 7 + 1);
    k0 := n; clr(1) <= '1';
    to_state(k0 + 20);
    s := k0 + 7;                                      -- the S of the capture (cpu.md 6.4: 7 or 8 states [C: A20, A21],
                                                      -- the core's 7): UDC1 as it stood in state s - 1
    v := (s - 1 - e0) / 3;                            -- the counts from e0 + 3 to s - 1
    rdx(16#0C#, r, true);
    check(r = v, "CLR1's rise: CR10 = UDC1 as it stood 7 states behind = " & integer'image(r) & " (" &
          integer'image(v) & ")");
    expect_ev(2, s + 1, 0, "CLR1: CRF10 one state behind the capture [O]");
    rdx(16#1E#, r, true);
    check(r = (n - at_or_after(s, 3, 0)) / 3 - 1 or r = (n - at_or_after(s, 3, 0)) / 3,
          "ENCLR: UDC1 cleared at the count clock at or behind the capture, counting on = " & integer'image(r));
    clr(1) <= '0'; to_state(n + 10);
    -- the remover: a CLR pulse of two states is noise, three states pass ([M p.98]: three system clocks)
    clr_ev;
    to_state(n + 1); clr(1) <= '1'; to_state(n + 2); clr(1) <= '0'; to_state(n + 20);
    check(ec(2) = 0, "CLR1: a pulse of two states (two samples) is noise [M p.98]");
    to_state(n + 1); clr(1) <= '1'; to_state(n + 3); clr(1) <= '0'; to_state(n + 20);
    check(ec(2) = 1, "CLR1: a pulse of three states passes");
    wr(16#7A#, 16#00#);
    wr(16#74#, 16#00#);
    -- the capture unit: CPT1 takes FRC = TBC2 - 17 at UDC1's count clock (CT1 = 1, MOD1 = 1) [M p.122 - 124;
    -- cpu.md 6.4 [C: A22]]
    wr(16#64#, 16#90#);
    wr(16#7A#, 16#80#);
    to_state(n + 10);
    rdx(16#12#, r, true);
    k0 := at_or_after(m - 1, 3, 2);                   -- the last count edge's state (the S that ends it)
    s := k0;                                          -- CPT1 = TBC2 - 17 as it stood in the state the edge ends
    check(r = ((s + TB0) mod 2 ** 20) / 4 mod 65536 or r = ((s - 3 + TB0) mod 2 ** 20) / 4 mod 65536,
          "CPT1 = TBC2 - 17 at UDC1's count clock = " & integer'image(r));
    wr(16#7A#, 16#00#);
    rdx(16#12#, r, true); to_state(n + 12); rdx(16#12#, v, true);
    check(r = v, "CPT1: no capture while UDC1 stands (cpu.md 6.4 [C: A22])");
    wr(16#60#, 16#10#);                               -- CCLK = 1: TBC4 - 19
    wr(16#7A#, 16#80#); to_state(n + 10); rdx(16#12#, r, true);
    check(r = ((at_or_after(m - 1, 3, 2) + TB0) mod 2 ** 20) / 16 or
          r = ((at_or_after(m - 1, 3, 2) - 3 + TB0) mod 2 ** 20) / 16, "CCLK = 1: CPT1 = TBC4 - 19 = " &
          integer'image(r));
    wr(16#7A#, 16#00#);
    wr(16#64#, 16#00#);
    -- CPT written; OVF set by a write of 1 and cleared by 0 (cpu.md 6.4 [C: A23])
    wr(16#10#, 16#A55A#, '1'); rdx(16#10#, r, true);
    check(r = 16#A55A#, "CPT0 written (cpu.md 6.4 [C: A23])");
    wr(16#60#, 16#80#); rdx(16#60#, r);
    check(r = 16#80#, "FRCC: OVF set by a write of 1");
    wr(16#60#, 16#0F#); rdx(16#60#, r);
    check(r = 16#0F# and frcc_u = "1111", "FRCC: OVF cleared by a write of 0; the PWM bits to the PWM unit");
    -- ---- the functions known from the manual only (MANUAL_ONLY, cpu.md 7) ------------------------------------------
    if MO then
      -- mode 1: CTRL0 high counts down [M p.113]; I/E = 1: CI0's rising edges counted (ES0 = 0)
      wr(16#70#, 16#04#);                             -- CTRLM00 = 1: mode 1
      wr(16#1C#, 100, '1');
      ctrl(0) <= '1';
      wr(16#72#, 16#88#);                             -- CS0, I/E = 1
      for i in 1 to 5 loop
        to_state(n + 1); ci(0) <= '1'; to_state(n + 4); ci(0) <= '0'; to_state(n + 4);
      end loop;
      to_state(n + 6);
      rdx(16#1C#, r, true);
      check(r = 95, "mode 1, CTRL0 high, CI0's rises counted down: 100 - 5 = " & integer'image(r) & " [M p.113]");
      rdx(16#72#, r);
      check(r = 16#98#, "mode 1: U/D reads 1 while counting down [M p.102] = " & integer'image(r));
      -- mode 3: CTRL0 high at CI0's rise: up
      wr(16#70#, 16#0C#);                             -- CTRLM01 CTRLM00 = 11, ES0 = 0: mode 3
      for i in 1 to 3 loop
        to_state(n + 1); ci(0) <= '1'; to_state(n + 4); ci(0) <= '0'; to_state(n + 4);
      end loop;
      to_state(n + 6);
      rdx(16#1C#, r, true);
      check(r = 98, "mode 3, CTRL0 high at CI0's rises: up 95 + 3 = " & integer'image(r) & " [M p.116 - 117]");
      -- mode 4: one CI0 / CTRL0 cycle, CTRL0 leading: four counts
      wr(16#70#, 16#0D#);
      ctrl(0) <= '0'; ci(0) <= '0'; to_state(n + 8);
      rdx(16#1C#, v, true);
      to_state(n + 1); ci(0) <= '1'; to_state(n + 5); ctrl(0) <= '1'; to_state(n + 5); ci(0) <= '0';
      to_state(n + 5); ctrl(0) <= '0'; to_state(n + 8);
      rdx(16#1C#, r, true);
      check(r = v + 4 or r = v - 4, "mode 4: every edge of both pins, four counts per cycle [M p.117 - 118]: " &
            integer'image(v) & " -> " & integer'image(r));
      wr(16#72#, 16#00#);
      wr(16#70#, 16#00#);
      -- CPT0 on EXIF0's set (CT0 = 0)
      wr(16#64#, 16#01#);
      wr(16#48#, 16#00#);
      clr_ev;
      k0 := n; inte(0) <= '0'; to_state(k0 + 10); inte(0) <= '1';
      rdx(16#10#, r, true);
      check(r = ((k0 + 3 + TB0) mod 2 ** 20) / 4 mod 65536, "CPT0 at EXIF0's set (CT0 = 0, MANUAL_ONLY) [M p.124] = "
            & integer'image(r));
      wr(16#64#, 16#00#);
    else
      wr(16#70#, 16#04#);
      wr(16#1C#, 100, '1');
      ctrl(0) <= '1';
      wr(16#72#, 16#80#);
      e0 := at_or_after(m + 2, 3, 2) + 1;
      to_state(e0 + 3 * 5 + 1);
      rdx(16#1C#, r, true);
      check(r >= 105, "mode 1 off (cpu.md 7): CTRL0 ignored, the counter counts up = " & integer'image(r));
      wr(16#72#, 16#00#);
      wr(16#70#, 16#00#);
      ctrl(0) <= '0';
    end if;

    for t in 0 to 2 loop
      case t is when 0 => b := 9; when 1 => b := 12; when others => b := 15; end case;
      wr(16#46#, t);
      clr_ev;
      k0 := at_or_after(n + 1, 2 ** (b + 1), (2 ** 20 - TB0) mod 2 ** (b + 1));   -- the S at which TBCb falls
      to_state(k0 + 2 ** (b + 1) + 4);
      expect_ev(10, k0 + 1, 0, "TBM = " & integer'image(t) & ": TBF one state behind TBC" & integer'image(b) &
                "'s fall [M p.174; cpu.md 6.1]");
      expect_ev(10, k0 + 2 ** (b + 1) + 1, 1, "TBM = " & integer'image(t) & ": the next one 2^" &
                integer'image(b + 1) & " states later");
    end loop;
    wr(16#46#, 0);
    write(l, "tb_timers: " & integer'image(nok) & " / " & integer'image(nok + nbad) & " checks pass");
    writeline(fl, l);
    done <= true;
    wait;
  end process;
end architecture;
