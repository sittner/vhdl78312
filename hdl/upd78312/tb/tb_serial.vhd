-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The serial interface alone (hdl/upd78312/README.md 9.5): self-checking against expectations derived from the
-- manual's statements and cpu.md 6.8, each named with its page. One state = two clocks (H, then S); the time base
-- TBC counts states. Times: e = the number of the S edge (a register loaded "at S e"), hs = the half-state edge (the
-- clock edge; S edge e is hs 2e, the H before it 2e - 1). The SFR port as the core drives it (README 1.4): a write's
-- data state is the whole state that ends at the S edge that takes it; a read's data state likewise, its byte taken
-- at the state's H. Writes one line per check into LOG and the summary line "tb_serial: n / m checks pass".
--   MO = the generic MANUAL_ONLY (the run with the manual-only functions on checks the taps n = 2 ... 7 and the
--   I/O-mode reception; the run with them off checks that the taps n >= 2 give no clock).
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;

entity tb_serial is
  generic (MO : boolean := false; LOG : string := "serial.log");
end entity;

architecture sim of tb_serial is
  signal clk : std_logic := '0';
  signal ph : std_logic := '0';
  signal s_ce, h_ce : std_logic;
  signal rst : std_logic := '1';
  signal tbc : unsigned(19 downto 0) := (others => '0');
  signal e, hs : natural := 0;
  signal p_a : unsigned(7 downto 0) := x"00";
  signal p_wd : unsigned(15 downto 0) := x"0000";
  signal p_we, p_wide, p_re : std_logic := '0';
  signal rd : unsigned(15 downto 0);
  signal sef, srf, stf, txd, sck, rclk, rclk_oe : std_logic;
  signal rxd, cts : std_logic := '1';
  signal done : boolean := false;
  -- the monitors: request counts and the S edge of the last of each; TxD / /SCK / rclk edges (hs, level)
  signal n_sef, n_srf, n_stf, l_sef, l_srf, l_stf : natural := 0;
  type ev_t is array (0 to 4095) of natural;
  type lv_t is array (0 to 4095) of std_logic;
  shared variable tx_t, sk_t : ev_t;
  shared variable tx_v, sk_v : lv_t;
  signal n_tx, n_sk : natural := 0;
  signal txd_d, sck_d : std_logic := '1';
begin
  clk <= not clk after 5 ns when not done;
  s_ce <= ph;
  h_ce <= not ph;
  cp : process (clk)
  begin
    if rising_edge(clk) then
      ph <= not ph;
      hs <= hs + 1;
      if s_ce = '1' then e <= e + 1; tbc <= tbc + 1; end if;
    end if;
  end process;

  dut : entity work.upd78312_serial
    generic map (MANUAL_ONLY => MO)
    port map (clk => clk, rst => rst, state_ce => s_ce, h_ce => h_ce, tbc => tbc(6 downto 0), p_a => p_a, p_wd => p_wd,
              p_we => p_we, p_wide => p_wide, p_re => p_re, rd => rd, sef => sef, srf => srf, stf => stf, rxd => rxd,
              cts => cts, txd => txd, sck => sck, rclk => rclk, rclk_oe => rclk_oe);

  -- the requests are taken at S (README 1.4): counted at the S edge with the pulse high
  mon : process (clk)
  begin
    if rising_edge(clk) then
      if s_ce = '1' then
        if sef = '1' then n_sef <= n_sef + 1; l_sef <= e + 1; end if;
        if srf = '1' then n_srf <= n_srf + 1; l_srf <= e + 1; end if;
        if stf = '1' then n_stf <= n_stf + 1; l_stf <= e + 1; end if;
      end if;
    end if;
  end process;
  -- pin edges: the half-state edge after which the new level shows
  pins : process (clk)
  begin
    if falling_edge(clk) then
      txd_d <= txd; sck_d <= sck;
      if txd /= txd_d and n_tx < 4096 then tx_t(n_tx) := hs; tx_v(n_tx) := txd; n_tx <= n_tx + 1; end if;
      if sck /= sck_d and n_sk < 4096 then sk_t(n_sk) := hs; sk_v(n_sk) := sck; n_sk <= n_sk + 1; end if;
    end if;
  end process;

  -- the phase monitor (tools/phasemon.py gen --tb tb_serial): its log beside LOG
  phm : entity work.tb_serial_phasemon generic map (LOG => LOG & ".phases") port map (clk => clk, fin => done);

  main : process
    file fl : text open write_mode is LOG;
    variable l : line;
    variable nok, nall : natural := 0;
    variable v, v2 : unsigned(7 downto 0);
    variable w, t0, k, k2, b, x0, c0, s0, r0 : integer;
    variable ok : boolean;

    procedure chk(c : boolean; nm : string) is
    begin
      nall := nall + 1;
      if c then nok := nok + 1; write(l, string'("ok   ") & nm); else write(l, string'("FAIL ") & nm); end if;
      writeline(fl, l);
    end procedure;
    procedure next_s is   -- returns just after the next S edge, e = its number
    begin
      wait until rising_edge(clk) and s_ce = '1';
      wait for 1 ns;
    end procedure;
    procedure states(n : natural) is
    begin
      for i in 1 to n loop next_s; end loop;
    end procedure;
    -- an SFR write: returns the S edge that took it
    procedure wr(a : natural; d : natural; we : out integer) is
    begin
      next_s;
      p_a <= to_unsigned(a, 8); p_wd <= to_unsigned(d, 16); p_we <= '1';
      next_s;
      we := e;                     -- the S edge that took the write
      p_we <= '0';
    end procedure;
    procedure wr(a : natural; d : natural) is
      variable dummy : integer;
    begin
      wr(a, d, dummy);
    end procedure;
    procedure rdb(a : natural; d : out unsigned(7 downto 0)) is
    begin
      next_s;
      p_a <= to_unsigned(a, 8); p_re <= '1';
      wait until rising_edge(clk) and h_ce = '1';
      d := rd(7 downto 0);
      next_s;
      p_re <= '0';
    end procedure;
    -- RxD for the state that ends at S edge `at` (call just after S edge at - 1)
    procedure rx_at(vv : std_logic) is
    begin
      rxd <= vv;
    end procedure;
    -- send a frame on RxD with a bit of tb clocks (2 per state), the start edge now (just after an S edge)
    procedure send(d : unsigned(7 downto 0); nd : natural; par : integer; nstop : natural; tclk : natural) is
      variable p : std_logic := '0';
      procedure bitv(vv : std_logic) is
      begin
        rxd <= vv;
        for i in 1 to tclk loop wait until rising_edge(clk); end loop;
      end procedure;
    begin
      bitv('0');
      for i in 0 to nd - 1 loop bitv(d(i)); p := p xor d(i); end loop;
      if par = 0 then bitv(not p); elsif par = 1 then bitv(p); elsif par = 2 then bitv(p); end if;  -- 0 odd 1 even
      for i in 1 to nstop loop bitv('1'); end loop;
    end procedure;
    -- decode the TxD edges from index i0 as asynchronous frames with a bit of tb (half-state) units bt: the level at
    -- the middle of each bit; returns the data byte
    impure function tx_level(t : natural) return std_logic is
      variable lv : std_logic := '1';
    begin
      for i in 0 to n_tx - 1 loop
        if tx_t(i) <= t then lv := tx_v(i); end if;
      end loop;
      return lv;
    end function;
    impure function sk_level(t : natural) return std_logic is
      variable lv : std_logic := '1';
    begin
      for i in 0 to n_sk - 1 loop
        if sk_t(i) <= t then lv := sk_v(i); end if;
      end loop;
      return lv;
    end function;
    -- a TxD falling edge exactly at half-state t
    impure function has_fall(tt : natural) return boolean is
    begin
      for i in 0 to n_tx - 1 loop
        if tx_t(i) = tt and tx_v(i) = '0' then return true; end if;
      end loop;
      return false;
    end function;
    -- the index of the first TxD falling edge at or after half-state t
    impure function tx_fall(t : natural) return integer is
    begin
      for i in 0 to n_tx - 1 loop
        if tx_t(i) >= t and tx_v(i) = '0' then return tx_t(i); end if;
      end loop;
      return -1;
    end function;
    -- check one transmitted frame from its start edge ts (hs), bit bt (hs): start low, the data LSB first, parity,
    -- stop bits high; returns the number of bit levels that differ
    impure function frame_err(ts, bt : natural; d : unsigned(7 downto 0); nd : natural; par : integer;
                              nstop : natural) return natural is
      variable n, j : natural := 0;
      variable p : std_logic := '0';
    begin
      if tx_level(ts + bt / 2) /= '0' then n := n + 1; end if;
      j := 1;
      for i in 0 to nd - 1 loop
        if tx_level(ts + j * bt + bt / 2) /= d(i) then n := n + 1; end if;
        p := p xor d(i); j := j + 1;
      end loop;
      if par = 0 then
        if tx_level(ts + j * bt + bt / 2) /= not p then n := n + 1; end if; j := j + 1;
      elsif par = 1 then
        if tx_level(ts + j * bt + bt / 2) /= p then n := n + 1; end if; j := j + 1;
      end if;
      for i in 1 to nstop loop
        if tx_level(ts + j * bt + bt / 2) /= '1' then n := n + 1; end if; j := j + 1;
      end loop;
      -- no edge inside a bit: every edge between ts and the frame's end lies on a bit boundary
      for i in 0 to n_tx - 1 loop
        if tx_t(i) > ts and tx_t(i) < ts + j * bt and (tx_t(i) - ts) mod bt /= 0 then n := n + 1; end if;
      end loop;
      return n;
    end function;
    -- the receiver's sampling instants (cpu.md 6.8: bit k at (4k + 6) G states behind the low sample at n = 0):
    -- RxD is the bit's value only in the state that ends at its sample edge, the opposite in the states around it
    procedure rx_exact(lw : integer; g : natural; d : unsigned(7 downto 0); nd : natural; par : integer;
                       stopv : std_logic; shift : integer) is
      variable ee, kk : integer;
      variable p : std_logic := '0';
      type smp_t is array (0 to 12) of integer;
      type val_t is array (0 to 12) of std_logic;
      variable se : smp_t;
      variable sv : val_t;
      variable ns : natural := 0;
    begin
      -- the samples: the start check at + 2G, the bits at + (4k + 6) G, the stop bit
      se(0) := lw + 2 * g; sv(0) := '0'; ns := 1;
      for i in 0 to nd - 1 loop se(ns) := lw + (4 * i + 6) * g; sv(ns) := d(i); p := p xor d(i); ns := ns + 1; end loop;
      if par >= 0 then
        se(ns) := lw + (4 * nd + 6) * g;
        if par = 0 then sv(ns) := not p; else sv(ns) := p; end if;
        ns := ns + 1;
      end if;
      se(ns) := lw + (4 * (ns - 1) + 6) * g; sv(ns) := stopv; ns := ns + 1;
      -- drive: from the state ending at lw (low: the low sample) to the stop sample + 1
      while e < lw - 1 loop next_s; end loop;
      rxd <= '0';                          -- the state ending at lw: low (the low sample)
      next_s;
      ee := lw + 1;
      while ee <= se(ns - 1) + 1 loop
        -- the value of the nearest sample: its own at its edge + shift, the opposite next to it
        kk := 0;
        for i in 0 to ns - 1 loop
          if abs (se(i) + shift - ee) < abs (se(kk) + shift - ee) then kk := i; end if;
        end loop;
        if ee = se(kk) + shift then rxd <= sv(kk); else rxd <= not sv(kk); end if;
        if kk = 0 and ee < se(0) + shift then rxd <= '0'; end if;   -- the start bit before its check
        next_s;
        ee := ee + 1;
      end loop;
      rxd <= '1';
    end procedure;
  begin
    -- /RESET
    states(4);
    rst <= '0';
    next_s;
    ------------------------------------------------------------------------------------------------------------------
    -- reset values [M p.74, p.151, p.153]: SCM 00H, SCC 00H, BRG 00H
    rdb(16#50#, v); chk(v = x"00", "reset: SCM = 00H [M p.74, p.151]");
    rdb(16#52#, v); chk(v = x"00", "reset: SCC = 00H [M p.74, p.153]");
    rdb(16#53#, v); chk(v = x"00", "reset: BRG = 00H [M p.74]");
    rdb(16#57#, v); chk(v = x"FF", "TxB is write-only: reads FFH [M p.74; cpu.md 8 item 25]");
    chk(txd = '1' and sck = '1', "reset: TxD, /SCK high (mark) [M p.158, p.147]");
    -- SCC's bits 7 - 3 read 0 [M p.153]; SCM / BRG read back
    wr(16#52#, 16#FF#); rdb(16#52#, v); chk(v = x"07", "SCC bits 7 - 3 read 0 [M p.153]");
    wr(16#52#, 0);
    wr(16#53#, 16#A5#); rdb(16#53#, v); chk(v = x"A5", "BRG reads back [M p.74]");
    ------------------------------------------------------------------------------------------------------------------
    -- transmission, 8N1, n = 0, G = 48 (the test board's 31 250 baud at 6 MHz [M p.154]: 4G = 192 states per bit)
    -- TxB written first, then TXRDY with /CTS low: no STF at the enable (TxB full) [M p.158 (iii)]
    cts <= '0';
    wr(16#50#, 16#09#);                                   -- asynchronous, CL = 8, TXRDY = 0, RXE = 0
    wr(16#57#, 16#A5#);
    wr(16#50#, 16#89#);                                   -- TXRDY = 1
    k := n_stf;
    states(3);
    chk(n_stf = k, "TxB full: enabling the transmitter sets no STF [M p.158 (iii)]");
    x0 := n_tx;
    k := n_stf;
    wr(16#53#, 48, w);                                    -- the BRG write: the dividers cleared (cpu.md 6.8)
    k2 := 0;
    while n_stf = k and k2 < 20000 loop next_s; k2 := k2 + 1; end loop;   -- bounded: a design without STF fails
    s0 := l_stf;
    -- back to back: TxB written behind STF goes at the middle of the stop bit; the next start bit follows the stop
    -- bit without a gap [M p.159]
    wr(16#57#, 16#3C#);
    states(4 * 48 * 24);
    -- the generator's outputs at w + 2G j (the input clock every second state from w + 2, G of them per output):
    -- 1st (w + 2G) a boundary, 2nd (w + 4G) the middle that moves TxB, 3rd (w + 6G) the start bit's boundary; TxD
    -- SER_TXD_DELAY = 3 states behind, at the H (README 9.3)
    t0 := 2 * (w + 6 * 48 + 3) + 1;
    chk(n_tx > x0 and tx_t(x0) = t0 and tx_v(x0) = '0',
        "BRG write -> start bit: TxD falls at hs 2 (w + 6G + 3) + 1 (cpu.md 6.8: first output a boundary, the transfer at the middle, TxD 3 states behind)");
    chk(s0 = w + 4 * 48 + 6, "STF 6 states behind the middle output that moved TxB (cpu.md 6.8 [C: A30])");
    chk(frame_err(t0, 2 * 4 * 48, x"A5", 8, -1, 1) = 0, "8N1 frame A5H: start, LSB first, stop; bit = 4G states [M p.154, p.159]");
    c0 := t0 + 2 * 10 * 4 * 48;
    chk(has_fall(c0) and tx_level(c0 - 1) = '1', "back to back: the next start bit 10 bits behind the first (no mark between) [M p.159]");
    chk(frame_err(c0, 2 * 4 * 48, x"3C", 8, -1, 1) = 0, "8N1 frame 3CH");
    -- the request's position: the middle of the first frame's stop bit + 6 states (cpu.md 6.8)
    chk(l_stf = (t0 - 1) / 2 - 3 + 9 * 4 * 48 + 2 * 48 + 6,
        "STF of the back-to-back transfer: the stop bit's middle output + 6 states");
    -- TXRDY = 0 with TxB empty, then 1: STF at once (cpu.md 6.8; [M p.158 (i)])
    wr(16#50#, 16#09#);
    k := n_stf;
    wr(16#50#, 16#89#, w);
    next_s; next_s;
    chk(n_stf = k + 1 and l_stf = w + 1, "TXRDY set with TxB empty: STF in the state behind the write (cpu.md 6.8)");
    -- /CTS high: transmission disabled; TxB kept; /CTS low: transmitted [M p.149, p.158]
    cts <= '1';
    states(4 * 48 * 2);
    x0 := n_tx;
    wr(16#57#, 16#81#);
    states(4 * 48 * 3);
    chk(n_tx = x0, "/CTS high: TxB not transmitted [M p.149]");
    k := n_stf;
    cts <= '0';
    states(4 * 48 * 12);
    chk(n_tx > x0 and frame_err(tx_t(x0), 2 * 4 * 48, x"81", 8, -1, 1) = 0, "/CTS low: TxB transmitted [M p.158 (iii)]");
    chk(n_stf = k + 1, "/CTS low: STF once, at the transfer");
    -- TXRDY cleared during a frame: the frame is completed, a full TxB is kept [M p.159]
    x0 := n_tx;
    wr(16#57#, 16#55#);
    w := 0;
    k2 := 0;
    while n_tx = x0 and k2 < 20000 loop next_s; k2 := k2 + 1; end loop;   -- the start bit (bounded)
    wr(16#57#, 16#66#);
    wr(16#50#, 16#09#);                                   -- TXRDY = 0
    states(4 * 48 * 24);
    chk(frame_err(tx_t(x0), 2 * 4 * 48, x"55", 8, -1, 1) = 0 and n_tx - x0 <= 10,
        "TXRDY = 0 during a frame: the frame ends, the next byte waits in TxB [M p.159]");
    x0 := n_tx;
    wr(16#50#, 16#89#);
    states(4 * 48 * 12);
    chk(n_tx > x0 and frame_err(tx_t(x0), 2 * 4 * 48, x"66", 8, -1, 1) = 0, "TXRDY = 1 again: the kept byte goes [M p.159]");
    ------------------------------------------------------------------------------------------------------------------
    -- every format (SCM: PEN 5, EP 4, CL 3, SL 2 [M p.151]), n = 0, G = 3 (bit 12 states)
    wr(16#53#, 3);
    for f in 0 to 15 loop
      wr(16#50#, 16#01# + f * 4);                         -- TXRDY = 0, the format
      states(12 * 14);
      x0 := n_tx;
      wr(16#57#, 16#C9#);
      wr(16#50#, 16#81# + f * 4);
      states(12 * 14);
      b := 7 + (f / 2) mod 2;                             -- CL
      k := -1;
      if (f / 8) mod 2 = 1 then k := (f / 4) mod 2; end if; -- PEN: EP 1 even, 0 odd
      chk(n_tx > x0 and frame_err(tx_t(x0), 2 * 12, x"C9", b, k, 1 + f mod 2) = 0,
          "format SCM = " & integer'image(16#81# + f * 4) & ": start, " & integer'image(b) & " data bits LSB first, parity, stop [M p.149, p.159]");
    end loop;
    -- the stop bits' count: back to back with SL = 1 the next start bit is 2 stop bits behind
    wr(16#50#, 16#0D#);
    states(12 * 14);
    x0 := n_tx;
    k := n_stf;
    wr(16#57#, 16#C9#);
    wr(16#50#, 16#8D#);
    k2 := 0;
    while n_stf = k and k2 < 20000 loop next_s; k2 := k2 + 1; end loop;   -- bounded: a design without STF fails
    wr(16#57#, 16#00#);
    states(12 * 26);
    c0 := tx_t(x0) + 2 * 12 * 11;
    chk(has_fall(c0) and tx_level(c0 - 1) = '1' and tx_level(c0 - 24) = '1', "SL = 1, back to back: start to start 11 bits (1 + 8 + 2) [M p.151, p.159]");
    -- 7 bits: the MSB of TxB is not sent [M p.159 Remarks]
    wr(16#50#, 16#01#);
    states(12 * 12);
    x0 := n_tx;
    wr(16#57#, 16#FF#);
    wr(16#50#, 16#81#);
    states(12 * 12);
    c0 := tx_t(x0);
    chk(tx_level(c0 + 2 * 12 * 8 + 12) = '1' and frame_err(c0, 24, x"7F", 7, -1, 1) = 0,
        "CL = 0: seven bits, the eighth slot is the stop bit [M p.159]");
    ------------------------------------------------------------------------------------------------------------------
    -- the baud rate generator's division: bit = 2^(n+2) G states [M p.154]; n = 1 is TBC0's fall (cpu.md 6.8)
    for n in 0 to 7 loop
      for gi in 0 to 1 loop
        if gi = 0 then k := 1; else k := 5; end if;
        if n = 0 and gi = 1 then k := 255; end if;
        wr(16#50#, 16#09#);
        wr(16#52#, n);
        wr(16#53#, k);
        states(2 ** (n + 2) * k * 2);
        x0 := n_tx;
        wr(16#57#, 16#5A#);
        wr(16#50#, 16#89#);
        b := 2 ** (n + 2) * k;
        if n <= 1 or MO then
          states(b * 13);
          chk(n_tx > x0 and frame_err(tx_t(x0), 2 * b, x"5A", 8, -1, 1) = 0,
              "n = " & integer'image(n) & ", G = " & integer'image(k) & ": bit = 2^(n+2) G = " & integer'image(b) & " states [M p.154]");
        else
          states(4 * k * 2 ** 3 * 13);
          chk(n_tx = x0, "n = " & integer'image(n) & " with the manual-only functions off: no input clock (README 9.2)");
        end if;
      end loop;
    end loop;
    wr(16#50#, 16#09#);
    wr(16#52#, 0);
    ------------------------------------------------------------------------------------------------------------------
    -- reception, n = 0: the sampling instants (cpu.md 6.8: a low sample starts; the start bit checked at + 2G; bit k
    -- at (4k + 6) G; the stop bit sampled once; SRF / SEF 3 states behind it)
    for gi in 0 to 1 loop
      if gi = 0 then k := 48; else k := 3; end if;
      for sh in -1 to 1 loop
        wr(16#50#, 16#09#);                               -- RXE = 0: no frame left running
        wr(16#50#, 16#49#);                               -- RXE = 1, 8N1
        wr(16#53#, k, w);                                 -- the divider cleared: input clocks at w + 2, w + 4 ...
        rdb(16#56#, v);                                   -- RxB read: not full
        r0 := n_srf; c0 := n_sef;
        b := w + 2 * ((e + 8 - w) / 2);                   -- an input clock edge ahead (w + 2j)
        rx_exact(b, k, x"B4", 8, -1, '1', sh);
        states(8);
        rdb(16#56#, v);
        write(l, string'("  rx g ") & integer'image(k) & " sh " & integer'image(sh) & " b " & integer'image(b) & " v " & integer'image(to_integer(v)) & " srf " & integer'image(n_srf - r0) & " at " & integer'image(l_srf) & " sef " & integer'image(n_sef - c0));
        writeline(fl, l);
        if sh = 0 then
          chk(v = x"B4" and n_srf = r0 + 1 and n_sef = c0 and l_srf = b + 38 * k + 3,
              "G = " & integer'image(k) & ": each bit read only in the state of its sample edge (4k + 6) G; SRF at the stop sample + 3 (cpu.md 6.8)");
        else
          chk(v /= x"B4" or n_sef /= c0,
              "G = " & integer'image(k) & ": the bits held only " & integer'image(sh) & " state off their sample edges are not read");
        end if;
        states(4 * k * 2);
      end loop;
    end loop;
    -- the start bit's check: a low pulse shorter than half a bit is no start [M p.160]; the receiver idles again
    wr(16#50#, 16#09#);
    wr(16#50#, 16#49#);
    wr(16#53#, 48, w);
    rdb(16#56#, v);
    r0 := n_srf; c0 := n_sef;
    next_s;
    rxd <= '0'; states(2 * 48 - 2); rxd <= '1';           -- low for 2G - 2 states: high at the check (+ 2G)
    states(4 * 48 * 12);
    chk(n_srf = r0 and n_sef = c0, "a low pulse of less than half a bit: no frame, no request [M p.160]");
    next_s;
    send(x"5A", 8, -1, 1, 2 * 4 * 48);
    states(4 * 48);
    rdb(16#56#, v);
    chk(v = x"5A" and n_srf = r0 + 1, "behind the rejected pulse a frame is received");
    -- the tolerance (cpu.md 6.8's sampling at (4k + 6) G from the low sample, the edge on an input clock): a sender's
    -- bit T' is accepted while the stop sample at 38G lies in the stop bit: 9 T' <= 38 G < 10 T', i.e. for G = 48
    -- (4G = 192 states) T' from 183 to 202 states (-4.7 % ... +5.2 %)
    for ti in 0 to 3 loop
      case ti is
        when 0 => b := 202; when 1 => b := 203; when 2 => b := 183; when others => b := 182;
      end case;
      wr(16#53#, 48, w);
      rdb(16#56#, v);
      r0 := n_srf; c0 := n_sef;
      while (e + 1 - w) mod 2 /= 0 loop next_s; end loop; -- the start edge in the state that ends on an input clock
      send(x"35", 8, -1, 1, 2 * b);                       -- MSB 0: a sample one bit early sees a low "stop bit"
      rxd <= '0';                                         -- a start bit behind it: a sample one bit late sees it
      states(8);
      rxd <= '1';
      if ti = 0 or ti = 2 then
        rdb(16#56#, v);
        chk(n_sef = c0 and n_srf = r0 + 1 and v = x"35",
            "T' = " & integer'image(b) & " states (4G = 192): received without error (cpu.md 6.8)");
      else
        chk(n_sef = c0 + 1, "T' = " & integer'image(b) & " states: beyond the tolerance, a framing error (SEF) [M p.160]");
      end if;
      states(4 * 48 * 2);
      wr(16#50#, 16#09#); wr(16#50#, 16#49#);             -- RXE 0 / 1: the receiver idle
      states(4 * 48 * 12);
    end loop;
    -- the errors [M p.160; cpu.md 6.8]: overrun (RxB not read: SRF and SEF, the new byte kept), framing (a low stop
    -- bit), parity; RxB is loaded and SRF set every time
    wr(16#53#, 3);
    rdb(16#56#, v);
    r0 := n_srf; c0 := n_sef;
    next_s; send(x"11", 8, -1, 1, 24); rxd <= '1'; states(20);
    next_s; send(x"22", 8, -1, 1, 24); rxd <= '1'; states(20);
    rdb(16#56#, v);
    chk(n_srf = r0 + 2 and n_sef = c0 + 1 and v = x"22", "overrun: SRF and SEF, RxB holds the new byte (cpu.md 6.8 [C: P6])");
    r0 := n_srf; c0 := n_sef;
    next_s; send(x"33", 8, -1, 0, 24); rxd <= '0'; states(8); rxd <= '1'; states(20);
    rdb(16#56#, v);
    chk(n_srf = r0 + 1 and n_sef = c0 + 1 and v = x"33", "framing error (low stop bit): SRF, SEF, RxB loaded [M p.160]");
    states(40);
    wr(16#50#, 16#69#);                                   -- PEN = 1, EP = 0: odd parity
    rdb(16#56#, v);
    r0 := n_srf; c0 := n_sef;
    next_s; send(x"07", 8, 0, 1, 24); rxd <= '1'; states(20);
    rdb(16#56#, v);
    chk(n_srf = r0 + 1 and n_sef = c0 and v = x"07", "odd parity right: no error [M p.149, p.160]");
    next_s; send(x"07", 8, 1, 1, 24); rxd <= '1'; states(20);
    rdb(16#56#, v);
    chk(n_srf = r0 + 2 and n_sef = c0 + 1 and v = x"07", "odd parity wrong: SEF [M p.160]");
    wr(16#50#, 16#79#);                                   -- EP = 1: even
    rdb(16#56#, v);
    r0 := n_srf; c0 := n_sef;
    next_s; send(x"07", 8, 1, 1, 24); rxd <= '1'; states(20);
    rdb(16#56#, v);
    chk(n_srf = r0 + 1 and n_sef = c0 and v = x"07", "even parity right: no error");
    -- 7 bits: RxB's MSB 0 [M p.161]; two stop bits: one is sampled (cpu.md 6.8 [C: B11])
    wr(16#50#, 16#45#);                                   -- CL = 0, SL = 1
    rdb(16#56#, v);
    r0 := n_srf; c0 := n_sef;
    next_s; send(x"FF", 7, -1, 1, 24); rxd <= '0'; states(4); rxd <= '1'; states(40);
    rdb(16#56#, v);
    chk(v = x"7F" and n_srf = r0 + 1, "seven bits: RxB = 0 & the seven [M p.161]");
    chk(n_sef = c0, "SL = 1: a low second stop bit is not checked (cpu.md 6.8 [C: B11])");
    wr(16#50#, 16#09#); states(4); wr(16#50#, 16#49#);
    rdb(16#56#, v);
    -- RXE = 0 during a frame drops it; RXE = 1 again: a low level starts a frame (cpu.md 6.8 [C: A34])
    r0 := n_srf;
    next_s;
    rxd <= '0'; states(24 * 4);
    wr(16#50#, 16#09#);
    states(24 * 6); rxd <= '1'; states(24 * 2);
    chk(n_srf = r0, "RXE = 0 during a frame: no SRF [M p.149]");
    wr(16#50#, 16#49#);
    next_s; send(x"9C", 8, -1, 1, 24); rxd <= '1'; states(20);
    rdb(16#56#, v);
    chk(n_srf = r0 + 1 and v = x"9C", "RXE = 1 again: the next frame is received");
    ------------------------------------------------------------------------------------------------------------------
    -- I/O interface mode, transmission [M p.161 - 162; cpu.md 6.8 A35]: MSB first, /SCK low in a bit's first half,
    -- TxD changes at /SCK's fall; /SCK high in the asynchronous mode [M p.147]
    chk(sck = '1', "asynchronous mode: /SCK high [M p.147]");
    wr(16#50#, 16#00#);                                   -- I/O mode, TXE = 0
    wr(16#53#, 3);
    states(30);
    x0 := n_tx; s0 := n_sk;
    wr(16#57#, 16#B1#);
    wr(16#50#, 16#80#, w);                                -- TXE = 1
    states(12 * 20);
    ok := n_sk - s0 = 16;
    v := x"00";
    for i in 0 to 7 loop
      if s0 + 2 * i + 1 < n_sk then
        ok := ok and sk_v(s0 + 2 * i) = '0' and sk_v(s0 + 2 * i + 1) = '1' and
              sk_t(s0 + 2 * i + 1) - sk_t(s0 + 2 * i) = 12 and tx_level(sk_t(s0 + 2 * i)) = tx_level(sk_t(s0 + 2 * i + 1));
        v(7 - i) := tx_level(sk_t(s0 + 2 * i + 1));
      end if;
    end loop;
    chk(ok and v = x"B1", "I/O mode: eight /SCK pulses low for 2G states, TxD MSB first, stable across /SCK's rise [M p.162]");
    ok := true;
    for i in x0 to n_tx - 1 loop
      if tx_t(i) < sk_t(n_sk - 1) then
        k := 0;
        for j in s0 to n_sk - 1 loop
          if sk_t(j) = tx_t(i) and sk_v(j) = '0' then k := 1; end if;
        end loop;
        ok := ok and k = 1;
      end if;
    end loop;
    chk(ok, "I/O mode: TxD changes at /SCK's fall (cpu.md 6.8)");
    ------------------------------------------------------------------------------------------------------------------
    -- I/O interface mode, reception (the manual only [M p.150, p.162]): external clock on /CTS (RSCK = 0), 8 rises,
    -- MSB first; internal clock (RSCK = 1): TSK gives eight clocks on /CTS
    if MO then
      wr(16#50#, 16#40#);                                 -- RXE = 1, RSCK = 0
      rdb(16#56#, v);
      r0 := n_srf;
      v2 := x"C3";
      for i in 7 downto 0 loop
        cts <= '0'; rxd <= v2(i); states(4); cts <= '1'; states(4);
      end loop;
      states(6);
      rdb(16#56#, v);
      chk(v = x"C3" and n_srf = r0 + 1, "I/O mode, external clock: eight rises on /CTS give RxB, SRF [M p.162]");
      chk(rclk_oe = '0', "I/O mode, RSCK = 0: /CTS is an input");
      wr(16#50#, 16#44#);                                 -- RSCK = 1
      chk(rclk_oe = '1', "I/O mode, RSCK = 1: /CTS drives the receive clock [M p.88]");
      rxd <= '1';
      wr(16#50#, 16#4C#);                                 -- TSK
      states(12 * 10);
      rdb(16#56#, v);
      chk(v = x"FF" and n_srf = r0 + 2, "I/O mode, internal clock: TSK gives eight clocks, RxB, SRF [M p.150]");
    end if;
    ------------------------------------------------------------------------------------------------------------------
    write(l, string'("tb_serial: ") & integer'image(nok) & " / " & integer'image(nall) & " checks pass");
    writeline(fl, l);
    done <= true;
    wait;
  end process;
end architecture;
