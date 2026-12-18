-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312's external interrupt request function (hdl/upd78312/README.md 12; [M] = the user's manual, PDF pages):
-- 4.7 [M p.178 - 181]. INTE0 - INTE2 (P21 - P23) each pass a digital noise remover and an edge detector whose valid
-- edge INTM selects; a valid edge sets EXIF0 - EXIF2 (the controller's flags, cpu.md 3.6: sources 4 - 6). NMI's edge
-- selection (INTM's ESNMI) goes to the controller, which has NMI's own remover and chain (upd78312_ic).
--   INTM FF48H [M p.179, Figure 4-65; reset 00H]: ESNMI bit 0 (0 falling, 1 rising), ES0 bit 2 and ES1 bit 4 (0 falling,
--   1 both edges), ES2 bit 6 (0 falling, 1 rising); the other bits read 0 [O].
--   The circuit [O: the simplest one that gives every mode without a false edge]: per pin a sampler at H (`z0`, `z1`:
--   INTE2 is taken "once per state", the sampling edge 21 ns before the boundary ALE falls on, i.e. at H with ALE's
--   output delay [C: q54]), a level filter at S (`f`: it takes the pin's level when INT_SAMPLES samples in a row agree:
--   "a request at the second sample in a row that finds the pin high" [C: q54; cpu.md 6.9]) and an edge detector on
--   the filtered level, gated by INTM: a change of INTM selects edges, it makes none. INTE0 and INTE1 have the same
--   circuit (cpu.md 6.9, 7: not measured).
--   The set pulse (`exif`, one state): in the state behind the S that ends the state of the deciding sample, so the
--   flag is in its register from two states behind that sample's state (the derivation: README 12.3; q54: EXIF2 "in
--   the second state behind the one the second sample ends"). The pulse also goes to the timer's TRG (EXIF2), the
--   capture unit (EXIF0 / EXIF1, CTn = 0) and the A/D converter's TRG (EXIF2, `exif` out; the converter is not built).
--   During /RESET the filters follow the pins and make no edge [O].
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_periph_pkg.all;

entity upd78312_extint is
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;                     -- the core's /RESET (S)
    state_ce : in  std_logic;                     -- S
    h_ce     : in  std_logic;                     -- H
    -- the SFR port (README 1.4)
    p_a      : in  unsigned(7 downto 0);
    p_wd     : in  unsigned(15 downto 0);
    p_we     : in  std_logic;
    p_wide   : in  std_logic;
    rd       : out unsigned(15 downto 0);         -- FFH in a byte this unit does not hold
    inte     : in  std_logic_vector(2 downto 0);  -- the pins P21 - P23 (INTE0 - 2)
    exif     : out std_logic_vector(2 downto 0);  -- EXIF0 - 2's set pulses (one state, taken at S)
    nmi_es   : out std_logic                      -- ESNMI: NMI's valid edge (0 falling, 1 rising), to the controller
  );
end entity;

architecture rtl of upd78312_extint is
  signal intm : unsigned(7 downto 0) := (others => '0');
  signal z : int_smp_t := (others => (others => '1'));               -- the samples at H, z(n)(0) the latest
  signal f : std_logic_vector(2 downto 0) := (others => '1');    -- the filtered levels (S)
  signal pr : std_logic_vector(2 downto 0) := (others => '0');   -- the set pulses (S)
begin
  -- the samplers (H): the pin's level once per state
  hs : process (clk)
  begin
    if rising_edge(clk) then
      if h_ce = '1' then
        for n in 0 to 2 loop
          z(n) <= z(n)(INT_SAMPLES - 2 downto 0) & inte(n);
        end loop;
      end if;
    end if;
  end process;

  ss : process (clk)
    variable agree, rise, fall, ok : boolean;
    variable es : std_logic;
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        for n in 0 to 2 loop
          es := intm(2 * n + 2);
          agree := z(n) = (INT_SAMPLES - 1 downto 0 => z(n)(0));
          rise := agree and z(n)(0) = '1' and f(n) = '0';
          fall := agree and z(n)(0) = '0' and f(n) = '1';
          if n < 2 then
            ok := fall or (es = '1' and rise);         -- INTE0 / INTE1: falling, or both edges [M p.179]
          else
            ok := (es = '0' and fall) or (es = '1' and rise);   -- INTE2: falling or rising [M p.179]
          end if;
          if agree then f(n) <= z(n)(0); end if;
          if ok and rst = '0' then pr(n) <= '1'; else pr(n) <= '0'; end if;
        end loop;
        if rst = '1' then
          intm <= (others => '0');
        elsif sfr_wr(p_a, p_wide, p_we, 16#48#) then
          intm <= sfr_wb(p_a, p_wd, 16#48#) and x"55";
        end if;
      end if;
    end if;
  end process;

  exif <= pr;
  nmi_es <= intm(0);
  rd <= (x"FF" & intm) when p_a = x"48" else (intm & x"FF") when p_a = x"47" else x"FFFF";
end architecture;
