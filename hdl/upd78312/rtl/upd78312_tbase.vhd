-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312's time base counter's request and the watchdog timer (hdl/upd78312/README.md 13; [M] = the user's
-- manual, PDF pages): 4.6 [M p.172 - 177], Figure 4-61 [M p.173]. The 20-bit time base counter TBC itself is system
-- control's (upd78312_sys, cpu.md 2.4); this unit holds what the figure draws around it:
--   TBM FF46H [M p.174, Figure 4-62; reset 00H]: TB1 TB0 (bits 1 - 0) select the tap whose falling edge sets TBF: 00
--   TBC9, 01 TBC12, 10 TBC15, 11 TBC19 (2^10 ... 2^20 / fCLK); bits 7 - 2 read 0 [O]. TBF (TBIC FFE2H, the controller's)
--   "is set to 1 on the falling edge of the time base counter tap output" [M p.174, p.175]: the set pulse one state
--   behind the S at which the tap falls ("a flag is set one state behind the clock edge that sets it", cpu.md 6.1).
--   The pulse also strobes the count unit's CRn1 capture (CMn1 = 1, [M p.103]).
--   WDM FF42H [M p.176, Figure 4-63; reset 00H; read back as written, cpu.md 6.2 [C: P20]]: RUN bit 7, PRC bit 4, WDI2 -
--   WDI0 bits 2 - 0 (000 TBC6, 010 TBC8, 100 TBC10, 110 TBC12; WDI0 = 1 selects the same tap as WDI0 = 0 [O]).
--   The watchdog: an 8-bit counter of the selected tap's falling edges while RUN = 1, cleared by /RESET and by a write
--   of 1 into RUN; its request (one state, to the controller as a nonmaskable source with PRC) is the carry out of bit
--   7 (256 counts) OR a write of 1 into RUN while RUN is already 1 and the counter's bits 7 - 4 are 0 ("when the
--   watchdog timer is cleared by the time bit 4 is first set to 1 (except just after the 0 to 1 transition of the WDM
--   RUN bit)" [M p.177]; Figure 4-61's AND of the four inverted upper bits [M p.173]) [C: check-periph-parts A4]. The
--   request pulse is in the state behind the S of the carry / of the write's store.
--   WDM is written only by the special instruction MOV WDM,#byte [M p.175]: the core gives `p_we` for FF42H only to
--   that instruction with its check byte right (the bus unit's k_ok, README 1.8); this unit takes every write it sees.
--   STOP's oscillation wait timed by the watchdog (cpu.md 3.9) is not built (standby is not built, README 6).
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_periph_pkg.all;

entity upd78312_tbase is
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;
    state_ce : in  std_logic;
    tbc      : in  unsigned(19 downto 0);         -- the time base TBC0 - 19 (S)
    p_a      : in  unsigned(7 downto 0);
    p_wd     : in  unsigned(15 downto 0);
    p_we     : in  std_logic;
    p_wide   : in  std_logic;
    rd       : out unsigned(15 downto 0);
    tbf      : out std_logic;                     -- TBF's set pulse (one state)
    wdt      : out std_logic;                     -- the watchdog's request (one state)
    prc      : out std_logic                      -- WDM's PRC: 1 = the watchdog over NMI [M p.176]
  );
end entity;

architecture rtl of upd78312_tbase is
  signal tbm : unsigned(1 downto 0) := (others => '0');
  signal wdm : unsigned(7 downto 0) := (others => '0');
  signal wcnt : unsigned(7 downto 0) := (others => '0');
  signal tbf_r, tbf_q, wdt_r : std_logic := '0';
  signal tbtap, wdtap : std_logic;
begin
  with tbm select tbtap <= tap_fall(tbc, 9) when "00", tap_fall(tbc, 12) when "01", tap_fall(tbc, 15) when "10",
                           tap_fall(tbc, 19) when others;
  with wdm(2 downto 1) select wdtap <= tap_fall(tbc, 6) when "00", tap_fall(tbc, 8) when "01",
                                      tap_fall(tbc, 10) when "10", tap_fall(tbc, 12) when others;
  process (clk)
    variable w : unsigned(7 downto 0);
    variable req : std_logic;
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        tbf_r <= tbtap and not rst;                         -- the tap's fall (the edge's state)
        tbf_q <= tbf_r and not rst;                         -- the set pulse, one state behind (cpu.md 6.1)
        req := '0';
        if sfr_wr(p_a, p_wide, p_we, 16#46#) then
          w := sfr_wb(p_a, p_wd, 16#46#);
          tbm <= w(1 downto 0);
        end if;
        if sfr_wr(p_a, p_wide, p_we, 16#42#) then
          w := sfr_wb(p_a, p_wd, 16#42#);
          wdm <= w;
          if w(7) = '1' then
            if wdm(7) = '1' and wcnt(7 downto 4) = "0000" then req := '1'; end if;
            wcnt <= (others => '0');
          end if;
        elsif wdm(7) = '1' and wdtap = '1' then
          wcnt <= wcnt + 1;
          if wcnt = x"FF" then req := '1'; end if;
        end if;
        wdt_r <= req;
        if rst = '1' then
          tbm <= (others => '0'); wdm <= (others => '0'); wcnt <= (others => '0'); wdt_r <= '0';
        end if;
      end if;
    end if;
  end process;
  tbf <= tbf_q;
  wdt <= wdt_r;
  prc <= wdm(4);
  rdp : process (all)
    function byte(a : unsigned(7 downto 0); tbm_v : unsigned(1 downto 0); wdm_v : unsigned(7 downto 0)) return unsigned is
    begin
      case to_integer(a) is
        when 16#42# => return wdm_v;
        when 16#46# => return "000000" & tbm_v;
        when others => return x"FF";
      end case;
    end function;
  begin
    rd <= byte(p_a + 1, tbm, wdm) & byte(p_a, tbm, wdm);
  end process;
end architecture;
