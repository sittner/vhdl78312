-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312 as built (hdl/upd78312/README.md 11): upd78312_mcu (the core, the serial interface, the ports) with the
-- units attached through its open group x_*: the external interrupts (upd78312_extint), the time base's request and
-- the watchdog (upd78312_tbase), the timer unit (upd78312_timer), the count unit and capture unit (upd78312_count),
-- the A/D converter (upd78312_adc). Their read words are joined with AND into x_rd, their request pulses into x_flag
-- in the controller's order (cpu.md 3.6: CRF00 - CRF11 0 - 3, EXIF0 - 2 4 - 6, TMF0 - 2 7 - 9, ADF 13, TBF 14), TMF0 /
-- TMF1 to the real-time port, TO0 / TO1 to P36 / P37's control mode, ESNMI, the watchdog's request and PRC to the
-- controller. The pins: INTE0 - 2 = P21 - P23, CI0 / CTRL0 / CI1 / CTRL1 = P30 - P33, CLR0 / CLR1 = P36 / P37 (their
-- pins' levels) [M p.48 - 49, p.85].
--   The converter's outside (README 17): per channel the value an0 - an3 (8 bits), the start pulse
-- ad_start (out) and the busy input ad_busy (tied '0' = the chip), sampled at S (README 17).
--   Outward the same ports as upd78312_mcu, and a smaller open group x_* for the unit still not built (the PWM unit):
-- the SFR port and system control's signals out, its read word (FFFFH when none) and request pulses in, PWM0 / PWM1
-- for P34 / P35 in (`x_pwm`), FRCC's PWM bits (`x_frcc`) out.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_periph_pkg.all;

entity upd78312_chip is
  generic (MANUAL_ONLY : boolean := false;      -- the functions known from the manual only (cpu.md 7)
           MROM_INIT   : boolean := false;      -- the internal ROM's contents at configuration: off, or the image
           MROM_IMG    : std_logic_vector(0 to 65535) := (others => '0'));   -- MROM_IMG (README 1.7)
  port (
    clk      : in  std_logic;
    reset_n  : in  std_logic;
    xtal_ce  : in  std_logic;
    ea_n     : in  std_logic;
    bus_a    : out unsigned(15 downto 0);
    bus_as, bus_we, bus_rd, bus_wr : out std_logic;
    bus_dout : out unsigned(7 downto 0);
    bus_din  : in  unsigned(7 downto 0);
    bus_wait : in  std_logic;
    p0_in, p1_in, p2_in, p3_in     : in  std_logic_vector(7 downto 0);
    p0_out, p1_out, p2_out, p3_out : out std_logic_vector(7 downto 0);
    p0_oe, p1_oe, p2_oe, p3_oe     : out std_logic_vector(7 downto 0);
    -- the A/D converter's outside (the header)
    an0, an1, an2, an3 : in unsigned(7 downto 0);
    ad_start : out std_logic_vector(3 downto 0);
    ad_busy  : in  std_logic_vector(3 downto 0);
    -- the open group for the unit not built (the header); tie x_rd to FFFFH, the rest to 0
    x_a      : out unsigned(7 downto 0);
    x_wd     : out unsigned(15 downto 0);
    x_we, x_wide, x_re : out std_logic;
    x_rd     : in  unsigned(15 downto 0);
    x_flag   : in  std_logic_vector(14 downto 0);
    x_pwm    : in  std_logic_vector(1 downto 0);
    x_frcc   : out unsigned(3 downto 0);
    x_rst    : out std_logic;
    x_tbc    : out unsigned(19 downto 0);
    x_e3, x_e6 : out std_logic;
    state_ce : out std_logic;
    h_ce     : out std_logic;
    lg_ale   : out std_logic;
    lg_a     : out unsigned(7 downto 0);
    dbg_pc   : out unsigned(15 downto 0);
    -- the internal ROM's second port (the core's addition, README 1.7): unused, the chip
    mrom_we  : in  std_logic := '0';
    mrom_wa  : in  unsigned(12 downto 0) := (others => '0');
    mrom_wd  : in  unsigned(7 downto 0) := (others => '0');
    mrom_ra  : in  unsigned(12 downto 0) := (others => '0');
    mrom_rq  : out unsigned(15 downto 0)
  );
end entity;

architecture rtl of upd78312_chip is
  signal ce, eh, rst, we, wide, re, e3, e6, nmi_es, wdt, prc, tbf, to0, to1 : std_logic;
  signal a : unsigned(7 downto 0);
  signal wd, rd_e, rd_b, rd_t, rd_c, rd_a : unsigned(15 downto 0);
  signal adf : std_logic;
  signal an_v : adc_an_t;
  signal tbc : unsigned(19 downto 0);
  signal exif, tmf : std_logic_vector(2 downto 0);
  signal crf : std_logic_vector(3 downto 0);
  signal flag : std_logic_vector(14 downto 0);
begin
  mcu : entity work.upd78312_mcu
    generic map (MANUAL_ONLY => MANUAL_ONLY, MROM_INIT => MROM_INIT, MROM_IMG => MROM_IMG)
    port map (clk => clk, reset_n => reset_n, xtal_ce => xtal_ce, ea_n => ea_n, bus_a => bus_a, bus_as => bus_as,
              bus_we => bus_we, bus_rd => bus_rd, bus_wr => bus_wr, bus_dout => bus_dout, bus_din => bus_din,
              bus_wait => bus_wait, p0_in => p0_in, p1_in => p1_in, p2_in => p2_in, p3_in => p3_in, p0_out => p0_out,
              p1_out => p1_out, p2_out => p2_out, p3_out => p3_out, p0_oe => p0_oe, p1_oe => p1_oe, p2_oe => p2_oe,
              p3_oe => p3_oe, x_a => a, x_wd => wd, x_we => we, x_wide => wide, x_re => re,
              x_rd => rd_e and rd_b and rd_t and rd_c and rd_a and x_rd, x_flag => flag, x_tmf0 => tmf(0),
              x_tmf1 => tmf(1),
              x_p3ctl => to1 & to0 & x_pwm(1) & x_pwm(0), x_rst => rst, x_tbc => tbc, x_e3 => e3, x_e6 => e6,
              x_nmi_es => nmi_es, x_wdt => wdt, x_prc => prc, state_ce => ce, h_ce => eh, lg_ale => lg_ale,
              lg_a => lg_a, dbg_pc => dbg_pc, mrom_we => mrom_we, mrom_wa => mrom_wa, mrom_wd => mrom_wd,
              mrom_ra => mrom_ra, mrom_rq => mrom_rq);

  ext : entity work.upd78312_extint
    port map (clk => clk, rst => rst, state_ce => ce, h_ce => eh, p_a => a, p_wd => wd, p_we => we, p_wide => wide,
              rd => rd_e, inte => p2_in(3 downto 1), exif => exif, nmi_es => nmi_es);

  tbs : entity work.upd78312_tbase
    port map (clk => clk, rst => rst, state_ce => ce, tbc => tbc, p_a => a, p_wd => wd, p_we => we, p_wide => wide,
              rd => rd_b, tbf => tbf, wdt => wdt, prc => prc);

  tmr : entity work.upd78312_timer
    generic map (MANUAL_ONLY => MANUAL_ONLY)
    port map (clk => clk, rst => rst, state_ce => ce, e6 => e6, tbc => tbc(6 downto 0), p_a => a, p_wd => wd,
              p_we => we, p_wide => wide, rd => rd_t, exif2 => exif(2), tmf => tmf, to0 => to0, to1 => to1);

  cnt : entity work.upd78312_count
    generic map (MANUAL_ONLY => MANUAL_ONLY)
    port map (clk => clk, rst => rst, state_ce => ce, e3 => e3, tbc => tbc, p_a => a, p_wd => wd, p_we => we,
              p_wide => wide, rd => rd_c, ci => p3_in(2) & p3_in(0), ctrl => p3_in(3) & p3_in(1),
              clr => p3_in(7) & p3_in(6), tbf => tbf, exif => exif(1 downto 0), crf => crf, frcc_pwm => x_frcc);

  an_v <= (an0, an1, an2, an3);
  adc : entity work.upd78312_adc
    port map (clk => clk, rst => rst, state_ce => ce, e6 => e6, p_a => a, p_wd => wd, p_we => we, p_wide => wide,
              rd => rd_a, exif2 => exif(2), an => an_v, ad_start => ad_start, ad_busy => ad_busy,
              adf => adf);

  flag <= x_flag or (tbf & adf & "000" & tmf & exif & crf);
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
