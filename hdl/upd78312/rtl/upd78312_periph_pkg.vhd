-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The peripherals' shared constants and the SFR port's byte rule (hdl/upd78312/README.md 1.4, 9).
--   The latencies known only from the chip's captures, each with its source (cpu.md 6.8; cpu.md 7: "the latencies
--   known only to a range are named constants in one package, each with its range and source").
--   The SFR port: a unit register at address A is written by a byte write to A (p_wd 7 - 0) or by a 16-bit write to
--   A - 1 (A odd: p_wd 15 - 8); a read gives the byte at p_a in 7 - 0 and the byte at p_a + 1 in 15 - 8; a byte no
--   unit holds reads FFH (cpu.md 8 item 25), so the units' read words are joined with AND.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

package upd78312_periph_pkg is
  -- serial interface (cpu.md 6.8)
  constant SER_TXD_DELAY : natural := 3;   -- states from the transmission generator's output (the S that ends its
                                           -- state) to TxD / /SCK: 3 [C: check-periph-parts A30 "D_TX [3]", A35]; the
                                           -- pin register then loads at H (README 9.3: the start bit at the BRG
                                           -- write's ALE fall + 4.0 + 2G k, A30 b's 4.0 ... 4.2)
  constant SER_STF_DELAY : natural := 6;   -- states from the middle output that moves TxB into the shift register to
                                           -- STF's set [C: A30 "STF raised 6 states behind it"]
  constant SER_RX_DELAY  : natural := 3;   -- states from the stop bit's sample to SRF / SEF: 3, in some calls 4
                                           -- [C: B10 "L_RX [3]"; cpu.md 6.8]

  -- external interrupts (cpu.md 6.9)
  constant INT_SAMPLES   : natural := 2;   -- INTE0 - 2: the pin taken once per state (at H), a level passes the noise
                                           -- remover at the second sample in a row that finds it [C: q54, 204 / 205;
                                           -- the manual's "three system clocks" [M p.178] refuted]
  -- count unit (cpu.md 6.4)
  constant CU_PIN_SAMPLES : natural := 3;  -- CI0 / CTRL0 / CI1 / CTRL1 / CLR0 / CLR1: "signal having the width of three
                                           -- system clocks or more" [M p.98, Figure 4-12]; not measured [O]
  constant CU_CLR_DELAY  : natural := 7;   -- states from CLRn's rising edge at the pin (an S) to the S at which CRn0
                                           -- captures UDCn: 7, range 7 - 8 [C: check-periph-parts A20, A21 (F2)]

  -- A/D converter (cpu.md 6.7)
  constant AD_START_ST   : natural := 4;   -- the A/D start: "the first 6-state edge at least 4 states behind the ADM
                                           -- write's first state" (cpu.md 6.7; range 4 - 5 [C: check-periph-parts A28;
                                           -- open-questions.md 14]); the edge counted as the start of the state behind
                                           -- it: the S that ends a state t0 + AD_START_ST - 1 or later (t0 = the write
                                           -- cycle's first state). At least 3 (the write is stored at the S that ends
                                           -- the cycle's state 1, README 1.4)

  -- the units' register types (here so that the phase monitor's external names can name them)
  type int_smp_t is array (0 to 2) of std_logic_vector(INT_SAMPLES - 1 downto 0);
  type cu_a16 is array (0 to 1) of unsigned(15 downto 0);
  type cu_a8 is array (0 to 1) of unsigned(7 downto 0);
  type cu_smp_t is array (0 to 5) of std_logic_vector(CU_PIN_SAMPLES - 1 downto 0);
  type cu_clc_t is array (0 to 1) of std_logic_vector(CU_CLR_DELAY - CU_PIN_SAMPLES - 2 downto 0);
  type cu_wslot is record                -- a unit register's write waiting for its edge
    v  : std_logic;
    a  : unsigned(7 downto 0);
    d  : unsigned(15 downto 0);
    w  : std_logic;
    st : unsigned(2 downto 0);
  end record;
  type cu_wsl_t is array (0 to 1) of cu_wslot;
  type adc_an_t is array (0 to 3) of unsigned(7 downto 0);   -- AN0 - AN3's values

  -- the SFR port's byte rule (the header)
  function sfr_wr(a : unsigned(7 downto 0); wide, we : std_logic; adr : natural) return boolean;
  function sfr_wb(a : unsigned(7 downto 0); wd : unsigned(15 downto 0); adr : natural) return unsigned;
  -- the time base's tap k falls at the S that ends a state in which TBC k ... 0 are all 1 (cpu.md 2.4: TBC counts
  -- fCLK, so the bits roll over at that S)
  function tap_fall(tbc : unsigned(19 downto 0); k : natural) return std_logic;
end package;

package body upd78312_periph_pkg is
  function sfr_wr(a : unsigned(7 downto 0); wide, we : std_logic; adr : natural) return boolean is
  begin
    if we /= '1' then return false; end if;
    if to_integer(a) = adr then return true; end if;
    return wide = '1' and to_unsigned(adr, 8)(0) = '1' and to_integer(a) = adr - 1;
  end function;
  function sfr_wb(a : unsigned(7 downto 0); wd : unsigned(15 downto 0); adr : natural) return unsigned is
    variable r : unsigned(7 downto 0);
  begin
    if to_integer(a) = adr then r := wd(7 downto 0); else r := wd(15 downto 8); end if;
    return r;
  end function;
  function tap_fall(tbc : unsigned(19 downto 0); k : natural) return std_logic is
  begin
    if tbc(k downto 0) = (k downto 0 => '1') then return '1'; end if;
    return '0';
  end function;
end package body;
