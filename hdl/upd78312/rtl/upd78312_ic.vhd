-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The interrupt controller, its minimum (hdl/upd78312/README.md 6, "Not built"; cpu.md 3.6): the 15 control registers
-- xxIC (flag 7, mask 6, ISM 5, CSE 4, the level 2 - 0 in the group's first register; reset 47H), ISPR (FF4AH, read
-- only), CCW (FF4EH: EOS 0, TPF 1), NMI (a falling-edge request, vector 0002H) with its in-service bit. A request is
-- offered to the sequencer at an instruction boundary when IE = 1, its flag is set, it is not masked, no level at or
-- above its own is in service and NMI is not in service ([M p.195]: "Other interrupts cannot be nested in the
-- nonmaskable interrupt ... service routine"); the lowest level wins, then the fixed order (cpu.md 3.6). The
-- sequencer takes it only when IE stays 1 through the state of the take (NMI: always). The taken request is kept
-- (source, level: README 4.2): the acknowledge clears that source's flag and sets that level's ISPR bit, the vector
-- read is that source's, whatever the registers do between the take and the acknowledge.
--   The flags' timing (cpu.md 3.6.3, 6.1; README 16): a source's set pulse enters its flag on the scan counter's 2-state
-- phase (`ph0`: a set in a state at an even distance from the counter's last clear waits one state in `fd`; the clear
-- shows 0 two states behind an interrupt / macro-service control register write's data state or a state that sets IE
-- [C: check-periph-parts A30, B12]); a read of a control register takes the flag as it stood in the cycle's first
-- state (`fl1`, `rdl`: the core reads at H of the last state) [C: check-machine irq].
--   NMI (P20) and the watchdog (README 13, 16): NMI's pin is taken at S, a level filter (two samples in a row, the
-- external interrupts' circuit, cpu.md 6.9, 7) and an edge detector on INTM's ESNMI (`nmi_es`), then the chain to the
-- request (6 states behind the pin's edge, cpu.md 3.6.4); the watchdog's request pulse (`wdt`, vector 000AH). Each has
-- an in-service bit; of the two the higher by WDM's PRC (`prc`) enters, also into the lower one's routine; a RETI
-- clears the innermost in-service bit (cpu.md 3.6.4 [C: check-periph-parts A5]).
--   Not built here: the scan counter (the request is offered in the state after its flag; only its 2-state phase is
-- built), macro service and context switching (ISM / CSE requests are taken as vectored ones), the TPF table entry,
-- the HALT release.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_tab_pkg.all;

entity upd78312_ic is
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;
    state_ce : in  std_logic;                     -- S (every register of the controller loads at S)
    ie       : in  std_logic;
    ie_nx    : in  std_logic;                     -- IE as it stands after this state (the PSW's next value)
    nmi_n    : in  std_logic;
    nmi_es   : in  std_logic := '0';              -- INTM's ESNMI: 0 the falling edge, 1 the rising edge [M p.179]
    wdt      : in  std_logic := '0';              -- the watchdog's request pulse (upd78312_tbase)
    prc      : in  std_logic := '0';              -- WDM's PRC: 1 = the watchdog over NMI [M p.176]
    flag_set : in  std_logic_vector(14 downto 0);   -- the sources' set pulses (peripherals: not in this session)
    uw       : in  uw_t;
    run      : in  std_logic;
    take     : in  std_logic;                     -- the sequencer takes the offered request at this S
    req      : out std_logic;
    req_kind : out unsigned(3 downto 0);
    vec      : out unsigned(15 downto 0);
    lvl      : out unsigned(2 downto 0);
    sfr_a    : in  unsigned(7 downto 0);
    sfr_wd   : in  unsigned(15 downto 0);
    sfr_we   : in  std_logic;
    sfr_rd   : out unsigned(15 downto 0);
    sfr_own  : out std_logic;
    tpf      : out std_logic                      -- CCW's TPF: the CALLT table at 8040H + 2n [M p.67]
  );
end entity;

architecture rtl of upd78312_ic is
  signal ic : regs_t := (others => x"47");
  signal ispr : unsigned(7 downto 0) := (others => '0');
  signal ccw : unsigned(7 downto 0) := (others => '0');
  signal nmi_p : std_logic := '0';
  signal nmi_is : std_logic := '0';                -- NMI in service: set by its acknowledge, cleared by its RETI
  signal nmi_s : std_logic_vector(1 downto 0) := "11";
  signal nmi_f : std_logic := '1';                 -- NMI's filtered level
  signal sel, sel_r : natural range 0 to 15 := 15;
  constant NMI_CHAIN : natural := 2;               -- S stages behind the filter's edge (cpu.md 3.6.4: 6 states in all)
  signal nmi_c : std_logic_vector(1 downto 0) := (others => '0');                -- NMI_CHAIN stages
  signal wdt_p, wdt_is : std_logic := '0';         -- the watchdog's request pending, in service
  signal inmi_w : std_logic := '0';                -- the offered nonmaskable request is the watchdog's
  -- the take on the scan's phase and the read of the first state (the header)
  signal ph0 : std_logic := '0';
  signal fd : std_logic_vector(14 downto 0) := (others => '0');
  signal fl1 : std_logic_vector(14 downto 0) := (others => '0');
  signal rdl : std_logic := '0';
  signal nn_go, nn_w : std_logic;                  -- a nonmaskable request may enter; it is the watchdog's
  signal req_r : std_logic := '0';
  signal lvl_r : unsigned(2 downto 0) := (others => '0');
  signal inmi : std_logic := '0';
  -- the taken request (README 4.2): its source (15 = NMI) and level, at the take; the acknowledge, the vector read
  -- and the level (context switching) are this request's
  signal asrc : natural range 0 to 16 := 15;       -- 15 NMI, 16 the watchdog
  signal alvl : unsigned(2 downto 0) := (others => '0');
  -- the sources in priority order: control register's low address byte, vector, the group's first register
  type src_t is array (0 to 14) of unsigned(7 downto 0);
  constant ADR : src_t := (x"C0", x"C2", x"C4", x"C6", x"C8", x"CA", x"CC", x"CE", x"D0", x"D2", x"DA", x"DC", x"DE",
                           x"E0", x"E2");
  constant VEC_T : src_t := (x"1A", x"1C", x"1E", x"20", x"04", x"06", x"08", x"0E", x"10", x"12", x"22", x"24",
                             x"26", x"28", x"0C");
  type grp_t is array (0 to 14) of natural range 0 to 14;
  constant GRP : grp_t := (0, 0, 0, 0, 4, 4, 4, 7, 7, 7, 10, 10, 10, 13, 13);
  function b2l(x : boolean) return std_logic is
  begin
    if x then return '1'; else return '0'; end if;
  end function;
  function idx(a : unsigned(7 downto 0)) return natural is
  begin
    for i in 0 to 14 loop
      if ADR(i) = a then return i; end if;
    end loop;
    return 15;
  end function;
begin
  pick : process (all)
    variable best : natural range 0 to 15;
    variable bl, l : natural range 0 to 8;
    variable hi : natural range 0 to 8;
  begin
    hi := 8;                                          -- the highest level in service (0 = highest priority)
    for k in 7 downto 0 loop
      if ispr(k) = '1' then hi := k; end if;
    end loop;
    if nmi_is = '1' or wdt_is = '1' then hi := 0; end if;   -- a nonmaskable source in service: no maskable request
    best := 15; bl := 8;
    for i in 0 to 14 loop
      l := to_integer(ic(GRP(i))(2 downto 0));
      if ic(i)(7) = '1' and ic(i)(6) = '0' and l < hi and l < bl then
        best := i; bl := l;
      end if;
    end loop;
    sel <= best;
  end process;

  -- the nonmaskable pair (cpu.md 3.6.4): a source enters when it is pending, not in service and no source of a higher
  -- priority is in service; of two pending the higher (PRC = 0: NMI, 1: the watchdog)
  nnp : process (all)
    variable n_ok, w_ok : boolean;
  begin
    n_ok := nmi_p = '1' and nmi_is = '0' and not (wdt_is = '1' and prc = '1');
    w_ok := wdt_p = '1' and wdt_is = '0' and not (nmi_is = '1' and prc = '0');
    if w_ok and (prc = '1' or not n_ok) then nn_go <= '1'; nn_w <= '1';
    elsif n_ok then nn_go <= '1'; nn_w <= '0';
    else nn_go <= '0'; nn_w <= '0'; end if;
  end process;

  -- every register at S (two-phase.md 2.4, 7.1): in this priority at the one edge, the acknowledge / the return over
  -- an SFR write in its data state over the source's set (the order of one multiplexer); the request to the
  -- sequencer (valid, level, source) selected from the registers as they stand in the state; NMI's edge over its
  -- acknowledge (an edge in the acknowledge's state stays pending)
  process (clk)
    variable k : natural range 0 to 15;
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        -- NMI: two samples in a row give the filtered level, its selected edge enters the chain
        nmi_s <= nmi_s(0) & nmi_n;
        if nmi_s(1) = nmi_s(0) then nmi_f <= nmi_s(0); end if;
        nmi_c <= nmi_c(NMI_CHAIN - 2 downto 0) &
                 b2l(nmi_s(1) = nmi_s(0) and nmi_s(0) /= nmi_f and nmi_s(0) = nmi_es);
        sel_r <= sel;
        if nn_go = '1' or (ie = '1' and sel /= 15) then req_r <= '1'; else req_r <= '0'; end if;
        if nn_go = '1' then
          inmi <= '1'; inmi_w <= nn_w; lvl_r <= "000";
        elsif sel /= 15 then
          inmi <= '0'; lvl_r <= ic(GRP(sel))(2 downto 0);
        end if;
        -- the take: the offered request is the entry's
        if take = '1' then
          if inmi = '1' and inmi_w = '1' then asrc <= 16; elsif inmi = '1' then asrc <= 15; else asrc <= sel_r; end if;
          alvl <= lvl_r;
        end if;
        -- the scan's 2-state phase: ph0 = 1 in a state at an even distance from the state the counter shows 0 in,
        -- two states behind a clear (a control register's write in its data state, IE set)
        if (sfr_we = '1' and (idx(sfr_a) /= 15 or (sfr_a(0) = '1' and idx(sfr_a - 1) /= 15))) or
           (ie = '0' and ie_nx = '1') then
          ph0 <= '0';
        else
          ph0 <= not ph0;
        end if;
        -- the sources' sets (S events), on the scan's phase: a set in a state with ph0 = 1 waits one state
        for i in 0 to 14 loop
          fd(i) <= '0';
          if (flag_set(i) = '1' and ph0 = '0') or fd(i) = '1' then ic(i)(7) <= '1'; end if;
          if flag_set(i) = '1' and ph0 = '1' then fd(i) <= '1'; end if;
          fl1(i) <= ic(i)(7);
        end loop;
        -- the read latch: the addressed flag as it stood in the cycle's first state (fl1 in its second)
        if idx(sfr_a) /= 15 then rdl <= fl1(idx(sfr_a)); else rdl <= '0'; end if;
        -- an SFR write in its data state
        if sfr_we = '1' then
          k := idx(sfr_a);
          if k /= 15 then ic(k) <= sfr_wd(7 downto 0) and x"F7"; end if;
          if sfr_a = x"4E" then ccw <= sfr_wd(7 downto 0) and x"03"; end if;
        end if;
        -- the acknowledge (ack:int, the entry's held state): the taken request's flag cleared and its level's ISPR
        -- bit set; NMI: its request cleared, its in-service bit set
        if run = '1' and uw.ack = ACK_INT then
          if asrc = 15 then
            nmi_p <= '0'; nmi_is <= '1';
          elsif asrc = 16 then
            wdt_p <= '0'; wdt_is <= '1';
          else
            ic(asrc)(7) <= '0';
            ispr(to_integer(alvl)) <= '1';
          end if;
        end if;
        -- a return's held state (ack:ret with rst): unless EOS, NMI's in-service bit when it is set, else ISPR's
        -- highest-priority bit (cpu.md 3.6.4: each in-service bit is cleared by its RETI; no maskable request
        -- enters NMI's routine, so a RETI while NMI is in service is NMI's)
        if run = '1' and uw.ack = ACK_RET then
          if ccw(0) = '0' then
            if nmi_is = '1' and (wdt_is = '0' or prc = '0') then      -- the innermost nonmaskable routine's
              nmi_is <= '0';
            elsif wdt_is = '1' then
              wdt_is <= '0';
            else
              for b in 0 to 7 loop
                if ispr(b) = '1' then
                  ispr(b) <= '0';
                  exit;
                end if;
              end loop;
            end if;
          end if;
          ccw(0) <= '0';
        end if;
        -- NMI: the pin sampled at S, its falling edge through a chain of S stages to the request (cpu.md 3.6.4: at
        -- the sequencer 6 states behind the pin's edge; the fraction is the pin's analog delay, not built)
        if nmi_c(NMI_CHAIN - 1) = '1' then nmi_p <= '1'; end if;
        if wdt = '1' then wdt_p <= '1'; end if;
      end if;
      if rst = '1' then
        ic <= (others => x"47"); ispr <= (others => '0'); ccw <= (others => '0'); nmi_p <= '0'; req_r <= '0';
        nmi_c <= (others => '0'); nmi_is <= '0'; wdt_p <= '0'; wdt_is <= '0'; fd <= (others => '0');
        ph0 <= '0';
      end if;
    end if;
  end process;
  -- the offer, taken only when IE stays 1 through the state (a request offered before an instruction that clears IE
  -- is not taken behind it: README 4.2); NMI whatever IE is
  req <= req_r and (inmi or ie_nx);
  req_kind <= x"0";
  tpf <= ccw(1);
  vec <= x"0002" when asrc = 15 else x"000A" when asrc = 16 else x"00" & VEC_T(asrc);
  lvl <= alvl;
  sfr_own <= '1' when idx(sfr_a) /= 15 or sfr_a = x"4A" or sfr_a = x"4E" else '0';
  rd_p : process (all)
    variable k : natural range 0 to 15;
  begin
    k := idx(sfr_a);
    if k /= 15 then sfr_rd <= x"00" & rdl & ic(k)(6 downto 0);
    elsif sfr_a = x"4A" then sfr_rd <= x"00" & ispr;
    elsif sfr_a = x"4E" then sfr_rd <= x"00" & ccw;
    else sfr_rd <= x"0000"; end if;
  end process;
end architecture;
