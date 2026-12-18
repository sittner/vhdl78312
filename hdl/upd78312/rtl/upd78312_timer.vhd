-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312's timer unit (hdl/upd78312/README.md 14; [M] = the user's manual, PDF pages): 4.3.4 [M p.129 - 139],
-- Figure 4-37 [M p.129], with the rules measured on the chip (cpu.md 6.3).
--   Registers [M p.76, p.131 - 132]: TMC0 FF80H (TS0 7, TCLK0 6, MS0 5, MCLK0 4, ENTO0 3, ALV 2, TRG 1, MOD 0), TMC1
--   FF82H (TS1 7, TCLK1 6, ENTO1 3, ALV 2; bits 5, 4, 1, 0 read 0), reset 00H; TM0 FF88H, MD0 FF8AH, TM1 FF8CH, MD1
--   FF8EH (16 bits, bytes or words; undefined after /RESET [M p.134]: here not reset).
--   The clocks (cpu.md 2.4): fCLK / 6 = the chain's 6-state edges (`e6`: the S that ends a state with e6 = 1); fCLK / 12
--   = every second of them (the divider `d12`, cleared by /RESET [O]); fCLK / 128 = TBC6's fall (cpu.md 6.2). TMn
--   counts on TCLKn (interval: fCLK / 6 or / 128; one-shot: TM0 fCLK / 12 or / 128) [M p.131 - 132].
--   The bus side (cpu.md 3.1.2 rule 6, 6.1): a cycle to TMCn ends on a 6-state edge from its state 2 on, to TMn / MDn
--   from its state 4 on (upd78312_biu's rule); the unit holds the write the core stores at the S that ends the cycle's
--   state 1 (README 1.4) and takes it on the edge the cycle ends on, before that edge's count [C: check-machine time;
--   check-periph-parts A9, A14]; a read gives the registers of the cycle's last state.
--   Interval mode [M p.133 - 134; cpu.md 6.3]: TS = 1 written (or, timer 0 with TRG = 1, EXIF2's set pulse: INTE2's
--   valid edge [M p.133]) is a start request served at the next count clock (the TS write's own edge with fCLK / 6):
--   TM is preset from MD, or, holding 0000H, borrows at once (NOTE 2 [M p.134]; A8, A10); TS written 1 again restarts
--   (NOTE 1). Then one count per clock; the borrow out of 0000H reloads MD and raises the flag (period MD + 1 clocks):
--   TMF0 from TM0, TMF1 and TMF2 from TM1 (Figure 4-41 (a) [M p.137]). TS = 0 stops, TM keeps its value. A write of TM
--   reaches the counter also while it counts and is counted at the edge that takes it (A9); MD is a register read at
--   the reload.
--   One-shot mode (TMC0's MOD = 1, timer 0 only [M p.135 - 136]; cpu.md 6.3 [C: A11 - A14]): TM0 and MD0 are two down
--   counters, TM0 on TCLK0, MD0 on MCLK0 (each fCLK / 12 or / 128); a write while a counter stands loads it (the
--   bytes written) and starts it (TS0 / MS0 set by hardware), a write while it runs is ignored; it stops at the borrow
--   out of 0000H (N + 1 clocks), clears its run bit, keeps 0000H and raises TMF0 (TM0) / TMF1 (MD0); TM1 stays an
--   interval timer with TMF2 (Figure 4-41 (b)). TMC0's TS0 / MS0 read the run bits; a TMC0 write does not set them.
--   The flags: the set pulse (`tmf`, one state) one state behind the borrow's edge (`tmf_r` marks the edge's state,
--   `tmf_q` is the pulse: "the flag is set one state behind the borrow's edge" [C: check-machine irq, q34]; the
--   controller has it in its register at the pulse's S, README 16 [C: check-periph-parts B12]); it also strobes the
--   real-time output port (TMF0, TMF1 [M p.145]).
--   TO0 / TO1 (P36 / P37 in control mode) [M p.134; cpu.md 6.3 [C: A15, for TO1]]: TO = Q XOR NOT ALV; Q toggles with
--   the flag's set pulse (TMF0 for TO0, TMF2 for TO1) while ENTO = 1 (at the borrow's edge) and is cleared while
--   ENTO = 0.
--   Known from the manual only (generic MANUAL_ONLY; cpu.md 7): TO0 (off: Q0 never toggles, TO0 = NOT ALV).
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_periph_pkg.all;

entity upd78312_timer is
  generic (MANUAL_ONLY : boolean := false);
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;
    state_ce : in  std_logic;
    e6       : in  std_logic;                     -- the chain's 6-state edge at the end of this state
    tbc      : in  unsigned(6 downto 0);          -- TBC0 - 6 (TBC6's fall: fCLK / 128)
    p_a      : in  unsigned(7 downto 0);
    p_wd     : in  unsigned(15 downto 0);
    p_we     : in  std_logic;
    p_wide   : in  std_logic;
    rd       : out unsigned(15 downto 0);
    exif2    : in  std_logic;                     -- EXIF2's set pulse (TRG)
    tmf      : out std_logic_vector(2 downto 0);  -- TMF0 - 2's set pulses (one state)
    to0, to1 : out std_logic
  );
end entity;

architecture rtl of upd78312_timer is
  subtype u16 is unsigned(15 downto 0);
  signal tmc0, tmc1 : unsigned(7 downto 0) := (others => '0');   -- as written (TS0 / MS0 of TMC0: see run0 / ms0)
  signal tm0, md0, tm1, md1 : u16 := (others => '0');
  signal run0, run1, ms0 : std_logic := '0';                      -- TM0 / TM1 counting; MD0 counting (one-shot)
  signal srq0, srq1 : std_logic := '0';                           -- a start request waiting for the count clock
  signal q0, q1 : std_logic := '0';                               -- the output flip-flops
  signal tmf_r, tmf_q : std_logic_vector(2 downto 0) := (others => '0');   -- the borrow's edge, the set pulse
  signal d12 : std_logic := '0';
  -- the write the core stored (README 1.4), waiting for the edge its cycle ends on
  signal wp : std_logic := '0';
  signal wa : unsigned(7 downto 0) := (others => '0');
  signal wd : u16 := (others => '0');
  signal ww : std_logic := '0';
  signal wst : unsigned(3 downto 0) := (others => '0');           -- the cycle's state in hand (2 behind p_we's)

  function own(a : unsigned(7 downto 0)) return boolean is
  begin
    return a(7 downto 2) = "100000" or a(7 downto 3) = "10001";     -- upd78312_biu's unit_of: 2 and 3
  end function;
  function umin(a : unsigned(7 downto 0)) return natural is
  begin
    if a(7 downto 3) = "10001" then return 4; else return 2; end if;  -- TMn / MDn from state 4, TMCn from state 2
  end function;
  -- a byte or a word written into a 16-bit register at address adr (even) by the stored write
  function wr16(old : u16; a : unsigned(7 downto 0); d : u16; w : std_logic; adr : natural) return u16 is
    variable r : u16 := old;
  begin
    if sfr_wr(a, w, '1', adr) then r(7 downto 0) := sfr_wb(a, d, adr); end if;
    if sfr_wr(a, w, '1', adr + 1) then r(15 downto 8) := sfr_wb(a, d, adr + 1); end if;
    return r;
  end function;
  function hit16(a : unsigned(7 downto 0); w : std_logic; adr : natural) return boolean is
  begin
    return sfr_wr(a, w, '1', adr) or sfr_wr(a, w, '1', adr + 1);
  end function;
begin
  process (clk)
    variable c6, c12, c128, ck0, ck1, ckm, take : boolean;
    variable t0c, t1c : unsigned(7 downto 0);
    variable tm0v, md0v, tm1v, md1v : u16;
    variable r0, r1, m0, s0, s1 : std_logic;
    variable f : std_logic_vector(2 downto 0);
    variable b : unsigned(7 downto 0);
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        c6 := e6 = '1';
        c12 := c6 and d12 = '1';
        c128 := tbc = "1111111";
        if c6 then d12 <= not d12; end if;
        t0c := tmc0; t1c := tmc1; tm0v := tm0; md0v := md0; tm1v := tm1; md1v := md1;
        r0 := run0; r1 := run1; m0 := ms0; s0 := srq0; s1 := srq1;
        f := "000";
        -- the stored write, taken on the edge its cycle ends on (before that edge's count)
        take := wp = '1' and c6 and wst >= umin(wa);
        if wp = '1' then wst <= wst + 1; end if;
        if take then
          wp <= '0';
          if sfr_wr(wa, ww, '1', 16#80#) then
            b := sfr_wb(wa, wd, 16#80#);
            if b(0) = '1' then                                  -- one-shot: TS0 / MS0 are the counters' (the header)
              t0c := b;
            else
              t0c := b;
              if b(7) = '1' then s0 := '1'; else r0 := '0'; s0 := '0'; end if;
            end if;
          end if;
          if sfr_wr(wa, ww, '1', 16#82#) then
            b := sfr_wb(wa, wd, 16#82#);
            t1c := b and x"CC";
            if b(7) = '1' then s1 := '1'; else r1 := '0'; s1 := '0'; end if;
          end if;
          if t0c(0) = '1' then                                  -- one-shot: a write while the counter stands
            if hit16(wa, ww, 16#88#) and r0 = '0' then tm0v := wr16(tm0v, wa, wd, ww, 16#88#); r0 := '1'; end if;
            if hit16(wa, ww, 16#8A#) and m0 = '0' then md0v := wr16(md0v, wa, wd, ww, 16#8A#); m0 := '1'; end if;
          else
            tm0v := wr16(tm0v, wa, wd, ww, 16#88#);
            md0v := wr16(md0v, wa, wd, ww, 16#8A#);
          end if;
          tm1v := wr16(tm1v, wa, wd, ww, 16#8C#);
          md1v := wr16(md1v, wa, wd, ww, 16#8E#);
        end if;
        -- TRG: INTE2's valid edge starts timer 0 in interval mode [M p.133]
        if exif2 = '1' and t0c(1) = '1' and t0c(0) = '0' then s0 := '1'; end if;
        -- the count clocks
        if t0c(6) = '1' then ck0 := c128; elsif t0c(0) = '1' then ck0 := c12; else ck0 := c6; end if;
        if t0c(4) = '1' then ckm := c128; else ckm := c12; end if;
        if t1c(6) = '1' then ck1 := c128; else ck1 := c6; end if;
        -- timer 0
        if t0c(0) = '0' then
          m0 := '0';
          if ck0 then
            if s0 = '1' then                                    -- the start: preset, or the borrow with 0000H
              s0 := '0'; r0 := '1';
              if tm0v = 0 then f(0) := '1'; end if;
              tm0v := md0v;
            elsif r0 = '1' then
              if tm0v = 0 then f(0) := '1'; tm0v := md0v; else tm0v := tm0v - 1; end if;
            end if;
          end if;
        else
          s0 := '0';
          if ck0 and r0 = '1' then
            if tm0v = 0 then f(0) := '1'; r0 := '0'; else tm0v := tm0v - 1; end if;
          end if;
          if ckm and m0 = '1' then
            if md0v = 0 then f(1) := '1'; m0 := '0'; else md0v := md0v - 1; end if;
          end if;
        end if;
        -- timer 1 (always interval)
        if ck1 then
          if s1 = '1' then
            s1 := '0'; r1 := '1';
            if tm1v = 0 then f(2) := '1'; if t0c(0) = '0' then f(1) := '1'; end if; end if;
            tm1v := md1v;
          elsif r1 = '1' then
            if tm1v = 0 then
              f(2) := '1'; if t0c(0) = '0' then f(1) := '1'; end if;
              tm1v := md1v;
            else
              tm1v := tm1v - 1;
            end if;
          end if;
        end if;
        -- the outputs: Q toggles at the flag's set (the borrow's edge) while ENTO = 1, cleared while ENTO = 0
        if t0c(3) = '0' then q0 <= '0'; elsif f(0) = '1' and MANUAL_ONLY then q0 <= not q0; end if;
        if t1c(3) = '0' then q1 <= '0'; elsif f(2) = '1' then q1 <= not q1; end if;
        tmc0 <= t0c; tmc1 <= t1c; tm0 <= tm0v; md0 <= md0v; tm1 <= tm1v; md1 <= md1v;
        run0 <= r0; run1 <= r1; ms0 <= m0; srq0 <= s0; srq1 <= s1;
        tmf_r <= f;
        tmf_q <= tmf_r;
        -- the core's write (README 1.4: stored at the S that ends p_we's state)
        if p_we = '1' and own(p_a) then
          wp <= '1'; wa <= p_a; wd <= p_wd; ww <= p_wide; wst <= "0010";
        end if;
        if rst = '1' then
          tmc0 <= (others => '0'); tmc1 <= (others => '0'); run0 <= '0'; run1 <= '0'; ms0 <= '0'; srq0 <= '0';
          srq1 <= '0'; q0 <= '0'; q1 <= '0'; tmf_r <= "000"; tmf_q <= "000"; d12 <= '0'; wp <= '0';
        end if;
      end if;
    end if;
  end process;

  tmf <= tmf_q;
  to0 <= q0 xor not tmc0(2);
  to1 <= q1 xor not tmc1(2);

  rdp : process (all)
    function byte(a : unsigned(7 downto 0); c0, c1 : unsigned(7 downto 0); t0, d0, t1, d1 : u16) return unsigned is
    begin
      case to_integer(a) is
        when 16#80# => return c0;
        when 16#82# => return c1;
        when 16#88# => return t0(7 downto 0);
        when 16#89# => return t0(15 downto 8);
        when 16#8A# => return d0(7 downto 0);
        when 16#8B# => return d0(15 downto 8);
        when 16#8C# => return t1(7 downto 0);
        when 16#8D# => return t1(15 downto 8);
        when 16#8E# => return d1(7 downto 0);
        when 16#8F# => return d1(15 downto 8);
        when others => return x"FF";
      end case;
    end function;
    variable c0, c1 : unsigned(7 downto 0);
  begin
    -- TS reads the run bit (with a start waiting: 1); TMC0 bit 5 reads MS0 (the MD0 counter running) [M p.131]
    c0 := (run0 or srq0) & tmc0(6) & ms0 & tmc0(4 downto 0);
    c1 := (run1 or srq1) & tmc1(6 downto 0);
    rd <= byte(p_a + 1, c0, c1, tm0, md0, tm1, md1) & byte(p_a, c0, c1, tm0, md0, tm1, md1);
  end process;
end architecture;
