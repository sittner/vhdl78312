-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The instruction tests' RAM batches on the core as built (fw/itest/README.md, "FPGA against the chip"): the chip as
-- built, upd78312_chip (the core, the serial interface, the ports, the timer side; the PWM and A/D units not built
-- read FFH) from
-- /RESET with tb_mcu's board (hdl/upd78312/tb/tb_mcu.vhd): IMG = the external memory image (one hex byte per line,
-- 65536 lines), ROM at 0000H - BFFFH, RAM at C000H - DFFFH (preloaded from the image, as the monitor's write would
-- leave it), E000H - FFFFH: writes go nowhere, reads give FFH. fw/itest/triage.py sim builds the image: the monitor
-- (fw/remon) with its display call replaced by CALL !C000H and its command loop by MOV !E000H,A, the batch at C000H.
-- The first write to E000H ends the run: the RAM C000H - DFFFH goes to DUMP (one hex byte per line), "END t" behind.
-- NST = the most crystal periods (12 MHz) before the run is given up ("END t nst").
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use work.upd78312_maskrom_pkg.all;                -- the mask ROM image, generated into the work directory

entity tb_itest is
  generic (IMG : string := "img.hex"; DUMP : string := "ram.hex"; NST : natural := 20000000);
end entity;

architecture sim of tb_itest is
  signal clk : std_logic := '0';
  signal reset_n : std_logic := '0';
  signal bus_a : unsigned(15 downto 0);
  signal bus_as, bus_we, bus_rd, bus_wr, ce, hce, lg_ale : std_logic;
  signal bus_dout, bus_din, lg_a : unsigned(7 downto 0);
  signal din_m : unsigned(7 downto 0) := x"FF";
  signal pc : unsigned(15 downto 0);
  type v8 is array (0 to 3) of std_logic_vector(7 downto 0);
  signal pin, pout, poe : v8;
  constant BOARD : v8 := (x"FF", x"5A", x"7F", x"F0");   -- tb_mcu's board levels
  signal done : boolean := false;
  type mem_t is array (0 to 65535) of unsigned(7 downto 0);
  shared variable mem : mem_t;
  signal x_a : unsigned(7 downto 0);
  signal x_wd : unsigned(15 downto 0);
  signal x_we, x_wide, x_re, x_rst, x_e3, x_e6 : std_logic;
  signal x_frcc : unsigned(3 downto 0);
  signal x_tbc : unsigned(19 downto 0);
begin
  clk <= not clk after 5 ns when not done;

  pl : for i in 0 to 3 generate
    bl : for j in 0 to 7 generate
      pin(i)(j) <= pout(i)(j) when poe(i)(j) = '1' else BOARD(i)(j);
    end generate;
  end generate;

  dut : entity work.upd78312_chip
    generic map (MANUAL_ONLY => false, MROM_INIT => true, MROM_IMG => MASKROM_IMG)
    port map (clk => clk, reset_n => reset_n, xtal_ce => '1', ea_n => pin(0)(4), bus_a => bus_a, bus_as => bus_as,
              bus_we => bus_we, bus_rd => bus_rd, bus_wr => bus_wr, bus_dout => bus_dout, bus_din => bus_din,
              bus_wait => '0', p0_in => pin(0), p1_in => pin(1), p2_in => pin(2), p3_in => pin(3), p0_out => pout(0),
              p1_out => pout(1), p2_out => pout(2), p3_out => pout(3), p0_oe => poe(0), p1_oe => poe(1),
              p2_oe => poe(2), p3_oe => poe(3), an0 => x"00", an1 => x"99", an2 => x"99", an3 => x"00",
              ad_start => open, ad_busy => "0000", x_a => x_a, x_wd => x_wd, x_we => x_we, x_wide => x_wide,
              x_re => x_re, x_rd => x"FFFF", x_flag => (others => '0'), x_pwm => "00", x_frcc => x_frcc,
              x_rst => x_rst, x_tbc => x_tbc, x_e3 => x_e3, x_e6 => x_e6, state_ce => ce,
              h_ce => hce, lg_ale => lg_ale, lg_a => lg_a, dbg_pc => pc);

  bus_din <= din_m;                                      -- the read data from the clock behind the address
  memp : process
    file fi, fo : text;
    variable ln : line;
    variable b : std_logic_vector(7 downto 0);
    variable a : natural;
    variable t : natural := 0;
  begin
    file_open(fi, IMG, read_mode);
    for i in 0 to 65535 loop
      readline(fi, ln);
      hread(ln, b);
      mem(i) := unsigned(b);
    end loop;
    file_close(fi);
    for i in 0 to 40 loop wait until rising_edge(clk); end loop;
    reset_n <= '1';
    loop
      wait until rising_edge(clk);
      t := t + 1;
      a := to_integer(bus_a);
      if a < 16#E000# then din_m <= mem(a); else din_m <= x"FF"; end if;
      if bus_wr = '1' and a >= 16#C000# and a < 16#E000# then mem(a) := bus_dout; end if;
      exit when (bus_wr = '1' and a = 16#E000#) or t >= NST;
    end loop;
    file_open(fo, DUMP, write_mode);
    for i in 16#C000# to 16#DFFF# loop
      hwrite(ln, std_logic_vector(mem(i)));
      writeline(fo, ln);
    end loop;
    if t >= NST then
      write(ln, string'("END ") & integer'image(t) & " nst PC " & integer'image(to_integer(pc)));
    else
      write(ln, string'("END ") & integer'image(t));
    end if;
    writeline(fo, ln);
    file_close(fo);
    done <= true;
    wait;
  end process;
end architecture;
