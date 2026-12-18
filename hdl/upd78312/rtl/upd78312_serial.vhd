-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312's serial interface (hdl/upd78312/README.md 9; [M] = the user's manual, PDF pages): asynchronous mode and
-- I/O interface mode [M p.146 - 164], the baud rate generator [M p.154 - 157], the three requests SEF / SRF / STF
-- [M p.163 - 164], with the rules measured on the chip (cpu.md 6.8). Every register loads at S (state_ce) but the
-- three pin registers TxD, /SCK and the receive clock, which load at H. The pins are the units' internal signals: the
-- port unit puts them on P24 - P27 in control mode (Figure 4-7, [M p.88]).
--   SFRs: SCM FF50H, SCC FF52H, BRG FF53H, RxB FF56H (read), TxB FF57H (write) [M p.74, p.151 - 153]; reset 00H, RxB
--   undefined (here 00H), TxB empty [M p.159].
--   The clock: the selector (SCC PRS: fCLK, or TBC0 ... TBC6's fall) and a divider by two give the input clock
--   ("Start Bit Sampling", Figure 4-50 [M p.155]); each generator (transmission, reception) counts G input clocks
--   (BRG; G = 0 counts 256 [O]) and its divider by two alternates a boundary and a middle output: one bit is
--   2^(n+2) G states [M p.154]. A BRG write reloads the transmission generator and clears both dividers; the time
--   base runs on, and the first output behind the write is a boundary (cpu.md 6.8).
--   Transmission: TxB moves into the shift register at a middle output when TxB is full, the transmitter is enabled
--   and the shift register is idle or in its last bit; the start bit (I/O mode: the first bit) begins at the next
--   boundary; STF is set SER_STF_DELAY states behind that middle output; enabling the transmitter with TxB empty sets
--   STF at once [M p.158 - 159; cpu.md 6.8]. TxD and /SCK follow the generator by SER_TXD_DELAY states (and the pin
--   register's H). Asynchronous enable: TXRDY = 1 and /CTS low [M p.149]; I/O: TXE = 1 [M p.150].
--   Reception, asynchronous: RxD is sampled at each input clock; while idle a low sample starts the reception
--   generator; its first output (a middle) checks the start bit (high: back to idle), every bit is sampled at its
--   middle; at the stop bit's sample (one stop bit whatever SL is) RxB is loaded and SRF is set, with SEF for a low
--   stop bit, a parity error or RxB not read since its last load (the new byte is kept), SER_RX_DELAY states later;
--   RXE = 0 drops a running frame [M p.160 - 161; cpu.md 6.8].
--   Functions known from the manual only (generic MANUAL_ONLY, cpu.md 7, open-questions.md 12; off by
--   default): the clock taps n = 2 ... 7 (off: the generators get no input clock) and the I/O-mode reception
--   (external clock on /CTS, the internal clock started by TSK [M p.150, p.162]).
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_periph_pkg.all;

entity upd78312_serial is
  generic (MANUAL_ONLY : boolean := false);
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;                     -- the core's /RESET (S)
    state_ce : in  std_logic;                     -- S
    h_ce     : in  std_logic;                     -- H
    tbc      : in  unsigned(6 downto 0);          -- the time base TBC0 - 6 (S)
    -- the SFR port (README 1.4)
    p_a      : in  unsigned(7 downto 0);
    p_wd     : in  unsigned(15 downto 0);
    p_we     : in  std_logic;
    p_wide   : in  std_logic;
    p_re     : in  std_logic;
    rd       : out unsigned(15 downto 0);         -- FFH in a byte this unit does not hold
    -- the requests' sets (one state, taken at S): reception error, reception complete, transmission complete
    sef, srf, stf : out std_logic;
    -- the internal signals of the pins P24 - P27 (the port unit selects them in control mode)
    rxd      : in  std_logic;                     -- RxD
    cts      : in  std_logic;                     -- /CTS (I/O mode with RSCK = 0: the receive clock input)
    txd      : out std_logic;                     -- TxD
    sck      : out std_logic;                     -- /SCK
    rclk     : out std_logic;                     -- the receive clock out on /CTS (I/O mode, RSCK = 1)
    rclk_oe  : out std_logic
  );
end entity;

architecture rtl of upd78312_serial is
  -- the registers [M p.151 - 153]
  signal scm, brg : unsigned(7 downto 0) := (others => '0');
  signal prs : unsigned(2 downto 0) := (others => '0');
  -- the input clock's divider, the transmission generator (counter, its divider: 0 = the next output is a boundary)
  signal idv, tdv : std_logic := '0';
  signal tcnt : unsigned(7 downto 0) := (others => '0');
  -- transmission
  signal txb, tsr : unsigned(7 downto 0) := (others => '0');
  signal txb_f, tld, tpar : std_logic := '0';
  signal tpos : unsigned(3 downto 0) := (others => '0');    -- the bit in hand: 0 idle, 1 the first (start) bit
  signal tq, sq : std_logic := '1';                         -- TxD / /SCK as the generator makes them
  signal tpipe, spipe, rpipe : std_logic_vector(SER_TXD_DELAY - 1 downto 0) := (others => '1');
  signal txd_r, sck_r, rclk_r : std_logic := '1';           -- the pin registers (H)
  signal en_d : std_logic := '0';
  signal stf_dl : std_logic_vector(SER_STF_DELAY - 1 downto 0) := (others => '0');
  -- reception (the reception generator: counter, divider: 0 = the next output is a middle (asynchronous))
  signal rcnt : unsigned(7 downto 0) := (others => '0');
  signal rdv : std_logic := '0';
  signal rpos : unsigned(3 downto 0) := (others => '0');    -- 0 idle, 1 the start bit, 2 ... the next bits
  signal rsr, rxb : unsigned(7 downto 0) := (others => '0');
  signal rpar, rperr, rxb_f : std_logic := '0';
  signal srf_dl, sef_dl : std_logic_vector(SER_RX_DELAY - 1 downto 0) := (others => '0');
  -- I/O-mode reception (MANUAL_ONLY): the bit count, the external clock's last sample, the internal clock running
  signal rbit : unsigned(3 downto 0) := (others => '0');
  signal cts_d, rion, rq : std_logic := '1';
  -- combinational
  signal async, en, sel, ic, to_p, ro_p, w_brg : std_logic;
  signal tlast : unsigned(3 downto 0);
  signal rstop, rpp : unsigned(3 downto 0);

  function b2l(x : boolean) return std_logic is
  begin
    if x then return '1'; else return '0'; end if;
  end function;
  function rbyte(a : unsigned(7 downto 0); scm_v, brg_v, rxb_v : unsigned(7 downto 0); prs_v : unsigned(2 downto 0))
    return unsigned is
  begin
    case to_integer(a) is
      when 16#50# => return scm_v;
      when 16#52# => return "00000" & prs_v;          -- bits 7 - 3 are 0 [M p.153]
      when 16#53# => return brg_v;
      when 16#56# => return rxb_v;
      when others => return x"FF";                     -- TxB is write-only [M p.74]; no register (cpu.md 8 item 25)
    end case;
  end function;
begin
  async <= scm(0);                                    -- MD0 = 1: asynchronous; 0: I/O interface (MD1 ignored [O]) [M p.148]
  -- the transmitter's enable: TXRDY and /CTS low (asynchronous), TXE (I/O) [M p.149 - 150]
  en <= scm(7) and not cts when async = '1' else scm(7);
  -- the selector [M p.153, Figure 4-49]: fCLK (n = 0, every state), else TBC(n-1)'s fall at the S that ends this state
  selp : process (all)
    variable n : natural range 0 to 7;
    variable ones : std_logic;
  begin
    n := to_integer(prs);
    ones := '1';
    for i in 0 to 6 loop
      if i < n - 1 or i = n - 1 then ones := ones and tbc(i); end if;
    end loop;
    if n = 0 then sel <= '1';
    elsif n = 1 or MANUAL_ONLY then sel <= ones;
    else sel <= '0';                                  -- taps n >= 2: known from the manual only (the header)
    end if;
  end process;
  ic <= sel and idv;                                  -- the divider by two behind the selector
  w_brg <= b2l(sfr_wr(p_a, p_wide, p_we, 16#53#));
  to_p <= ic and b2l(tcnt = 1) and not w_brg;         -- the transmission generator's output in this state
  ro_p <= ic and b2l(rcnt = 1);                       -- the reception generator's
  -- the frame: asynchronous start, 7 / 8 data bits, the parity bit, 1 / 2 stop bits [M p.159]; I/O 8 bits [M p.161]
  rpp <= to_unsigned(9, 4) + unsigned'("000" & scm(3));     -- the parity bit's position: 2 + 7 / 8 (start = 1)
  rstop <= rpp + unsigned'("000" & scm(5));                 -- the (first) stop bit's position (PEN)
  tlast <= to_unsigned(8, 4) when async = '0' else rstop + unsigned'("000" & scm(2));   -- the last bit (SL)

  s_p : process (clk)
    variable b : unsigned(7 downto 0);
    variable np : unsigned(3 downto 0);
  begin
    if rising_edge(clk) then
      if state_ce = '1' and rst = '1' then                   -- /RESET (the core's, an S register), at S
        scm <= (others => '0'); prs <= (others => '0'); brg <= (others => '0');
        idv <= '0'; tdv <= '0'; tcnt <= (others => '0');
        txb_f <= '0'; tld <= '0'; tpos <= (others => '0'); tq <= '1'; sq <= '1';
        tpipe <= (others => '1'); spipe <= (others => '1'); rpipe <= (others => '1');
        en_d <= '0'; stf_dl <= (others => '0');
        rcnt <= (others => '0'); rdv <= '0'; rpos <= (others => '0'); rperr <= '0'; rxb_f <= '0';
        srf_dl <= (others => '0'); sef_dl <= (others => '0');
        rbit <= (others => '0'); cts_d <= '1'; rion <= '0'; rq <= '1';
      elsif state_ce = '1' then                              -- every register at S
        -- the input clock's divider: toggles at each selector pulse (a BRG write clears it)
        if w_brg = '1' then idv <= '0'; elsif sel = '1' then idv <= not idv; end if;
        -- the transmission generator: counts input clocks, reloaded with BRG at its output and by a BRG write
        if w_brg = '1' then
          tcnt <= sfr_wb(p_a, p_wd, 16#53#); tdv <= '0';
        elsif ic = '1' then
          if tcnt = 1 then tcnt <= brg; tdv <= not tdv; else tcnt <= tcnt - 1; end if;
        end if;
        -- transmission: the boundary output starts the next bit
        if to_p = '1' and tdv = '0' then
          if tld = '1' then np := to_unsigned(1, 4);
          elsif tpos = 0 or tpos = tlast then np := (others => '0');
          else np := tpos + 1;
          end if;
          tpos <= np;
          tld <= '0';
          if async = '1' then
            if np = 0 then tq <= '1';                                   -- mark [M p.158]
            elsif np = 1 then tq <= '0'; tpar <= not scm(4);            -- start bit; parity: EP = 1 even [M p.149]
            elsif np < rpp then                                         -- a data bit, LSB first [M p.158]
              tq <= tsr(0); tsr <= '1' & tsr(7 downto 1); tpar <= tpar xor tsr(0);
            elsif np = rpp and scm(5) = '1' then tq <= tpar;            -- the parity bit
            else tq <= '1';                                             -- stop bit(s)
            end if;
            sq <= '1';                                                  -- /SCK is fixed high [M p.147]
          else
            if np = 0 then tq <= '1'; sq <= '1';                        -- idle: TxD and /SCK high [O]
            else tq <= tsr(7); tsr <= tsr(6 downto 0) & '1'; sq <= '0'; -- MSB first, /SCK low in a bit's first half
            end if;                                                     -- [M p.161 - 162; cpu.md 6.8, A35]
          end if;
        end if;
        -- the middle output: /SCK rises; TxB moves into the shift register
        if to_p = '1' and tdv = '1' then
          sq <= '1';
          if txb_f = '1' and en = '1' and tld = '0' and (tpos = 0 or tpos = tlast) then
            tsr <= txb; txb_f <= '0'; tld <= '1';
          end if;
        end if;
        stf_dl <= stf_dl(SER_STF_DELAY - 2 downto 0) & (to_p and tdv and txb_f and en and not tld and
                                                         b2l(tpos = 0 or tpos = tlast));
        if sfr_wr(p_a, p_wide, p_we, 16#57#) then
          txb <= sfr_wb(p_a, p_wd, 16#57#); txb_f <= '1';
        end if;
        en_d <= en;
        tpipe <= tpipe(SER_TXD_DELAY - 2 downto 0) & tq;
        spipe <= spipe(SER_TXD_DELAY - 2 downto 0) & sq;
        rpipe <= rpipe(SER_TXD_DELAY - 2 downto 0) & rq;

        -- reception
        srf_dl <= srf_dl(SER_RX_DELAY - 2 downto 0) & '0';
        sef_dl <= sef_dl(SER_RX_DELAY - 2 downto 0) & '0';
        if p_re = '1' and (p_a = x"56" or (p_wide = '1' and p_a = x"55")) then rxb_f <= '0'; end if;
        if async = '1' and scm(6) = '1' then
          if rpos = 0 then
            if ic = '1' and rxd = '0' then                              -- a low sample starts a frame
              rpos <= to_unsigned(1, 4); rcnt <= brg; rdv <= '0';
            end if;
          else
            if ic = '1' then
              if rcnt = 1 then rcnt <= brg; rdv <= not rdv; else rcnt <= rcnt - 1; end if;
            end if;
            if ro_p = '1' and rdv = '0' then                            -- a middle: sample RxD
              if rpos = 1 then                                          -- the start bit's check
                if rxd = '1' then rpos <= (others => '0'); else rpos <= to_unsigned(2, 4); end if;
                rpar <= not scm(4); rperr <= '0';
              elsif rpos < rpp then                                     -- a data bit, LSB first
                rsr <= rxd & rsr(7 downto 1); rpar <= rpar xor rxd; rpos <= rpos + 1;
              elsif rpos < rstop then                                   -- the parity bit
                rperr <= rpar xor rxd; rpos <= rpos + 1;
              else                                                      -- the (first) stop bit
                if scm(3) = '1' then rxb <= rsr; else rxb <= '0' & rsr(7 downto 1); end if;
                rxb_f <= '1';
                srf_dl(0) <= '1';
                sef_dl(0) <= not rxd or rperr or rxb_f;
                rpos <= (others => '0');
              end if;
            end if;
          end if;
        else
          rpos <= (others => '0');                                      -- RXE = 0 drops the frame [M p.149]
        end if;

        -- I/O-mode reception (the manual only)
        if MANUAL_ONLY and async = '0' then
          cts_d <= cts;
          if sfr_wr(p_a, p_wide, p_we, 16#50#) and sfr_wb(p_a, p_wd, 16#50#)(3) = '1' then
            rbit <= (others => '0');                                    -- TSK clears the count [M p.150]
            if sfr_wb(p_a, p_wd, 16#50#)(2) = '1' then rion <= '1'; rcnt <= brg; rdv <= '0'; end if;
          elsif scm(6) = '1' then
            if scm(2) = '0' then                                        -- the external clock's rise [M p.162]
              if cts = '1' and cts_d = '0' then
                rsr <= rsr(6 downto 0) & rxd; rbit <= rbit + 1;
                if rbit = 7 then
                  rxb <= rsr(6 downto 0) & rxd; rxb_f <= '1'; rbit <= (others => '0');
                  srf_dl(0) <= '1'; sef_dl(0) <= rxb_f;                 -- overrun only [M p.162]
                end if;
              end if;
            elsif rion = '1' then                                       -- the internal clock: 8 shift clocks,
              if ic = '1' then                                          -- low in a bit's first half [O]
                if rcnt = 1 then rcnt <= brg; rdv <= not rdv; else rcnt <= rcnt - 1; end if;
              end if;
              if ro_p = '1' and rdv = '0' then rq <= '0'; end if;
              if ro_p = '1' and rdv = '1' then                          -- its rise: the bit is taken
                rq <= '1';
                rsr <= rsr(6 downto 0) & rxd; rbit <= rbit + 1;
                if rbit = 7 then
                  rxb <= rsr(6 downto 0) & rxd; rxb_f <= '1'; rbit <= (others => '0'); rion <= '0';
                  srf_dl(0) <= '1'; sef_dl(0) <= rxb_f;
                end if;
              end if;
            end if;
          end if;
        end if;

        -- the registers' writes
        if sfr_wr(p_a, p_wide, p_we, 16#50#) then scm <= sfr_wb(p_a, p_wd, 16#50#); end if;
        if sfr_wr(p_a, p_wide, p_we, 16#52#) then b := sfr_wb(p_a, p_wd, 16#52#); prs <= b(2 downto 0); end if;
        if w_brg = '1' then brg <= sfr_wb(p_a, p_wd, 16#53#); end if;
      end if;
    end if;
  end process;

  h_p : process (clk)
  begin
    if rising_edge(clk) then
      if h_ce = '1' then
        txd_r <= tpipe(SER_TXD_DELAY - 1);
        sck_r <= spipe(SER_TXD_DELAY - 1);
        rclk_r <= rpipe(SER_TXD_DELAY - 1);
      end if;
    end if;
  end process;

  stf <= stf_dl(SER_STF_DELAY - 1) or (en and not en_d and not txb_f);
  srf <= srf_dl(SER_RX_DELAY - 1);
  sef <= sef_dl(SER_RX_DELAY - 1);
  txd <= txd_r;
  sck <= sck_r;
  rclk <= rclk_r;
  rclk_oe <= b2l(MANUAL_ONLY) and not async and scm(2);
  rd <= rbyte(p_a + 1, scm, brg, rxb, prs) & rbyte(p_a, scm, brg, rxb, prs);
end architecture;
