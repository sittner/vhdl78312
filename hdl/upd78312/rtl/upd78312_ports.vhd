-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312's ports P0 - P3 and the real-time output port (hdl/upd78312/README.md 10; [M] = the user's manual, PDF
-- pages): one port bit is Figure 4-1 [M p.80]: an output latch (written whatever the mode), the mode bit PMxn (0: the
-- output buffer on), the pin's input buffer, and a read multiplexer: an output bit reads its latch, an input bit its
-- pin [M p.81 - 82, Table 4-2 p.90]. Ports 2 and 3 have the control mode (PMC2, PMC3 [M p.88 - 89]): the pin is the
-- block's signal whatever PM is; a read gives the pin with PM = 1 and the internal signal with PM = 0, but P25 / P27
-- (RxD, /CTS) give the latch [M p.91 - 92, Tables 4-3, 4-4; cpu.md 6.6]. P20 - P23 and P30 - P33 are inputs only
-- (no latch: a write is invalid), their PM / PMC bits read 1 [M p.85 - 86, p.88 - 89; cpu.md 6.6]. The
-- real-time output port (4.3.5 [M p.140 - 145]) is P0's latch loaded from the buffers P0L / P0H at a timer flag's set
-- signal (TMF0 / TMF1, Table 4-14; cpu.md 6.6), so it is built here, with the timer unit's two set pulses as inputs.
--   Every register loads at S. A read takes the pins (or the internal control signals) as the register `smp` holds
--   them: sampled at every S, so a read in a cycle's data state (its last state) sees the value at the end of the
--   cycle's state 1 (cpu.md 6.1: "A port read takes the pin or the internal signal in state 1 of its cycle").
--   SFRs [M p.72 - 73]: P0 - P3 FF00H - FF03H; PM0 - PM3 FF20H - FF23H (reset FFH); PMC2 FF32H, PMC3 FF33H (reset
--   0FH); RTPC FF38H (reset 08H); P0L FF3AH, P0H FF3BH (kept through /RESET [M p.140]). The output latches are
--   undefined after /RESET [M p.80]: here not reset (00H after power-on).
--   Known from the manual only (generic MANUAL_ONLY; cpu.md 7): the real-time port's software trigger (a write of 1
--   into RTPC's TRG, Table 4-14). Off: a write of RTPC transfers nothing (cpu.md 6.6).
--   Not here: P4, P5, PM5 and MM's memory modes (the bus unit's), INTM and the edge detectors of INTE0 - 2 (the
--   external interrupt block, [M 4.7]), the count unit's pin functions (it takes the pins of P30 - P33, P36, P37).
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_periph_pkg.all;

entity upd78312_ports is
  generic (MANUAL_ONLY : boolean := false);
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;
    state_ce : in  std_logic;
    -- the SFR port (README 1.4)
    p_a      : in  unsigned(7 downto 0);
    p_wd     : in  unsigned(15 downto 0);
    p_we     : in  std_logic;
    p_wide   : in  std_logic;
    rd       : out unsigned(15 downto 0);         -- FFH in a byte this unit does not hold
    -- the pins: in (the level at the pin), out, oe (the output buffer on)
    p0_in, p1_in, p2_in, p3_in     : in  std_logic_vector(7 downto 0);
    p0_out, p1_out, p2_out, p3_out : out std_logic_vector(7 downto 0);
    p0_oe, p1_oe, p2_oe, p3_oe     : out std_logic_vector(7 downto 0);
    -- the control signals of P24 - P27 (the serial interface) and P34 - P37 (PWM0, PWM1, TO0, TO1)
    txd, sck, rclk, rclk_oe : in  std_logic;
    rxd, cts : out std_logic;                     -- to the serial interface ('1' in port mode)
    p3_ctl   : in  std_logic_vector(7 downto 4);
    -- the real-time output port's triggers: the set signals of TMF0 / TMF1 (one state, the timer unit's)
    tmf0, tmf1 : in std_logic
  );
end entity;

architecture rtl of upd78312_ports is
  subtype u8 is unsigned(7 downto 0);
  signal l0, l1 : u8 := (others => '0');                         -- output latches P0, P1
  signal l2, l3 : unsigned(7 downto 4) := (others => '0');       -- P24 - P27, P34 - P37 (no latch for bits 3 - 0)
  signal pm0, pm1 : u8 := (others => '1');
  signal pm2, pm3 : unsigned(7 downto 4) := (others => '1');
  signal pmc2, pmc3 : unsigned(7 downto 4) := (others => '0');
  signal rtpc : unsigned(3 downto 0) := "1000";                 -- BYTE 3, TRG 2, P0HM 1, P0LM 0 [M p.142]
  signal bl, bh : unsigned(3 downto 0) := (others => '0');       -- the buffers P0L, P0H
  signal s0, s1, s2, s3 : u8 := (others => '1');                 -- the read path's samples (S)
  signal c2, c3 : std_logic_vector(7 downto 4);                  -- the internal control outputs of P2, P3
  signal r0, r1, r2, r3 : u8;                                    -- what a read of Pn gives
  signal trl, trh : std_logic;                                   -- the real-time transfer of P0L / P0H

  function b2l(x : boolean) return std_logic is
  begin
    if x then return '1'; else return '0'; end if;
  end function;
  function u(v : std_logic_vector) return unsigned is
  begin
    return unsigned(v);
  end function;
begin
  c2 <= rclk & sck & '1' & txd;                                  -- P27 /CTS (receive clock out), P26 /SCK, P24 TxD
  c3 <= p3_ctl;
  rxd <= p2_in(5) when pmc2(5) = '1' else '1';                   -- RxD / /CTS only in control mode [M p.149] [O]
  cts <= p2_in(7) when pmc2(7) = '1' else '1';
  -- the pins [M p.80 - 92]
  p0_out <= std_logic_vector(l0);
  p0_oe <= std_logic_vector(not pm0);
  p1_out <= std_logic_vector(l1);
  p1_oe <= std_logic_vector(not pm1);
  pins2 : for i in 4 to 7 generate
    p2_out(i) <= c2(i) when pmc2(i) = '1' and i /= 5 else l2(i);
    p2_oe(i) <= not pm2(i) when pmc2(i) = '0' else
                '1' when i = 4 or i = 6 else                       -- TxD, /SCK: output buffer on [M p.88]
                rclk_oe when i = 7 else '0';                       -- /CTS out with the internal receive clock; RxD in
    p3_out(i) <= c3(i) when pmc3(i) = '1' else l3(i);
    p3_oe(i) <= not pm3(i) when pmc3(i) = '0' else '1';          -- PWM0 / 1, TO0 / 1: output buffer on [M p.89]
  end generate;
  p2_out(3 downto 0) <= (others => '1');
  p2_oe(3 downto 0) <= (others => '0');
  p3_out(3 downto 0) <= (others => '1');
  p3_oe(3 downto 0) <= (others => '0');

  -- the read multiplexer per bit (Tables 4-2 - 4-4, 4-13): an output bit its latch, an input bit the sample; a
  -- real-time nibble of P0 its latch; a control bit with PM = 0 the internal signal (sampled), P25 / P27 the latch
  rmux : process (all)
  begin
    for i in 0 to 7 loop
      if pm0(i) = '0' or (i < 4 and rtpc(0) = '1') or (i >= 4 and rtpc(1) = '1') then r0(i) <= l0(i);
      else r0(i) <= s0(i); end if;
      if pm1(i) = '0' then r1(i) <= l1(i); else r1(i) <= s1(i); end if;
    end loop;
    r2(3 downto 0) <= s2(3 downto 0);
    r3(3 downto 0) <= s3(3 downto 0);
    for i in 4 to 7 loop
      if pm2(i) = '0' and (pmc2(i) = '0' or i = 5 or i = 7) then r2(i) <= l2(i); else r2(i) <= s2(i); end if;
      if pm3(i) = '0' and pmc3(i) = '0' then r3(i) <= l3(i); else r3(i) <= s3(i); end if;
    end loop;
  end process;

  -- the real-time transfer (Table 4-14 [M p.145]; cpu.md 6.6): P0L at TMF0 (BYTE = 0) or TMF1 (BYTE = 1), P0H at
  -- TMF1, with TRG = 0; with TRG = 1 a write of 1 into TRG (MANUAL_ONLY); each nibble only in real-time mode
  trl <= rtpc(0) and ((not rtpc(2) and ((tmf0 and not rtpc(3)) or (tmf1 and rtpc(3)))) or
                      (b2l(MANUAL_ONLY and sfr_wr(p_a, p_wide, p_we, 16#38#)) and sfr_wb(p_a, p_wd, 16#38#)(2)));
  trh <= rtpc(1) and ((not rtpc(2) and tmf1) or
                      (b2l(MANUAL_ONLY and sfr_wr(p_a, p_wide, p_we, 16#38#)) and sfr_wb(p_a, p_wd, 16#38#)(2)));

  s_p : process (clk)
    variable b : u8;
  begin
    if rising_edge(clk) then
      if state_ce = '1' and rst = '1' then                   -- /RESET (the core's, an S register), at S
        pm0 <= (others => '1'); pm1 <= (others => '1'); pm2 <= (others => '1'); pm3 <= (others => '1');
        pmc2 <= (others => '0'); pmc3 <= (others => '0'); rtpc <= "1000";
      elsif state_ce = '1' then                              -- every register at S
        -- the samples: the pin, or the internal signal of a control output bit with PM = 0 (P24, P26, P34 - P37)
        s0 <= u(p0_in);
        s1 <= u(p1_in);
        for i in 0 to 7 loop
          s2(i) <= p2_in(i);
          s3(i) <= p3_in(i);
          if i >= 4 and pmc2(i) = '1' and pm2(i) = '0' and (i = 4 or i = 6) then s2(i) <= c2(i); end if;
          if i >= 4 and pmc3(i) = '1' and pm3(i) = '0' then s3(i) <= c3(i); end if;
        end loop;
        -- P0: a write reaches the latch of the nibbles in port mode (Table 4-13); the real-time transfer
        if sfr_wr(p_a, p_wide, p_we, 16#00#) then
          b := sfr_wb(p_a, p_wd, 16#00#);
          if rtpc(0) = '0' then l0(3 downto 0) <= b(3 downto 0); end if;
          if rtpc(1) = '0' then l0(7 downto 4) <= b(7 downto 4); end if;
        end if;
        if trl = '1' then l0(3 downto 0) <= bl; end if;
        if trh = '1' then l0(7 downto 4) <= bh; end if;
        if sfr_wr(p_a, p_wide, p_we, 16#01#) then l1 <= sfr_wb(p_a, p_wd, 16#01#); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#02#) then b := sfr_wb(p_a, p_wd, 16#02#); l2 <= b(7 downto 4); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#03#) then b := sfr_wb(p_a, p_wd, 16#03#); l3 <= b(7 downto 4); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#20#) then pm0 <= sfr_wb(p_a, p_wd, 16#20#); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#21#) then pm1 <= sfr_wb(p_a, p_wd, 16#21#); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#22#) then b := sfr_wb(p_a, p_wd, 16#22#); pm2 <= b(7 downto 4); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#23#) then b := sfr_wb(p_a, p_wd, 16#23#); pm3 <= b(7 downto 4); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#32#) then b := sfr_wb(p_a, p_wd, 16#32#); pmc2 <= b(7 downto 4); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#33#) then b := sfr_wb(p_a, p_wd, 16#33#); pmc3 <= b(7 downto 4); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#38#) then b := sfr_wb(p_a, p_wd, 16#38#); rtpc <= b(3 downto 0); end if;
      end if;
      -- the buffers (not reset [M p.140]); 8-bit real-time mode: a write of either writes both (Table 4-13 NOTE)
      if state_ce = '1' then
        if sfr_wr(p_a, p_wide, p_we, 16#3A#) then
          b := sfr_wb(p_a, p_wd, 16#3A#);
          bl <= b(3 downto 0);
          if rtpc = "1011" or rtpc = "1111" then bh <= b(7 downto 4); end if;
        end if;
        if sfr_wr(p_a, p_wide, p_we, 16#3B#) then
          b := sfr_wb(p_a, p_wd, 16#3B#);
          bh <= b(7 downto 4);
          if rtpc = "1011" or rtpc = "1111" then bl <= b(3 downto 0); end if;
        end if;
      end if;
    end if;
  end process;

  rdp : process (all)
    function byte(a : u8; r0v, r1v, r2v, r3v : u8; pm0v, pm1v : u8; pm2v, pm3v, pmc2v, pmc3v, rt, blv, bhv : unsigned)
      return u8 is
    begin
      case to_integer(a) is
        when 16#00# => return r0v;
        when 16#01# => return r1v;
        when 16#02# => return r2v;
        when 16#03# => return r3v;
        when 16#20# => return pm0v;
        when 16#21# => return pm1v;
        when 16#22# => return pm2v & "1111";            -- the low nibble reads 1 [M p.86; cpu.md 6.6]
        when 16#23# => return pm3v & "1111";
        when 16#32# => return pmc2v & "1111";           -- [M p.88]
        when 16#33# => return pmc3v & "1111";           -- [M p.89]
        when 16#38# => return "0000" & rt;              -- bits 7 - 4 are 0 [M p.142]
        when 16#3A# | 16#3B# => return bhv & blv;       -- the pair from either address (Table 4-13; cpu.md 6.6)
        when others => return x"FF";
      end case;
    end function;
  begin
    rd <= byte(p_a + 1, r0, r1, r2, r3, pm0, pm1, pm2, pm3, pmc2, pmc3, rtpc, bl, bh) &
          byte(p_a, r0, r1, r2, r3, pm0, pm1, pm2, pm3, pmc2, pmc3, rtpc, bl, bh);
  end process;
end architecture;
