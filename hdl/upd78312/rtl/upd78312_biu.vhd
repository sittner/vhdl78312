-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312 bus unit and prefetch queue (docs/upd78312/two-phase.md 2.3, 6; cpu.md 2.2, 3.1, 5, 7), two edges per
-- state in the counting of cpu.md 2.2: S (a state's start and end: the edge at which a cycle's address changes) and
-- H (its middle): system control's ph2_ce (state_ce here) and ph1_ce (h_ce).
--   In the state (phase 1, from S registers and the running word, 6.1): the cycle that starts in this state (its T1):
--     the sequencer's data cycle (its word Ra / Wa runs), else an external or internal-RAM fetch (a latch free, no
--     fetch stop, granted: the fetch goes first only behind a fetch's last state in which no bus word asked, with a
--     queue latch free; README 1.3); the internal ROM's
--     fetch (6.4, rom-fetch.md 1.4: SPC in the ROM, no stop, the path P not owned, a queue place free).
--   S (the end of the state): CA, the address of the cycle in hand, and its kind at the end of its first state (T1);
--     `ah` (the marker's first rank); the cycle's state count `cs` (0: none in hand); `sh` <- `sw`; the queue, `occ`,
--     SPC, `own`, `nofetch`, Jf's fetch (`jf`), the state after a branch / doubled word (`xf`), the refresh, MM's
--     waits and mode.
--   A wide data cycle to external memory (README 4.1) is two byte cycles inside the one word: the low byte at A0 = 0,
--     then (`w2`: due, `k_hi`: in hand) the high byte at A0 = 1, a refresh due between them first; the word waits for
--     the second one's last state; a read's low byte waits in PLW (H, taken with PL) and the data state takes
--     bus_din & PLW (PL closes at that state's H, PLW holds through it: the ring holds its value to S).
--   H (the middle): `cact` <- `ah` (the marker has fallen), the strobe window `sw` (set at H of T2, cleared at H of
--     the last state), the pin latch PL (bus_din at H of an external read's last state: where /RD rises); the internal
--     ROM's address register RA (in the core's block RAM) loads the path P (rom_a) under rom_en.
-- The pins (not multiplexed, cpu.md 7; README 1, "The core's bus"): bus_a = CA (from the S that ends T1), the address strobe bus_as
-- = `ah` and not `cact` (S at the end of T1 to H of T2), the strobes = `sw` and `sh` (S at the start of T3 to H of the
-- last state),
-- the write data = DO (not changed while a write runs). bus_din is taken at H of the last state only (PL); before
-- that H the pin latch is open: its output is bus_din (`pin`), read at that H by the decode and the datapath's
-- transfer (D and the `Rd` word's sinks).
-- The wait input bus_wait (README 4.5; an addition of the core for slow external memory, the chip has no such pin): at the S that ends the state in
-- front of an external cycle's last (`cs` + 2 = `k_len`), bus_wait high holds `cs`: that state runs again, one more
-- wait state of the kind MM's are (strobe low, address held, nothing taken). Ignored by every other cycle and state.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_tab_pkg.all;

entity upd78312_biu is
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;
    h_ce     : in  std_logic;                      -- H (system control's ph1_ce)
    state_ce : in  std_logic;
    -- the sequencer
    uw       : in  uw_t;
    run      : in  std_logic;
    opr      : in  opr_t;
    take     : in  unsigned(2 downto 0);
    rs_take  : in  unsigned(1 downto 0);
    rsq      : in  unsigned(2 downto 0);           -- the reset sequence of this state (system control)
    c_busy, c_dcont, c_dlast, c_hold : out std_logic;   -- this state, from S registers
    qn_c     : out unsigned(1 downto 0);           -- bytes in the queue in this state
    fx_c     : out std_logic;                      -- this state is an external fetch's last: its byte at the pins
    qv       : out unsigned(2 downto 0);           -- the queue as it will stand in the next state (combinational)
    qb0, qb1, qb2 : out unsigned(7 downto 0);
    qx       : out std_logic;                      -- the ROM's byte of this state enters the queue at S behind the view
    qxb      : out unsigned(7 downto 0);
    pxb      : out unsigned(7 downto 0);           -- the pin latch's byte (fx_c)
    -- the datapath
    ad, dout : in  unsigned(15 downto 0);
    as_i     : in  unsigned(7 downto 0);
    spc_ld   : in  std_logic;
    spc_v    : in  unsigned(15 downto 0);
    psw, sp  : in  unsigned(15 downto 0);
    bfrd     : in  unsigned(15 downto 0);
    rdata    : out unsigned(15 downto 0);
    d_ld     : out std_logic;
    bfa      : out unsigned(7 downto 0);
    bown     : out std_logic;                      -- the file's port is the bus unit's (an internal-RAM cycle's data state, an internal-RAM fetch's last)
    bwide    : out std_logic;
    bw_en    : out std_logic;
    bw_sel   : out unsigned(1 downto 0);
    bw_d     : out unsigned(15 downto 0);
    -- system control / the controller
    mm       : in  unsigned(7 downto 0);
    rfm      : in  unsigned(7 downto 0);
    tbc      : in  unsigned(19 downto 0);
    e3, e6   : in  std_logic;                      -- the clock chain: a 3- / 6-state edge at the end of this state
    n3       : in  std_logic;                      -- ... a 3-state edge at the end of the next state
    vec      : in  unsigned(15 downto 0);
    ea_n     : in  std_logic;
    tpf      : in  std_logic;                      -- CCW's TPF (the controller)
    -- the SFR port (FF00H - FFFBH but the external area FFB0H - FFBFH)
    sfr_a    : out unsigned(7 downto 0);
    sfr_wd   : out unsigned(15 downto 0);
    sfr_wide : out std_logic;
    sfr_we   : out std_logic;                      -- the write cycle's data state (its second), the whole state
    sfr_re   : out std_logic;                      -- a read cycle's data state (its last: rdata taken at its H)
    sfr_rd   : in  unsigned(15 downto 0);
    -- the internal ROM (a block RAM in the core): RA loads rom_a at H under rom_en; its word and the byte RA's bit 0
    -- selects from the next clock on
    rom_a    : out unsigned(12 downto 0);
    rom_en   : out std_logic;
    rom_q    : in  unsigned(15 downto 0);
    rom_b    : in  unsigned(7 downto 0);
    -- the core's bus (README 1)
    bus_a    : out unsigned(15 downto 0);
    bus_as, bus_we, bus_rd, bus_wr : out std_logic;
    bus_dout : out unsigned(7 downto 0);
    bus_din  : in  unsigned(7 downto 0);
    bus_wait : in  std_logic;                      -- one more wait state (README 4.5): looked at by `cs` at S only
    -- the capture view: the marker (any cycle with ALE at the chip's pins, and J's address state to the ROM), the
    -- address byte the pins show
    lg_ale   : out std_logic;
    lg_a     : out unsigned(7 downto 0)
  );
end entity;

architecture rtl of upd78312_biu is
  subtype u16 is unsigned(15 downto 0);
  subtype u8 is unsigned(7 downto 0);
  constant C_EXT : natural := 0;
  constant C_IRAM : natural := 1;
  constant C_SPSW : natural := 2;
  constant C_SFR : natural := 3;
  constant C_MROM : natural := 4;

  -- S: the cycle in hand
  signal ca : u16 := (others => '0');
  signal k_wr, k_wide, k_fetch : std_logic := '0';
  signal k_ok : std_logic := '0';                   -- the write may reach STBC / WDM (README 1.8: the special form)
  signal k_cls : unsigned(2 downto 0) := (others => '0');
  signal k_u : unsigned(1 downto 0) := (others => '0');
  signal k_len : unsigned(3 downto 0) := (others => '0');
  signal k_bhl : unsigned(1 downto 0) := (others => '0');
  signal ah, sh : std_logic := '0';
  signal k_hi, w2 : std_logic := '0';               -- the high byte's cycle in hand / due (a wide external access)
  signal cs : unsigned(3 downto 0) := (others => '0');
  signal q0, q1, q2 : u8 := (others => '0');
  signal qn : unsigned(1 downto 0) := (others => '0');
  signal occ : unsigned(2 downto 0) := (others => '0');
  signal spc, bt : u16 := (others => '0');
  signal nofetch : std_logic := '1';
  signal own, jf, xf : std_logic := '0';
  signal rf_pend, rf_act : std_logic := '0';
  signal rf_s : unsigned(1 downto 0) := (others => '0');
  signal wait_r : unsigned(1 downto 0) := "11";
  signal mmode_r : unsigned(2 downto 0) := "000";
  -- H
  signal cact, sw : std_logic := '0';
  signal pl : u8 := (others => '0');
  signal plw : u8 := (others => '0');               -- a wide external read's low byte (README 4.1)
  -- combinational
  signal wjmp, wbusw, dstart, fwant, fwin, fstart, start, busy, last, lastl, fx, ilast, ext : std_logic;
  signal smrom_s, smrom_t, rfp, rfstart_c, own_n, dcyc, fcyc, dbyte_v : std_logic;
  signal p_own, romf, romd : std_logic;
  signal lo1, start2, wide_c, whold : std_logic;
  signal tgt, fsa, a_c, pa, wdat : u16;
  signal c_c : natural range 0 to 4;
  signal occ_t : natural range 0 to 7;
  signal umin : unsigned(3 downto 0);
  signal u_end : std_logic;
  signal pin, dbyte : u8;
  signal tbn : unsigned(19 downto 0);
  signal qvn : unsigned(2 downto 0);
  signal qb0n, qb1n, qb2n : u8;

  function b2l(x : boolean) return std_logic is
  begin
    if x then return '1'; else return '0'; end if;
  end function;
  function i01(x : std_logic) return natural is
  begin
    if x = '1' then return 1; else return 0; end if;
  end function;
  function aclass(a : u16; ea : std_logic) return natural is
  begin
    if a(15 downto 8) = x"FE" then return C_IRAM;
    elsif a(15 downto 2) = "11111111111111" then return C_SPSW;
    elsif a(15 downto 4) = x"FFB" then return C_EXT;
    elsif a(15 downto 8) = x"FF" then return C_SFR;
    elsif a(15 downto 13) = "000" and ea = '1' then return C_MROM;
    else return C_EXT; end if;
  end function;
  -- the unit registers end their cycle on their unit's clock edge (cpu.md 3.1.1: 3 ... 5, 3 ... 8, 5 ... 10): 1 = the
  -- count unit's (CRnn, UDCn, UDCCn) on a 3-state edge from state 2 on, 2 = TMCn on a 6-state edge from state 2 on,
  -- 3 = TMn / MDn on a 6-state edge from state 4 on
  function unit_of(a : u8) return natural is
  begin
    if a(7 downto 3) = "00001" or a(7 downto 2) = "000111" or a(7 downto 1) = "0111001" or
       a(7 downto 1) = "0111101" then return 1;
    elsif a(7 downto 2) = "100000" then return 2;
    elsif a(7 downto 3) = "10001" then return 3;
    else return 0; end if;
  end function;
  function len_of(c : natural; a : u16; wr : boolean; w : unsigned(1 downto 0)) return unsigned is
  begin
    case c is
      when C_IRAM | C_SPSW | C_MROM => return "0010";
      when C_SFR =>
        if wr and a(7 downto 1) = "0001010" then return "0010"; end if;   -- PWM0: a write of 2 (cpu.md 3.1.1)
        return "0011";
      when others => return "0100" + w;
    end case;
  end function;
begin
  ---------------------------------------------------------------------------------------------------------------------
  -- in the state: what the running word asks for, the grant (from S registers and the word only)
  wjmp <= run and b2l(uw.bk = BK_J or uw.bk = BK_J1 or uw.bk = BK_JT);
  wbusw <= b2l(uw.bk = BK_RA or uw.bk = BK_WA or uw.bk = BK_J or uw.bk = BK_J1 or uw.bk = BK_JT or uw.dbl = "1" or
               uw.ack /= ACK_NONE);
  -- a branch word's target: SPC takes it at S; in J's state it is on the path (the target's first fetch)
  -- CALLT's table word: 0040H + 2n, with TPF = 1 at 8040H + 2n ([DS p.40]: "PC_L <- (TPF x 8000H + addr5)")
  tgt <= (opr.mpp(15) or tpf) & opr.mpp(14 downto 0) when uw.bk = BK_JT else bt;
  fsa <= tgt when wjmp = '1' else spc;
  smrom_s <= b2l(aclass(spc, ea_n) = C_MROM);
  smrom_t <= b2l(c_c = C_MROM);                  -- P in the ROM (used where no data cycle starts)
  ext <= b2l(k_cls = C_EXT);
  busy <= b2l(cs /= 0);                            -- a cycle in hand in this state, from its second state on
  -- the cycle's last state (a unit register's cycle ends on its unit's edge, cpu.md 3.1.1; README 1.4): a read of the
  -- count unit ends on a 3-state edge, its write one state in front of one (two behind the read's edge: the unit takes
  -- the write at that edge, behind the cycle); the timer unit's cycles end on a 6-state edge
  umin <= "0100" when k_u = 3 else "0010";
  u_end <= e6 when k_u /= 1 else n3 when k_wr = '1' else e3;
  lastl <= busy and b2l(cs + 1 = k_len);
  -- the input's wait (README 4.5): an external cycle whose next state would be its last stays in this state's count
  whold <= ext and bus_wait and b2l(cs + 2 = k_len);
  last <= (busy and b2l(cs >= umin) and u_end) when k_u /= 0 and k_fetch = '0' else lastl;
  -- the external / internal-RAM fetch (cpu.md 3.1.4): Jf's fetch always; else the bus free in this
  -- state, a latch free at the end of the state before, no fetch stop, not behind a branch or doubled word. Against
  -- the sequencer's bus word (README 1.3, "the order of fetch and data cycles"): the fetch goes first only in the state
  -- behind a fetch's last in which no bus word asked (own = 0) and only while a queue latch is free for its byte (qn
  -- < 2: the fetch's byte would not stay in the pin latch); otherwise the bus word goes first (behind an idle state,
  -- a refresh or a data cycle always)
  fwant <= (not smrom_s) and (not busy) and (not rf_act) and (not w2) and (not nofetch) and (not xf) and b2l(occ < 3);
  fwin <= jf or (fwant and not own and (not wbusw or b2l(qn < 2)));
  fstart <= fwin or (fwant and own and not wbusw);
  dstart <= run and b2l(uw.bk = BK_RA or uw.bk = BK_WA);
  -- a wide external data cycle: `lo1` its low byte's cycle in hand; the high byte's starts when it is due and no
  -- refresh runs (README 4.1)
  lo1 <= busy and k_wide and ext and not k_hi;
  start2 <= w2 and not rf_act;
  start <= dstart or fstart or start2;
  dcyc <= dstart or start2 or (busy and not k_fetch);   -- a data cycle in hand in this state
  fcyc <= fstart or (busy and k_fetch);
  c_busy <= busy or rf_act or fwin or w2;
  c_dcont <= (busy and not k_fetch) or w2;
  c_dlast <= busy and not k_fetch and last and not lo1;
  c_hold <= busy and k_fetch and not ext;
  -- the address a starting data cycle names (AD and AS as this state's transfer left them)
  addr_p : process (all)
  begin
    case to_integer(uw.bsel) is
      when BS_AD  => a_c <= ad;
      when BS_AS  => a_c <= x"FF" & as_i;
      when BS_VEC =>
        if rsq /= 0 then a_c <= x"0000";
        elsif opr.o_brk(0) = '1' then a_c <= x"003E";
        else a_c <= vec; end if;
      when BS_OP0 => a_c <= opr.ma0;
      when BS_OP1 => a_c <= opr.ma1;
      when BS_P   => a_c <= opr.mpp;
      when BS_BIT => a_c <= opr.mab;
      -- 09 82's row DECC (generic-audit.md row 2; q22 11, 26): NEXTX = the next instruction's address, where the
      -- prefetch pointer SPC stands (the row waits for its four bytes, so no fetch has gone past them); BBX = xxBBH,
      -- the high byte FFH an assumption (A13, A12, A9, A8 = 1 seen; the other four bits not probed)
      when BS_NEXTX => a_c <= spc;
      when BS_BBX => a_c <= x"FFBB";
      when others => a_c <= x"0000";                -- SFR4 (09 83): the core's row leaves its write out (cpu.md 7)
    end case;
  end process;
  -- a word access: the vector, the pointer, a wide operand, the macro service's 16-bit SFR side
  with to_integer(uw.bsel) select wide_c <=
    '1' when BS_VEC | BS_P,
    opr.o_wide(0) when BS_OP0 | BS_OP1,
    opr.o_ms16(0) when BS_AS,
    '0' when others;
  -- the path P (rom-fetch.md 0): the starting data cycle's address, else the branch target / SPC; CA loads it at
  -- S, RA at H, SPC counts on it
  pa <= a_c when dstart = '1' else fsa;
  -- NEXTX's and BBX's cycles are external whatever the address (q22 11, 26: the read at FExxH with /RD at the pins)
  c_c <= C_EXT when dstart = '1' and (uw.bsel = BS_NEXTX or uw.bsel = BS_BBX) else aclass(pa, ea_n);

  -- the internal ROM's fetch, one circuit (cpu.md 3.1.5; rom-fetch.md 1.2, 1.4): the path P is owned in a state in
  -- which a word transfers into AD or SPC, a data cycle starts or its doubled first state runs, or an external cycle
  -- is in hand; the fetch takes place when SPC (in a branch word's state the target) is in the ROM, no stop holds and
  -- a queue place was free at the end of the state before (in a branch word's state the queue is emptied); RA loads
  -- P at H, the byte enters the queue at S. A ROM data read's address takes the same path in its first state.
  p_own <= (run and (uw.ld_ad(0) or uw.ld_spc(0) or uw.dbl(0))) or dstart or (busy and ext) or w2;
  romf <= smrom_t and (not nofetch or wjmp) and not p_own and (b2l(occ < 3) or wjmp);
  romd <= dstart and b2l(c_c = C_MROM);
  rom_a <= pa(12 downto 0);
  rom_en <= romf or romd;

  ---------------------------------------------------------------------------------------------------------------------
  -- the pin latch: open in phase 1 of an external cycle's last state (`sw` is cleared at its H), closed after
  pin <= bus_din when (sw and lastl) = '1' else pl;
  fx <= busy and k_fetch and ext and lastl;
  ilast <= busy and k_fetch and not ext and lastl;
  dbyte <= rom_b when romf = '1' else bfrd(7 downto 0);
  dbyte_v <= romf or ilast;
  occ_t <= i01(fcyc) + i01(romf) + to_integer(qn) when wjmp = '0' else i01(fcyc) + i01(romf);
  own_n <= '0' when fcyc = '1' and dcyc = '0' and wbusw = '0' else '1';
  tbn <= tbc + 1;
  rfp <= rf_pend or (rfm(4) and ((b2l(rfm(1 downto 0) = 0) and b2l(tbn(3 downto 0) = "1110")) or
                                 (b2l(rfm(1 downto 0) = 1) and b2l(tbn(4 downto 0) = "11110")) or
                                 (b2l(rfm(1 downto 0) = 2) and b2l(tbn(5 downto 0) = "111110")) or
                                 (b2l(rfm(1 downto 0) = 3) and b2l(tbn(6 downto 0) = "1111110"))));
  -- the refresh starts in the next state when no cycle runs on past S
  rfstart_c <= rfp and not start and not (busy and not lastl) and not rf_act and not (run and uw.dbl(0)) and
               not (run and b2l(uw.bk = BK_J));

  -- the queue in the next state as the decode (at H) and the instruction latch (at S) see it: the latches, and an
  -- external fetch's byte in its last state through the pin latch, less the take; an internal-RAM fetch's byte behind
  -- them; emptied by a branch word. (The ROM's byte of this state enters at S and is seen from the next state.)
  qview : process (all)
    variable n, tk : integer;
    variable q : unsigned(23 downto 0);
  begin
    tk := to_integer(take);
    q := q2 & q1 & q0;
    n := to_integer(qn);
    if fx = '1' then
      case n is
        when 0 => q(7 downto 0) := pin;
        when 1 => q(15 downto 8) := pin;
        when others => q(23 downto 16) := pin;
      end case;
      n := n + 1;
    end if;
    n := n - tk;
    if n < 0 then n := 0; end if;
    q := q srl (8 * tk);
    if ilast = '1' then
      case n is
        when 0 => q(7 downto 0) := bfrd(7 downto 0);
        when 1 => q(15 downto 8) := bfrd(7 downto 0);
        when others => q(23 downto 16) := bfrd(7 downto 0);
      end case;
      n := n + 1;
    end if;
    if wjmp = '1' then n := 0; end if;
    if n > 3 then n := 3; end if;
    qvn <= to_unsigned(n, 3);
    qb0n <= q(7 downto 0); qb1n <= q(15 downto 8); qb2n <= q(23 downto 16);
  end process;

  ---------------------------------------------------------------------------------------------------------------------
  s_p : process (clk)
    variable n, rmv, tk : integer;
    variable q : unsigned(23 downto 0);
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        sh <= sw;
        -- the one cycle in hand: CA and its kind at the end of its first state; its state count; the marker's
        -- first rank (also for J's address state when the target is in the ROM: the capture view), cleared at the
        -- end of the cycle
        if start = '1' then
          cs <= "0001"; ah <= '1';
        elsif busy = '1' then
          if last = '1' then cs <= "0000"; ah <= '0'; elsif whold = '0' then cs <= cs + 1; end if;
        else
          ah <= wjmp and smrom_t;
        end if;
        if dstart = '1' then
          ca <= pa; k_fetch <= '0'; k_wr <= b2l(uw.bk = BK_WA); k_hi <= '0';
          k_ok <= opr.o_spw(0);                     -- the former's comparison, while the instruction latch holds it
          k_cls <= to_unsigned(c_c, 3);
          if c_c = C_SFR then k_u <= to_unsigned(unit_of(pa(7 downto 0)), 2); else k_u <= "00"; end if;
          k_wide <= wide_c;
          -- a wide external access: its low byte at the even address (saddrp / sfrp ignore bit 0, [M p.79])
          if c_c = C_EXT and wide_c = '1' then ca(0) <= '0'; end if;
          k_len <= len_of(c_c, pa, uw.bk = BK_WA, wait_r);
          k_bhl <= uw.bhl;
        elsif start2 = '1' then
          ca(0) <= '1'; k_hi <= '1';                -- the high byte's cycle: the same kind, A0 = 1
        elsif fstart = '1' then
          ca <= pa; k_fetch <= '1'; k_wr <= '0'; k_wide <= '0'; k_u <= "00"; k_bhl <= "00"; k_hi <= '0'; k_ok <= '0';
          if c_c = C_EXT then
            k_cls <= to_unsigned(C_EXT, 3); k_len <= "0100" + wait_r;
          else
            k_cls <= to_unsigned(C_IRAM, 3); k_len <= "0011";
          end if;
        elsif busy = '0' and wjmp = '1' and smrom_t = '1' then
          ca <= pa;                                 -- J's address state to the ROM: an ALE, no cycle
        end if;
        -- SPC: a branch word's target; + 1 for a fetch started in this state or the ROM's fetch
        if fstart = '1' or romf = '1' then
          spc <= pa + 1;
        elsif wjmp = '1' then
          spc <= pa;
        end if;
        -- the queue: the visible bytes less the take, emptied by a branch word, the direct byte (the ROM's, an
        -- internal-RAM fetch's) behind them, the decode's take
        tk := to_integer(take);
        q := q2 & q1 & q0;
        n := to_integer(qn);
        if fx = '1' then
          case n is
            when 0 => q(7 downto 0) := pin;
            when 1 => q(15 downto 8) := pin;
            when others => q(23 downto 16) := pin;
          end case;
          n := n + 1;
        end if;
        n := n - tk;
        if n < 0 then n := 0; end if;
        q := q srl (8 * tk);
        if wjmp = '1' then n := 0; end if;
        if dbyte_v = '1' then
          case n is
            when 0 => q(7 downto 0) := dbyte;
            when 1 => q(15 downto 8) := dbyte;
            when others => q(23 downto 16) := dbyte;
          end case;
          n := n + 1;
        end if;
        rmv := to_integer(rs_take);
        q := q srl (8 * rmv);
        n := n - rmv;
        if n < 0 then n := 0; end if;
        if n > 3 then n := 3; end if;
        q0 <= q(7 downto 0); q1 <= q(15 downto 8); q2 <= q(23 downto 16);
        qn <= to_unsigned(n, 2);
        occ <= to_unsigned(occ_t, 3);
        own <= own_n;
        -- the branch target BT (two-phase.md 2.3): the datapath's ring (the sink SPC) or pass (the flag spc); the
        -- branch word moves it into SPC
        if spc_ld = '1' then bt <= spc_v; end if;
        jf <= run and b2l(uw.bk = BK_J) and not smrom_t;
        if busy = '1' and last = '1' and lo1 = '1' then w2 <= '1'; elsif start2 = '1' then w2 <= '0'; end if;
        xf <= run and (uw.dbl(0) or b2l(uw.bk = BK_J or uw.bk = BK_J1 or uw.bk = BK_JT));
        if run = '1' and uw.stop = "1" then nofetch <= '1'; elsif wjmp = '1' or rsq = 3 then nofetch <= '0'; end if;
        -- the refresh: requested at the selected tap's edge (cpu.md 3.1.6; two states early), a 3-state cycle
        -- without ALE
        if rf_act = '1' then
          if rf_s = 2 then rf_act <= '0'; else rf_s <= rf_s + 1; end if;
        elsif rfstart_c = '1' then
          rf_act <= '1'; rf_s <= "00";
        end if;
        if rfstart_c = '1' then rf_pend <= '0'; else rf_pend <= rfp; end if;
        wait_r <= mm(5 downto 4);
        mmode_r <= mm(2 downto 0);
      end if;
      if rst = '1' then
        cs <= "0000"; ah <= '0'; sh <= '0'; rf_act <= '0'; rf_pend <= '0'; jf <= '0'; xf <= '0'; w2 <= '0';
        qn <= "00"; nofetch <= '1'; occ <= "000"; wait_r <= "11"; mmode_r <= "000";
      end if;
    end if;
  end process;

  h_p : process (clk)
  begin
    if rising_edge(clk) then
      if h_ce = '1' then
        cact <= ah;
        sw <= ext and busy and not lastl;
        if (busy and ext and not k_wr and lastl) = '1' then pl <= bus_din; end if;
        if (lo1 and not k_wr and lastl) = '1' then plw <= bus_din; end if;
      end if;
      if rst = '1' then
        cact <= '0'; sw <= '0';
      end if;
    end if;
  end process;


  -- the read data (the data state): the ring's source D in that state, taken at its H
  d_ld <= busy and not k_fetch and not k_wr and last and not lo1;
  rd_p : process (all)
  begin
    case to_integer(k_cls) is
      when C_IRAM => rdata <= bfrd;
      when C_SPSW =>
        if k_wide = '1' then
          if ca(1) = '0' then rdata <= sp; else rdata <= psw; end if;
        elsif ca(0) = '1' then
          if ca(1) = '0' then rdata <= x"00" & sp(15 downto 8); else rdata <= x"00" & psw(15 downto 8); end if;
        else
          if ca(1) = '0' then rdata <= x"00" & sp(7 downto 0); else rdata <= x"00" & psw(7 downto 0); end if;
        end if;
      when C_SFR => rdata <= sfr_rd;
      when C_MROM => if k_wide = '1' then rdata <= rom_q; else rdata <= x"00" & rom_b; end if;
      when others => if k_wide = '1' then rdata <= pin & plw; else rdata <= x"00" & pin; end if;
    end case;
  end process;
  -- the write data: DO, its byte as the word named it (DO is not changed while a write runs)
  wdat <= x"00" & dout(15 downto 8) when k_bhl = 1 else x"00" & dout(7 downto 0) when k_bhl = 2 else dout;
  bfa <= ca(7 downto 0);
  bown <= busy and lastl and b2l(k_cls = C_IRAM);
  bwide <= busy and not k_fetch and k_wide;
  bw_en <= busy and not k_fetch and k_wr and b2l(cs = 1) and b2l(k_cls = C_IRAM or k_cls = C_SPSW);
  bw_sel <= "00" when k_cls = C_IRAM else "01" when ca(1) = '0' else "10";
  bw_d <= wdat;
  sfr_a <= ca(7 downto 0);
  sfr_wd <= wdat;
  sfr_wide <= k_wide;
  -- the whole data state; STBC (FF44H) and WDM (FF42H) are written only by their special instruction with its check
  -- byte right ([M p.210, p.175]; cpu.md 7): any other write cycle to them, and the special one with a wrong check
  -- byte, runs as it is (address, length, the write data) without its write enable
  sfr_we <= busy and not k_fetch and k_wr and b2l(cs = 1) and b2l(k_cls = C_SFR) and
            (k_ok or not b2l(ca(7 downto 0) = x"42" or ca(7 downto 0) = x"44"));
  sfr_re <= busy and not k_fetch and not k_wr and last and b2l(k_cls = C_SFR);       -- the read's data state
  qn_c <= qn;
  fx_c <= fx;
  qv <= qvn;
  qb0 <= qb0n; qb1 <= qb1n; qb2 <= qb2n;
  qx <= romf;
  qxb <= rom_b;
  pxb <= pin;
  bus_a <= ca;
  bus_as <= ah and not cact and ext and busy;
  bus_we <= k_wr and ext;
  bus_rd <= sw and sh and ext and not k_wr;
  bus_wr <= sw and sh and ext and k_wr;
  bus_dout <= dout(15 downto 8) when k_hi = '1' else wdat(7 downto 0);
  lg_ale <= ah and not cact;
  lg_a <= ca(7 downto 0) when mmode_r /= "000" else x"FF";
end architecture;
