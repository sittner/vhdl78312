-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- A record's SFR cycles replayed on the timer unit and the interrupt controller (hdl/upd78312/README.md 2.15;
-- tools/capreplay.py units): SCR has one line per SFR cycle of a stored chip capture, "t W a d" (a write: the cycle's
-- state 1, the core's p_we state, is state t; "t W a d 1": a 16-bit write) or "t R a" (a read: the address from state t, the cycle's state 1, the
-- read taken in state t + 1, its last); states counted by the test bench from 0, the clock chain's 6-state edge at the
-- S that ends a state n with (n + PHASE) mod 6 = 5. LOG: "R t a v" per read. The controller is the core's
-- (upd78312_ic) with no micro-word (no acknowledge: the record's program polls), the timer the unit.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use work.upd78312_tab_pkg.all;

entity tb_trep is
  generic (SCR : string := "trep.txt"; LOG : string := "trep.log"; PHASE : natural := 0; NST : natural := 20000);
end entity;

architecture sim of tb_trep is
  signal clk : std_logic := '0';
  signal s_ce, h_ce, rst, done : std_logic := '0';
  signal n : natural := 0;
  signal e6, we, ic_we, wide : std_logic := '0';
  signal a : unsigned(7 downto 0) := x"00";
  signal wd : unsigned(15 downto 0) := x"0000";
  signal rd_t, rd_i : unsigned(15 downto 0);
  signal tmf : std_logic_vector(2 downto 0);
  signal flag : std_logic_vector(14 downto 0);
  signal i_own, req, tpf : std_logic;
  signal req_kind : unsigned(3 downto 0);
  signal vec : unsigned(15 downto 0);
  signal lvl : unsigned(2 downto 0);
  signal to0, to1 : std_logic;
  signal tbc : unsigned(19 downto 0) := (others => '0');
begin
  clk <= not clk after 5 ns when done = '0';
  cl : process (clk)
    variable k : natural := 0;
  begin
    if rising_edge(clk) then
      k := (k + 1) mod 2;
      if k = 0 then s_ce <= '1'; h_ce <= '0'; else s_ce <= '0'; h_ce <= '1'; end if;
      if s_ce = '1' then n <= n + 1; tbc <= tbc + 1; end if;
    end if;
  end process;
  e6 <= '1' when (n + PHASE) mod 6 = 5 else '0';
  rst <= '1' when n < 4 else '0';
  flag <= "00000" & tmf & "0000000";
  ic_we <= we;

  tmr : entity work.upd78312_timer
    generic map (MANUAL_ONLY => true)
    port map (clk => clk, rst => rst, state_ce => s_ce, e6 => e6, tbc => tbc(6 downto 0), p_a => a, p_wd => wd,
              p_we => we, p_wide => wide, rd => rd_t, exif2 => '0', tmf => tmf, to0 => to0, to1 => to1);
  ic : entity work.upd78312_ic
    port map (clk => clk, rst => rst, state_ce => s_ce, ie => '0', ie_nx => '0', nmi_n => '1', flag_set => flag,
              uw => UW_NONE, run => '0', take => '0', req => req, req_kind => req_kind, vec => vec, lvl => lvl,
              sfr_a => a, sfr_wd => wd, sfr_we => ic_we, sfr_rd => rd_i, sfr_own => i_own, tpf => tpf);

  drv : process
    file fs : text;
    file fl : text open write_mode is LOG;
    variable ln, lo : line;
    variable t, av, dv, wv : integer;
    variable k : character;
    variable ok : boolean;
    variable v : unsigned(7 downto 0);
    procedure to_state(m : natural) is              -- wait for the clock that starts state m (just behind its S)
    begin
      while n < m loop
        wait until rising_edge(clk);
      end loop;
    end procedure;
  begin
    file_open(fs, SCR, read_mode);
    while not endfile(fs) loop
      readline(fs, ln);
      read(ln, t, ok);
      next when not ok;
      read(ln, k); read(ln, k);
      read(ln, av);
      if k = 'W' then
        read(ln, dv);
        read(ln, wv, ok);
        if not ok then wv := 0; end if;
        to_state(t);
        a <= to_unsigned(av, 8); wd <= to_unsigned(dv, 16); we <= '1';
        if wv = 1 then wide <= '1'; end if;
        to_state(t + 1);
        we <= '0'; wide <= '0';
      else
        to_state(t);
        a <= to_unsigned(av, 8);
        to_state(t + 1);
        -- here: the clock behind S of state t + 1 (its registers as they stand: the read's last state)
        if i_own = '1' then v := rd_i(7 downto 0); else v := rd_t(7 downto 0); end if;
        write(lo, string'("R ") & integer'image(t) & " " & integer'image(av) & " " & integer'image(to_integer(v)));
        writeline(fl, lo);
      end if;
    end loop;
    to_state(n + 10);
    done <= '1';
    wait;
  end process;
end architecture;
