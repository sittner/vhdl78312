-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The joined chip (upd78312_mcu: the core, the serial interface, the ports) from /RESET with a minimal board
-- (hdl/upd78312/README.md 2.12): IMG = the external memory image (one hex byte per line, 65536 lines): ROM at
-- 0000H - BFFFH (the EPROM's addresses with the bank window at bank 4, as fw/remon's image is laid out), RAM at
-- C000H - DFFFH (the test board's RAM), E000H - FFFFH: writes go nowhere, reads give FFH (the test board's other
-- devices: not modelled). The pins as the test board has them (docs/upd78312/test-board.md): every pin pulled
-- up unless driven, but /CTS (P27) and P30 - P33 at ground; /EA is the P0.4 net; RxD (P25) is the test bench's
-- serial sender. XP = clocks per crystal period (1: xtal_ce = '1'); a bit is BITX crystal periods (384 = 31 250 baud at
-- 12 MHz: the real ratio).
--   RXF: the sender's script, one line per message: "N b0 b1 ...": when N bytes have come from TxD, wait GAP crystal
--   periods, then send the bytes (8N1, back to back). Lines with N = -1 are comments.
--   LOG: one line per byte received on TxD: "R t hh" (t = crystal periods from /RESET's release; a frame with a low
--   stop bit "X t hh"), and at the end "PINS p0out p0oe p1out p1oe p2out p2oe p3out p3oe" (hex) and "END t reason".
--   The run ends when NRX bytes have come (behind one more frame time), or after NST crystal periods.
--   CAP (tools/capreplay.py, README 2.15): one line per bus cycle as the chip's capture tables have them, at the
--   marker's fall (the chip's ALE fall): "t k lo d ch" (t = states since /RESET's release, k = R (a read or fetch), W
--   or - (no strobe), lo = the address's low byte, d = the data byte or --, ch = the clock chain's count 0 - 5 in that
--   state).
--   PINF: a pin script, one line per change "t p b v" (t = states since the release; at that S the pin Pp.b of the
--   board is driven to v); a pin the script drove keeps its level.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use work.upd78312_maskrom_pkg.all;                -- the mask ROM image, generated into build/ (never committed)

entity tb_mcu is
  generic (IMG : string := "img.hex"; LOG : string := "mcu.log"; RXF : string := "rx.txt"; XP : positive := 1;
           NST : natural := 10000000; NRX : natural := 1; BITX : positive := 384; GAP : natural := 2000;
           MO : boolean := false; CAP : string := ""; PINF : string := "");
end entity;

architecture sim of tb_mcu is
  signal clk : std_logic := '0';
  signal reset_n : std_logic := '0';
  signal xtal : std_logic := '0';
  signal bus_a : unsigned(15 downto 0);
  signal bus_as, bus_we, bus_rd, bus_wr, ce, hce, lg_ale : std_logic;
  signal bus_dout, bus_din, lg_a : unsigned(7 downto 0);
  signal din_m : unsigned(7 downto 0) := x"FF";
  signal pc : unsigned(15 downto 0);
  type v8 is array (0 to 3) of std_logic_vector(7 downto 0);
  signal pin, pout, poe : v8;
  signal board : v8 := (x"FF", x"5A", x"7F", x"F0");   -- the levels nothing drives: P1 5AH (mcu_prog's RMW), P27 and
                                                          -- P30 - P33 at ground (docs/upd78312/test-board.md)
  signal rxd : std_logic := '1';
  signal done : boolean := false;
  signal t : natural := 0;                                 -- crystal periods since /RESET's release
  signal nrx_s : natural := 0;
  type mem_t is array (0 to 65535) of unsigned(7 downto 0);
  shared variable mem : mem_t;
  signal x_a : unsigned(7 downto 0);
  signal x_wd : unsigned(15 downto 0);
  signal x_we, x_wide, x_re, x_rst, x_e3, x_e6 : std_logic;
  signal x_tbc : unsigned(19 downto 0);
  signal st : natural := 0;                                -- states since /RESET's release
  function hx2(v : natural) return string is
    constant H : string(1 to 16) := "0123456789ABCDEF";
  begin
    return H(v / 16 + 1) & H(v mod 16 + 1);
  end function;
begin
  -- the states (S) since the release
  stp : process (clk)
  begin
    if rising_edge(clk) then
      if ce = '1' and reset_n = '1' then st <= st + 1; end if;
    end if;
  end process;

  -- the pin script (PINF)
  pins_p : process
    file fp : text;
    variable ln : line;
    variable tt, pp, bb, vv : integer;
    variable ok : boolean;
  begin
    if PINF = "" then wait; end if;
    file_open(fp, PINF, read_mode);
    while not endfile(fp) loop
      readline(fp, ln);
      read(ln, tt, ok);
      next when not ok;
      read(ln, pp); read(ln, bb); read(ln, vv);
      while st < tt loop
        wait until rising_edge(clk);
      end loop;
      if vv = 0 then board(pp)(bb) <= '0'; else board(pp)(bb) <= '1'; end if;
    end loop;
    wait;
  end process;

  -- the capture log (CAP)
  cap_p : process
    file fc : text;
    variable l : line;
    variable lgp : std_logic := '0';
    variable have : boolean := false;
    variable k : character;
    variable lo, d, ct, cch : natural;
    variable dv : boolean;
    procedure flush is
    begin
      if have then
        write(l, integer'image(ct) & " " & k & " " & hx2(lo) & " ");
        if dv then write(l, hx2(d)); else write(l, string'("--")); end if;
        write(l, " " & integer'image(cch));
        writeline(fc, l);
      end if;
    end procedure;
  begin
    if CAP = "" then wait; end if;
    file_open(fc, CAP, write_mode);
    loop
      wait until rising_edge(clk);
      if done then flush; wait; end if;
      if bus_rd = '1' and have and k /= 'W' then k := 'R'; d := to_integer(bus_din); dv := true; end if;
      if bus_wr = '1' and have then k := 'W'; d := to_integer(bus_dout); dv := true; end if;
      if lgp = '1' and lg_ale = '0' then
        flush;
        have := true; k := '-'; lo := to_integer(lg_a); dv := false; ct := st;
        cch := to_integer(<< signal .tb_mcu.dut.mcu.core.sys.ch : unsigned(2 downto 0) >>);
      end if;
      lgp := lg_ale;
    end loop;
  end process;

  clk <= not clk after 5 ns when not done;
  xg : process (clk)
    variable n : natural := 0;
  begin
    if rising_edge(clk) then
      if n = XP - 1 then n := 0; xtal <= '1'; else n := n + 1; xtal <= '0'; end if;
      if XP = 1 then xtal <= '1'; end if;
      if xtal = '1' and reset_n = '1' then t <= t + 1; end if;
    end if;
  end process;

  -- the pins: driven or the test board's level; RxD from the sender
  pl : for i in 0 to 3 generate
    bl : for j in 0 to 7 generate
      pin(i)(j) <= rxd when i = 2 and j = 5 else pout(i)(j) when poe(i)(j) = '1' else board(i)(j);
    end generate;
  end generate;

  dut : entity work.upd78312_chip
    generic map (MANUAL_ONLY => MO, MROM_INIT => true, MROM_IMG => MASKROM_IMG)
    port map (clk => clk, reset_n => reset_n, xtal_ce => xtal, ea_n => pin(0)(4), bus_a => bus_a, bus_as => bus_as,
              bus_we => bus_we, bus_rd => bus_rd, bus_wr => bus_wr, bus_dout => bus_dout, bus_din => bus_din,
              bus_wait => '0', p0_in => pin(0), p1_in => pin(1), p2_in => pin(2), p3_in => pin(3), p0_out => pout(0),
              p1_out => pout(1), p2_out => pout(2), p3_out => pout(3), p0_oe => poe(0), p1_oe => poe(1),
              p2_oe => poe(2), p3_oe => poe(3), an0 => x"00", an1 => x"99", an2 => x"99", an3 => x"00",
              ad_start => open, ad_busy => "0000", x_a => x_a, x_wd => x_wd, x_we => x_we, x_wide => x_wide,
              x_re => x_re, x_rd => x"FFFF", x_flag => (others => '0'), x_pwm => "00", x_frcc => open,
              x_rst => x_rst, x_tbc => x_tbc, x_e3 => x_e3, x_e6 => x_e6, state_ce => ce,
              h_ce => hce, lg_ale => lg_ale, lg_a => lg_a, dbg_pc => pc);

  phm : entity work.tb_mcu_phasemon generic map (LOG => LOG & ".phases") port map (clk => clk, fin => done);

  -- the memory: ROM, RAM, nothing (the header); the read data from the clock behind the address
  bus_din <= din_m;
  memp : process
    file fi : text;
    variable ln : line;
    variable b : std_logic_vector(7 downto 0);
    variable a : natural;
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
      exit when done;
      a := to_integer(bus_a);
      if a < 16#E000# then din_m <= mem(a); else din_m <= x"FF"; end if;
      if bus_wr = '1' and a >= 16#C000# and a < 16#E000# then mem(a) := bus_dout; end if;
    end loop;
    wait;
  end process;

  -- the serial sender (RXF)
  snd : process
    file fr : text;
    variable ln : line;
    variable n : integer;
    variable bt : std_logic_vector(7 downto 0);
    variable ok : boolean;
    procedure periods(k : natural) is
    begin
      for i in 1 to k loop
        wait until rising_edge(clk) and xtal = '1';
      end loop;
    end procedure;
  begin
    file_open(fr, RXF, read_mode);
    while not endfile(fr) loop
      readline(fr, ln);
      read(ln, n, ok);
      next when not ok or n < 0;
      if nrx_s < n then wait until nrx_s >= n; end if;
      periods(GAP);
      loop
        hread(ln, bt, ok);
        exit when not ok;
        rxd <= '0'; periods(BITX);
        for i in 0 to 7 loop
          rxd <= bt(i);
          periods(BITX);
        end loop;
        rxd <= '1'; periods(BITX);
      end loop;
    end loop;
    wait;
  end process;

  -- the serial receiver on TxD (P24's pin): the middle of each bit
  rcv : process
    file fl : text open write_mode is LOG;
    variable l : line;
    variable bv : unsigned(7 downto 0);
    variable cnt : natural := 0;
    procedure periods(k : natural) is
    begin
      for i in 1 to k loop
        wait until rising_edge(clk) and xtal = '1';
      end loop;
    end procedure;
    function hx(v : std_logic_vector(7 downto 0)) return string is
      constant H : string(1 to 16) := "0123456789ABCDEF";
    begin
      return H(to_integer(unsigned(v(7 downto 4))) + 1) & H(to_integer(unsigned(v(3 downto 0))) + 1);
    end function;
    variable reason : line;
  begin
    wait until reset_n = '1';
    loop
      wait until rising_edge(clk) and (pin(2)(4) = '0' or t >= NST or cnt >= NRX);
      exit when t >= NST or cnt >= NRX;
      periods(BITX / 2);
      if pin(2)(4) = '0' then
        for i in 0 to 7 loop
          periods(BITX);
          bv(i) := pin(2)(4);
        end loop;
        periods(BITX);
        if pin(2)(4) = '1' then write(l, string'("R ")); else write(l, string'("X ")); end if;
        write(l, integer'image(t) & " " & hx(std_logic_vector(bv)));
        writeline(fl, l);
        cnt := cnt + 1;
        nrx_s <= cnt;
        wait until pin(2)(4) = '1' or t >= NST;
      end if;
    end loop;
    if cnt >= NRX then
      periods(BITX * 12);
      write(reason, string'("rx"));
    else
      write(reason, string'("nst"));
    end if;
    write(l, string'("PINS"));
    for i in 0 to 3 loop write(l, " " & hx(pout(i)) & " " & hx(poe(i))); end loop;
    writeline(fl, l);
    write(l, string'("END ") & integer'image(t) & " " & reason.all);
    writeline(fl, l);
    done <= true;
    wait;
  end process;
end architecture;
