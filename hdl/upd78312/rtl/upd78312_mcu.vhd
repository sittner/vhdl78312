-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312 as a chip (hdl/upd78312/README.md 1.1, 1.4): the core, the serial interface, the ports; the SFR port's
-- read data joined with AND (a byte no unit holds reads FFH, cpu.md 8 item 25), the request sets with OR into the
-- controller's source order (cpu.md 3.6: SEF 10, SRF 11, STF 12). Outward: the core's bus (README 1), the pins of
-- P0 - P3 as in / out / oe vectors (P20 = NMI: the core's nmi_n is the pin), and the open group x_* for the units not
-- built yet (timers, count / capture unit, PWM, A/D, the time base's TBF and watchdog, the external interrupts'
-- INTM and edge detectors): the SFR port and system control's signals out; their read data (FFFFH when none), request
-- sets, the timer flags' set signals for the real-time port and the PWM / TO outputs of P34 - P37 in. A later unit
-- is either attached there or moved inside without changing this entity's other ports.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity upd78312_mcu is
  generic (MANUAL_ONLY : boolean := false;      -- the functions known from the manual only (cpu.md 7)
           MROM_INIT   : boolean := false;      -- the internal ROM's contents at configuration: off, or the image
           MROM_IMG    : std_logic_vector(0 to 65535) := (others => '0'));   -- MROM_IMG (upd78312_core)
  port (
    clk      : in  std_logic;
    reset_n  : in  std_logic;
    xtal_ce  : in  std_logic;
    ea_n     : in  std_logic;
    -- the core's bus (README 1.3)
    bus_a    : out unsigned(15 downto 0);
    bus_as, bus_we, bus_rd, bus_wr : out std_logic;
    bus_dout : out unsigned(7 downto 0);
    bus_din  : in  unsigned(7 downto 0);
    bus_wait : in  std_logic;
    -- the pins of the ports: in (the level at the pin), out, oe (the output buffer on)
    p0_in, p1_in, p2_in, p3_in     : in  std_logic_vector(7 downto 0);
    p0_out, p1_out, p2_out, p3_out : out std_logic_vector(7 downto 0);
    p0_oe, p1_oe, p2_oe, p3_oe     : out std_logic_vector(7 downto 0);
    -- the open group for the units not built (the header); tie x_rd to FFFFH, the rest to 0
    x_a      : out unsigned(7 downto 0);
    x_wd     : out unsigned(15 downto 0);
    x_we, x_wide, x_re : out std_logic;
    x_rd     : in  unsigned(15 downto 0);
    x_flag   : in  std_logic_vector(14 downto 0);
    x_tmf0, x_tmf1 : in std_logic;
    x_p3ctl  : in  std_logic_vector(7 downto 4);
    x_rst    : out std_logic;
    x_tbc    : out unsigned(19 downto 0);
    x_e3, x_e6 : out std_logic;
    x_nmi_es, x_wdt, x_prc : in std_logic := '0';  -- to the controller: INTM's ESNMI, the watchdog's request, WDM's PRC
    -- the state's edges and the capture view (test bench, the units outside)
    state_ce : out std_logic;
    h_ce     : out std_logic;
    lg_ale   : out std_logic;
    lg_a     : out unsigned(7 downto 0);
    dbg_pc   : out unsigned(15 downto 0);
    -- the internal ROM's second port (the core's addition: upd78312_core; unused, the chip)
    mrom_we  : in  std_logic := '0';
    mrom_wa  : in  unsigned(12 downto 0) := (others => '0');
    mrom_wd  : in  unsigned(7 downto 0) := (others => '0');
    mrom_ra  : in  unsigned(12 downto 0) := (others => '0');
    mrom_rq  : out unsigned(15 downto 0)
  );
end entity;

architecture rtl of upd78312_mcu is
  signal ce, eh, rst, we, wide, re, e3, e6 : std_logic;
  signal a : unsigned(7 downto 0);
  signal wd, rd, rd_s, rd_p : unsigned(15 downto 0);
  signal tbc : unsigned(19 downto 0);
  signal flag : std_logic_vector(14 downto 0);
  signal sef, srf, stf, txd, sck, rclk, rclk_oe, rxd, cts : std_logic;
begin
  core : entity work.upd78312_core
    generic map (MROM_INIT => MROM_INIT, MROM_IMG => MROM_IMG)
    port map (clk => clk, reset_n => reset_n, xtal_ce => xtal_ce, nmi_n => p2_in(0), ea_n => ea_n, bus_a => bus_a,
              bus_as => bus_as, bus_we => bus_we, bus_rd => bus_rd, bus_wr => bus_wr, bus_dout => bus_dout,
              bus_din => bus_din, bus_wait => bus_wait, p_a => a, p_wd => wd, p_we => we, p_wide => wide, p_re => re,
              p_rd => rd, p_flag => flag, p_nmi_es => x_nmi_es, p_wdt => x_wdt, p_prc => x_prc, p_rst => rst, p_tbc => tbc, p_e3 => e3, p_e6 => e6,
              state_ce => ce, h_ce => eh, lg_ale => lg_ale, lg_a => lg_a, dbg_pc => dbg_pc,
              mrom_we => mrom_we, mrom_wa => mrom_wa, mrom_wd => mrom_wd, mrom_ra => mrom_ra, mrom_rq => mrom_rq);

  ser : entity work.upd78312_serial
    generic map (MANUAL_ONLY => MANUAL_ONLY)
    port map (clk => clk, rst => rst, state_ce => ce, h_ce => eh, tbc => tbc(6 downto 0), p_a => a, p_wd => wd,
              p_we => we, p_wide => wide, p_re => re, rd => rd_s, sef => sef, srf => srf, stf => stf, rxd => rxd,
              cts => cts, txd => txd, sck => sck, rclk => rclk, rclk_oe => rclk_oe);

  prt : entity work.upd78312_ports
    generic map (MANUAL_ONLY => MANUAL_ONLY)
    port map (clk => clk, rst => rst, state_ce => ce, p_a => a, p_wd => wd, p_we => we, p_wide => wide, rd => rd_p,
              p0_in => p0_in, p1_in => p1_in, p2_in => p2_in, p3_in => p3_in, p0_out => p0_out, p1_out => p1_out,
              p2_out => p2_out, p3_out => p3_out, p0_oe => p0_oe, p1_oe => p1_oe, p2_oe => p2_oe, p3_oe => p3_oe,
              txd => txd, sck => sck, rclk => rclk, rclk_oe => rclk_oe, rxd => rxd, cts => cts, p3_ctl => x_p3ctl,
              tmf0 => x_tmf0, tmf1 => x_tmf1);

  rd <= rd_s and rd_p and x_rd;
  flag <= x_flag or ("00" & stf & srf & sef & "0000000000");
  x_a <= a;
  x_wd <= wd;
  x_we <= we;
  x_wide <= wide;
  x_re <= re;
  x_rst <= rst;
  x_tbc <= tbc;
  x_e3 <= e3;
  x_e6 <= e6;
  state_ce <= ce;
  h_ce <= eh;
end architecture;
