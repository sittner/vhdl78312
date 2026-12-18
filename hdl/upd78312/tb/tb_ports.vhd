-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The ports P0 - P3 and the real-time output port alone (hdl/upd78312/README.md 10.4): self-checking against the
-- manual's tables, each check named with its page. One state = two clocks (H, then S); the SFR port as the core
-- drives it (README 1.4; as tb_serial). MO = the generic MANUAL_ONLY (the real-time port's TRG write).
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;

entity tb_ports is
  generic (MO : boolean := false; LOG : string := "ports.log");
end entity;

architecture sim of tb_ports is
  signal clk : std_logic := '0';
  signal ph : std_logic := '0';
  signal s_ce, h_ce : std_logic;
  signal rst : std_logic := '1';
  signal e : natural := 0;
  signal p_a : unsigned(7 downto 0) := x"00";
  signal p_wd : unsigned(15 downto 0) := x"0000";
  signal p_we, p_wide : std_logic := '0';
  signal rd : unsigned(15 downto 0);
  type v8 is array (0 to 3) of std_logic_vector(7 downto 0);
  signal pin_in : v8 := (others => x"00");
  signal pout, poe : v8;
  signal txd, sck, rclk, rclk_oe, rxd, cts, tmf0, tmf1 : std_logic := '0';
  signal p3_ctl : std_logic_vector(7 downto 4) := "0000";
  signal done : boolean := false;
begin
  clk <= not clk after 5 ns when not done;
  s_ce <= ph;
  h_ce <= not ph;
  cp : process (clk)
  begin
    if rising_edge(clk) then
      ph <= not ph;
      if s_ce = '1' then e <= e + 1; end if;
    end if;
  end process;

  dut : entity work.upd78312_ports
    generic map (MANUAL_ONLY => MO)
    port map (clk => clk, rst => rst, state_ce => s_ce, p_a => p_a, p_wd => p_wd, p_we => p_we, p_wide => p_wide,
              rd => rd, p0_in => pin_in(0), p1_in => pin_in(1), p2_in => pin_in(2), p3_in => pin_in(3),
              p0_out => pout(0), p1_out => pout(1), p2_out => pout(2), p3_out => pout(3), p0_oe => poe(0),
              p1_oe => poe(1), p2_oe => poe(2), p3_oe => poe(3), txd => txd, sck => sck, rclk => rclk,
              rclk_oe => rclk_oe, rxd => rxd, cts => cts, p3_ctl => p3_ctl, tmf0 => tmf0, tmf1 => tmf1);

  -- the phase monitor (tools/phasemon.py gen --tb tb_ports): its log beside LOG
  phm : entity work.tb_ports_phasemon generic map (LOG => LOG & ".phases") port map (clk => clk, fin => done);

  main : process
    file fl : text open write_mode is LOG;
    variable l : line;
    variable nok, nall : natural := 0;
    variable v : unsigned(7 downto 0);
    variable ok : boolean;
    procedure chk(c : boolean; nm : string) is
    begin
      nall := nall + 1;
      if c then nok := nok + 1; write(l, string'("ok   ") & nm); else write(l, string'("FAIL ") & nm); end if;
      writeline(fl, l);
    end procedure;
    procedure next_s is
    begin
      wait until rising_edge(clk) and s_ce = '1';
      wait for 1 ns;
    end procedure;
    procedure states(n : natural) is
    begin
      for i in 1 to n loop next_s; end loop;
    end procedure;
    procedure wr(a : natural; d : natural; wide : std_logic := '0') is
    begin
      next_s;
      p_a <= to_unsigned(a, 8); p_wd <= to_unsigned(d, 16); p_we <= '1'; p_wide <= wide;
      next_s;
      p_we <= '0'; p_wide <= '0';
    end procedure;
    -- a read: the data state is the state behind this call's first S; its byte is taken at that state's H
    procedure rdb(a : natural; d : out unsigned(7 downto 0)) is
    begin
      next_s;
      p_a <= to_unsigned(a, 8);
      wait until rising_edge(clk) and s_ce = '0';
      d := rd(7 downto 0);
      next_s;
    end procedure;
    function hx(x : natural) return string is
      constant h : string(1 to 16) := "0123456789ABCDEF";
    begin
      return h(x / 16 + 1) & h(x mod 16 + 1) & "H";
    end function;
  begin
    states(4);
    rst <= '0';
    next_s;
    -- reset [M p.73, p.80, p.85]: PM0 - PM3 FFH, PMC2 / PMC3 0FH, RTPC 08H; every pin high impedance
    rdb(16#20#, v); chk(v = x"FF", "reset: PM0 = FFH [M p.73, p.86]");
    rdb(16#21#, v); chk(v = x"FF", "reset: PM1 = FFH");
    rdb(16#22#, v); chk(v = x"FF", "reset: PM2 = FFH");
    rdb(16#23#, v); chk(v = x"FF", "reset: PM3 = FFH");
    rdb(16#32#, v); chk(v = x"0F", "reset: PMC2 = 0FH [M p.73, p.88]");
    rdb(16#33#, v); chk(v = x"0F", "reset: PMC3 = 0FH [M p.89]");
    rdb(16#38#, v); chk(v = x"08", "reset: RTPC = 08H [M p.73, p.142]");
    chk(poe(0) = x"00" and poe(1) = x"00" and poe(2) = x"00" and poe(3) = x"00",
        "reset: every port pin high impedance [M p.80, p.90]");
    rdb(16#10#, v); chk(v = x"FF", "an address without a register reads FFH (cpu.md 8 item 25)");
    ----------------------------------------------------------------------------------------------------------------
    -- ports 0 and 1, every bit and both modes (Table 4-2 [M p.90]; Figure 4-1 [M p.80])
    for p in 0 to 1 loop
      pin_in(p) <= x"5A";
      wr(16#20# + p, 16#FF#);
      wr(p, 16#C3#);                                      -- input mode: the latch only [M p.81 (2)]
      rdb(p, v);
      chk(v = x"5A" and poe(p) = x"00", "P" & integer'image(p) & " input mode: a read gives the pins, a write reaches no pin [M p.81 - 82]");
      wr(16#20# + p, 16#0F#);                             -- bits 7 - 4 output: the latch appears at once [M p.90]
      rdb(p, v);
      chk(poe(p) = x"F0" and pout(p)(7 downto 4) = x"C" and v = x"CA",
          "P" & integer'image(p) & " PM = 0FH: bits 7 - 4 drive the latch written before, read the latch; bits 3 - 0 the pins [M p.81, p.90]");
      pin_in(p) <= x"00";
      wr(16#20# + p, 16#00#);
      rdb(p, v);
      chk(v = x"C3" and poe(p) = x"FF" and pout(p) = x"C3", "P" & integer'image(p) & " output mode: the latch, not the pins [Table 4-2]");
      for b in 0 to 7 loop
        wr(16#20# + p, 16#FF# - 2 ** b);
        wr(p, 2 ** b);
        pin_in(p) <= x"00";
        rdb(p, v);
        chk(v = to_unsigned(2 ** b, 8) and poe(p) = std_logic_vector(to_unsigned(2 ** b, 8)) and pout(p)(b) = '1',
            "P" & integer'image(p) & "." & integer'image(b) & ": the one output bit reads its latch, the others their pins");
      end loop;
      wr(16#20# + p, 16#FF#);
    end loop;
    ----------------------------------------------------------------------------------------------------------------
    -- a read takes the pins at the S that ends the cycle's state 1 (cpu.md 6.1 [C: B1]): here the S in front of the
    -- data state; a change in the data state itself is not seen
    pin_in(1) <= x"11";
    states(2);
    next_s;
    p_a <= x"01";
    pin_in(1) <= x"22";                                   -- during the data state (after the S that ended state 1)
    wait until rising_edge(clk) and s_ce = '0';
    v := rd(7 downto 0);
    chk(v = x"11", "a pin change in the read's data state is not seen: the sample of the S before (cpu.md 6.1)");
    next_s;
    ----------------------------------------------------------------------------------------------------------------
    -- port 2 [M p.85 - 88, Table 4-3 p.91]: P20 - P23 inputs only, PM2 / PMC2's low nibble reads 1
    pin_in(2) <= x"A5";
    wr(16#22#, 16#00#);
    wr(16#32#, 16#00#);
    rdb(16#22#, v); chk(v = x"0F", "PM2's bits 3 - 0 stay 1 [M p.86]");
    rdb(16#32#, v); chk(v = x"0F", "PMC2's bits 3 - 0 stay 1 [M p.88]");
    wr(2, 16#5A#);
    rdb(2, v);
    chk(v(3 downto 0) = x"5" and poe(2)(3 downto 0) = x"0", "P20 - P23: the pin level whatever is written [Table 4-3]");
    chk(v(7 downto 4) = x"5" and poe(2)(7 downto 4) = x"F" and pout(2)(7 downto 4) = x"5",
        "P24 - P27 port mode, PM = 0: the latch, driven [Table 4-3]");
    -- control mode [M p.88, Table 4-3]
    txd <= '1'; sck <= '0'; rclk <= '1'; rclk_oe <= '0';
    wr(2, 16#A0#);                                        -- the latches of P27 - P24: 1 0 1 0
    wr(16#32#, 16#F0#);                                   -- PMC2 = F0H: TxD, RxD, /SCK, /CTS
    wr(16#22#, 16#00#);                                   -- PM2 = 0
    pin_in(2) <= x"00";
    states(2);
    rdb(2, v);
    chk(poe(2)(4) = '1' and pout(2)(4) = '1' and poe(2)(6) = '1' and pout(2)(6) = '0',
        "P24 TxD / P26 /SCK control mode: output buffer on, the serial's signal [M p.88]");
    chk(poe(2)(5) = '0' and poe(2)(7) = '0', "P25 RxD: input; P27 /CTS: input with RSCK = 0 [M p.88]");
    chk(v(4) = '1' and v(6) = '0', "P24 / P26, PMC = 1, PM = 0: a read gives the internal signal [Table 4-3]");
    chk(v(5) = '1' and v(7) = '1', "P25 / P27, PMC = 1, PM = 0: a read gives the latch [Table 4-3; cpu.md 6.6]");
    rclk_oe <= '1';
    wait for 1 ns;
    chk(poe(2)(7) = '1' and pout(2)(7) = '1', "P27 /CTS with the internal receive clock: output buffer on [M p.88]");
    rclk_oe <= '0';
    wr(16#22#, 16#F0#);                                   -- PM2 = 1: the pins
    pin_in(2) <= x"A0";
    states(1);
    rdb(2, v);
    chk(v(7 downto 4) = x"A", "PMC = 1, PM = 1: the pin level [Table 4-3]");
    chk(rxd = '1' and cts = '1', "RxD / /CTS to the serial interface: the pins in control mode");
    pin_in(2) <= x"00";
    wait for 1 ns;
    chk(rxd = '0' and cts = '0', "RxD / /CTS follow their pins in control mode");
    wr(16#32#, 16#00#);
    wait for 1 ns;
    chk(rxd = '1' and cts = '1', "RxD / /CTS in port mode: the serial sees them idle [M p.149 NOTE] [O]");
    ----------------------------------------------------------------------------------------------------------------
    -- port 3 [M p.89, Table 4-4 p.92]: P30 - P33 inputs; P34 - P37 PWM0, PWM1, TO0, TO1 in control mode
    pin_in(3) <= x"3C";
    wr(16#23#, 16#00#);
    wr(16#33#, 16#00#);
    rdb(16#23#, v); chk(v = x"0F", "PM3's bits 3 - 0 stay 1 [M p.86]");
    rdb(16#33#, v); chk(v = x"0F", "PMC3's bits 3 - 0 stay 1 [M p.89]");
    wr(3, 16#90#);
    rdb(3, v);
    chk(v = x"9C" and poe(3) = x"F0" and pout(3)(7 downto 4) = x"9", "P3: bits 3 - 0 the pins, 7 - 4 the latch (PM = 0) [Table 4-4]");
    p3_ctl <= "0110";
    wr(16#33#, 16#F0#);
    states(1);
    rdb(3, v);
    chk(poe(3)(7 downto 4) = x"F" and pout(3)(7 downto 4) = x"6" and v(7 downto 4) = x"6",
        "P34 - P37 control mode, PM = 0: PWM / TO out, a read gives the internal signals [Table 4-4]");
    wr(16#23#, 16#F0#);
    pin_in(3) <= x"A0";
    states(1);
    rdb(3, v);
    chk(v(7 downto 4) = x"A" and poe(3)(7 downto 4) = x"F", "P34 - P37 control mode, PM = 1: the pin level, still driven [Table 4-4]");
    wr(16#33#, 16#00#);
    ----------------------------------------------------------------------------------------------------------------
    -- a 16-bit write (README 1.4's byte rule): PM0 and PM1 at once
    wr(16#20#, 16#3355#, '1');
    rdb(16#20#, v); ok := v = x"55";
    rdb(16#21#, v);
    chk(ok and v = x"33", "a 16-bit write to FF20H writes PM0 (low byte) and PM1 (high byte) (README 1.4)");
    wr(16#20#, 16#FF#); wr(16#21#, 16#FF#);
    ----------------------------------------------------------------------------------------------------------------
    -- the real-time output port [M p.140 - 145]
    wr(16#20#, 16#00#);                                   -- P0 output
    wr(0, 16#00#);
    wr(16#3A#, 16#0C#);                                   -- P0L = C (low nibble)
    wr(16#3B#, 16#A0#);                                   -- P0H = A (high nibble)
    rdb(16#3A#, v); ok := v = x"AC";
    rdb(16#3B#, v);
    chk(ok and v = x"AC", "P0L / P0H read as a pair from either address (Table 4-13; cpu.md 6.6)");
    wr(16#3A#, 16#F3#);
    rdb(16#3A#, v);
    chk(v = x"A3", "a write of P0L in port mode writes the low nibble only (Table 4-13)");
    -- 4-bit separate (BYTE = 0), P0L real-time: TMF0 moves P0L; TMF1 moves P0H only in its mode (Table 4-14)
    wr(16#38#, 16#01#);
    wr(0, 16#55#);
    rdb(0, v);
    chk(v = x"50" and pout(0) = x"50", "P0L real-time: a write of P0 reaches only the port nibble (Table 4-13)");
    next_s; tmf1 <= '1'; next_s; tmf1 <= '0'; states(1);
    chk(pout(0) = x"50", "BYTE = 0: TMF1 does not move P0L (Table 4-14)");
    next_s; tmf0 <= '1'; next_s; tmf0 <= '0'; states(1);
    chk(pout(0) = x"53", "BYTE = 0: TMF0's set signal moves P0L into the latch (Table 4-14)");
    wr(16#3A#, 16#06#);
    next_s; tmf0 <= '1'; next_s; tmf0 <= '0'; states(1);
    chk(pout(0) = x"56", "every set signal of TMF0 transfers (cpu.md 6.6: also while the flag is set)");
    rdb(0, v);
    chk(v = x"56", "a real-time nibble reads its latch (Table 4-13)");
    wr(16#38#, 16#03#);                                   -- both nibbles, BYTE = 0
    wr(16#3B#, 16#90#);
    next_s; tmf1 <= '1'; next_s; tmf1 <= '0'; states(1);
    chk(pout(0) = x"96", "BYTE = 0: TMF1 moves P0H (Table 4-14)");
    wr(16#38#, 16#0B#);                                   -- 8-bit (BYTE = 1)
    wr(16#3A#, 16#21#);
    rdb(16#3B#, v);
    chk(v = x"21", "8-bit real-time port: a write of P0L writes both buffers (Table 4-13 NOTE)");
    next_s; tmf0 <= '1'; next_s; tmf0 <= '0'; states(1);
    chk(pout(0) = x"96", "BYTE = 1: TMF0 moves nothing (Table 4-14)");
    next_s; tmf1 <= '1'; next_s; tmf1 <= '0'; states(1);
    chk(pout(0) = x"21", "BYTE = 1: TMF1 moves both nibbles (Table 4-14; cpu.md 6.6)");
    wr(16#3B#, 16#7E#);
    wr(16#38#, 16#0F#);                                   -- TRG = 1
    next_s; tmf1 <= '1'; next_s; tmf1 <= '0'; states(1);
    if MO then
      chk(pout(0) = x"7E", "TRG = 1 written: the buffers move at the write (Table 4-14) [manual only]");
    else
      chk(pout(0) = x"21", "TRG = 1 (manual-only functions off): the write transfers nothing, TMF1 neither (cpu.md 6.6)");
    end if;
    rdb(16#38#, v);
    chk(v = x"0F", "TRG reads 1 after the transfer [M p.142, p.145]");
    -- /RESET: RTPC 08H, the buffers kept [M p.140]
    rst <= '1'; states(2); rst <= '0'; next_s;
    rdb(16#3A#, v);
    chk(v = x"7E", "/RESET keeps P0L / P0H [M p.140]");
    rdb(16#38#, v);
    chk(v = x"08", "/RESET: RTPC 08H");
    ----------------------------------------------------------------------------------------------------------------
    write(l, string'("tb_ports: ") & integer'image(nok) & " / " & integer'image(nall) & " checks pass");
    writeline(fl, l);
    done <= true;
    wait;
  end process;
end architecture;
