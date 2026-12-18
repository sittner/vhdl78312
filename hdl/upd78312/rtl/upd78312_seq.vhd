-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312 sequencer, decode and operand former (hdl/upd78312/README.md 1; cpu.md 3, 4; two-phase.md 5): one micro-word
-- per state from micro-ROM A (word number or branch number) and B (the decoded word); the branch words are resolved
-- inside the state ("decisions take no state"); the decode of the next opcode from the queue (two levels); the class
-- table; the instruction latch b0 - b3; the formed operands (form(): one small multiplexer per operand, its rule from the class ROM FRM).
-- Two edges per state (cpu.md 2.2, two-phase.md 1): S (state_ce, where a state ends) and H (h_ce, its middle); every
-- register of this file loads at one of them (phases.txt). The sequencer's work per edge: the comment at its entity.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_tab_pkg.all;

entity upd78312_form is
  port (
    f              : in  std_logic_vector(FRMW - 1 downto 0);   -- the class's rule numbers and constants (ROM FRM)
    b0, b1, b2, b3 : in  unsigned(7 downto 0);                  -- the instruction latch
    pre            : in  std_logic;                             -- behind the 01 prefix
    opr            : out opr_t
  );
end entity;

architecture rtl of upd78312_form is

  -- a field of the control word, as a number and as a vector (the word is an argument: GHDL 5.0.1's synthesis stops
  -- with an internal error on a nested function that reads it from the enclosing one)
  function fld(w : std_logic_vector; h, l : natural) return natural is
  begin
    return to_integer(unsigned(w(h downto l)));
  end function;
  function ufld(w : std_logic_vector; h, l : natural) return unsigned is
  begin
    return unsigned(w(h downto l));
  end function;

  -- The operand former, written by hand. The instruction set forms every operand in a handful of ways; the class
  -- ROM (FRM) holds, per operand, the number of its rule (the lists: tools/gen_core.py RULES, which stops on a
  -- class that needs another rule), and here is one small multiplexer per operand. Constants of the class
  -- (addressing mode, condition, flags) are ROM bits and cost no logic.
  function form(f : std_logic_vector(FRMW - 1 downto 0); b0, b1, b2, b3 : unsigned(7 downto 0); pre : std_logic)
    return opr_t is
    variable o : opr_t := OPR_NONE;
    variable rot0, rot1 : unsigned(2 downto 0);
    variable sa1, sa2, sap, ff1 : unsigned(15 downto 0);
  begin
    rot0 := b0(0) & b0(2) & b0(1);          -- a pair number in its rotated encoding
    rot1 := b1(0) & b1(2) & b1(1);
    sa1 := saddr(b1, '0');                  -- a short address from byte 1 / byte 2 / byte 1 behind the prefix
    sa2 := saddr(b2, '0');
    sap := saddr(b1, pre);
    ff1 := x"FF" & b1;                      -- an SFR address from byte 1
    -- the immediate (ring source I)
    case fld(f, FRM_IMM_H, FRM_IMM_L) is
      when 1 => o.imm := x"00" & b1;
      when 2 => o.imm := x"00" & b2;
      when 3 => o.imm := x"00" & b3;
      when 4 => o.imm := b2 & b1;
      when 5 => o.imm := b3 & b2;
      when 6 => o.imm := x"0100";
      when 7 => o.imm := ulist(b1);
      when 8 => o.imm := "0000000000000" & b1(2 downto 0);
      when 9 => o.imm := "0000000000000" & b1(5 downto 3);
      when others => o.imm := x"0000";
    end case;
    -- the branch target or displacement (ring source TG)
    case fld(f, FRM_TG_H, FRM_TG_L) is
      when 0 => o.tg := sx(b1);
      when 1 => o.tg := sx(b2);
      when 2 => o.tg := sx(b3);
      when 3 => o.tg := b2 & b1;
      when others => o.tg := "00001" & b0(2 downto 0) & b1;       -- CALLF: 0800H + 100H n + byte 1
    end case;
    -- the addresses of the instruction's memory operands (the bus unit's OP0, OP1, BIT, P)
    case fld(f, FRM_MA0_H, FRM_MA0_L) is
      when 0 => o.ma0 := sa1;
      when 1 => o.ma0 := sa2;
      when 2 => o.ma0 := sap;
      when 3 => o.ma0 := ff1;
      when 4 => o.ma0 := x"FFFC";
      when 5 => o.ma0 := b2 & b1;
      when 6 => o.ma0 := b3 & b2;
      when others => o.ma0 := x"FF" & "01000" & (not b1(1)) & b1(1) & '0';   -- FF44H / FF42H
    end case;
    -- MOV STBC,#byte / MOV WDM,#byte (09 44 / 09 42, the address rule 7 above, which no other form has): the write may
    -- reach the register only when the third byte is the complement of the fourth ([DS encodings p.7-59]: the third
    -- byte drawn as "Data" with a bar; cpu.md 7: otherwise the write does not happen). One 8-bit comparison of two
    -- bytes the instruction latch holds through the row; the bus unit keeps the result with the cycle's kind (k_ok)
    if fld(f, FRM_MA0_H, FRM_MA0_L) = 7 and b2 = not b3 then o.o_spw := "1"; end if;
    case fld(f, FRM_MA1_H, FRM_MA1_L) is
      when 0 => o.ma1 := sa1;
      when 1 => o.ma1 := sap;
      when 2 => o.ma1 := ff1;
      when 3 => o.ma1 := x"FFFC";
      when others => o.ma1 := b3 & b2;
    end case;
    case fld(f, FRM_MAB_H, FRM_MAB_L) is
      when 0 => o.mab := sa2;
      when 1 => o.mab := sa1;
      when 2 => o.mab := x"FF" & b2;
      when 3 => o.mab := x"FFF" & "111" & b1(3);                  -- the PSW's byte: FFFEH / FFFFH
      when others => o.mab := x"FFFE";
    end case;
    if f(FRM_MPP_L) = '1' then
      o.mpp := x"00" & "01" & b0(4 downto 0) & '0';               -- CALLT: 0040H + 2 n
    else
      o.mpp := sa1;
    end if;
    -- register descriptors (valid | pair | rss | sp | number)
    case fld(f, FRM_R0_H, FRM_R0_L) is
      when 1 => o.r0 := x"A1";
      when 2 => o.r0 := x"E0";
      when 3 => o.r0 := "11000" & rot1;
      when 4 => o.r0 := "1000" & b1(7 downto 4);
      when 5 => o.r0 := "11000" & b1(7 downto 5);
      when 6 => o.r0 := "10000" & b0(2 downto 0);
      when 7 => o.r0 := "10000" & b1(2 downto 0);
      when 8 => o.r0 := "110001" & b0(1 downto 0);
      when 9 => o.r0 := "1010001" & b0(0);
      when 10 => o.r0 := "11000" & rot0;
      when others => o.r0 := x"00";
    end case;
    case fld(f, FRM_R1_H, FRM_R1_L) is
      when 1 => o.r1 := x"A1";
      when 2 => o.r1 := x"E0";
      when 3 => o.r1 := "11000" & rot1;
      when 4 => o.r1 := "10000" & b1(2 downto 0);
      when 5 => o.r1 := "10000" & b0(2 downto 0);
      when others => o.r1 := x"00";
    end case;
    case fld(f, FRM_RB_H, FRM_RB_L) is
      when 1 => o.rb := x"C6";
      when 2 => o.rb := x"C4";
      when 3 => o.rb := "1100011" & b1(4);
      when 4 => o.rb := "1100011" & b1(5);
      when 5 => o.rb := "1100011" & b0(0);
      when 6 => o.rb := "110001" & (not b1(5)) & b1(4);
      when 7 =>
        case b1(6 downto 4) is
          when "000" => o.rb := x"C6";
          when "001" => o.rb := x"90";       -- SP
          when "010" => o.rb := x"C7";
          when "011" => o.rb := x"C5";
          when "100" => o.rb := x"C4";
          when others => o.rb := x"00";
        end case;
      when 8 => o.rb := "11000" & rot1;
      when others => o.rb := x"00";
    end case;
    case fld(f, FRM_RX_H, FRM_RX_L) is
      when 1 => o.rx := "101000" & b1(5) & '1';
      when 2 => o.rx := "1100011" & b1(4);             -- DE / HL as a pair ([VP+DE], [VP+HL])
      when others => o.rx := x"00";
    end case;
    if f(FRM_RS_L) = '1' then o.rs := x"C7"; end if;
    if f(FRM_RT_L) = '1' then o.rt := "1010000" & b1(3); end if;
    -- small fields from opcode bits
    case fld(f, FRM_BITN_H, FRM_BITN_L) is
      when 1 => o.bitn := b1(2 downto 0);
      when 2 => o.bitn := b0(2 downto 0);
      when others => o.bitn := "000";
    end case;
    o.binv(0) := f(FRM_BINV_L) and b1(4);
    case fld(f, FRM_O_FN_H, FRM_O_FN_L) is
      when 1 => o.o_fn := "010";
      when 2 => if b1(2 downto 0) = "111" then o.o_fn := "000"; else o.o_fn := b1(2 downto 0); end if;
      when 3 => if b0(2 downto 0) = "111" then o.o_fn := "000"; else o.o_fn := b0(2 downto 0); end if;
      when 4 => o.o_fn := '0' & (not b0(0)) & '0';
      when 5 => o.o_fn := '0' & (not b1(0)) & '0';
      when 6 => o.o_fn := '0' & b0(1) & '0';
      when others => o.o_fn := "000";
    end case;
    o.o_left(0) := f(FRM_O_LEFT_L) and b0(0);
    if f(FRM_O_SHIN_L) = '1' then
      o.o_shin := (not (b1(7) or b1(6))) & ((not b1(7)) and b1(6));
    end if;
    case fld(f, FRM_O_SHF_H, FRM_O_SHF_L) is
      when 1 => o.o_shf := "1";
      when 2 => o.o_shf(0) := b1(7);
      when others => o.o_shf := "0";
    end case;
    -- constants of the class: ROM bits
    o.mode := ufld(f, FRM_MODE_H, FRM_MODE_L);
    o.o_cc := ufld(f, FRM_O_CC_H, FRM_O_CC_L);
    o.o_ec := ufld(f, FRM_O_EC_H, FRM_O_EC_L);
    o.o_bf := ufld(f, FRM_O_BF_H, FRM_O_BF_L);
    o.o_pb := ufld(f, FRM_O_PB_H, FRM_O_PB_L);
    o.o_stp := ufld(f, FRM_O_STP_H, FRM_O_STP_L);
    o.bsr8 := ufld(f, FRM_BSR8_H, FRM_BSR8_L);
    o.o_ror := ufld(f, FRM_O_ROR_H, FRM_O_ROR_L);
    o.o_wide := ufld(f, FRM_O_WIDE_H, FRM_O_WIDE_L);
    o.o_ts := ufld(f, FRM_O_TS_H, FRM_O_TS_L);
    o.o_brk := ufld(f, FRM_O_BRK_H, FRM_O_BRK_L);
    o.o_bsel := ufld(f, FRM_O_BSEL_H, FRM_O_BSEL_L);
    o.o_cs := ufld(f, FRM_O_CS_H, FRM_O_CS_L);
    o.o_ms16 := ufld(f, FRM_O_MS16_H, FRM_O_MS16_L);
    o.o_icnt := ufld(f, FRM_O_ICNT_H, FRM_O_ICNT_L);
    o.o_rss := ufld(f, FRM_O_RSS_H, FRM_O_RSS_L);
    o.o_usr := ufld(f, FRM_O_USR_H, FRM_O_USR_L);
    o.o_bpsw := ufld(f, FRM_O_BPSW_H, FRM_O_BPSW_L);
    return o;
  end function;
begin
  opr <= form(f, b0, b1, b2, b3, pre);
end architecture;

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_tab_pkg.all;

-- The sequencer with one ROM read per edge (docs/upd78312/two-phase.md 5.1 - 5.4). Two edges per state:
--   H (the state's middle, h_ce): the H registers
--     UA <- UPC + 1 (in a row's first word: the class's base + 1), AQ <- ROM A at UA's input (one read: the word
--     number of the word behind the running one, a branch entry, or "end of row"); DQ <- the decode ROM at the
--     queue's head as it will stand in the next state (one read), with "valid"
--   S (the state's end, state_ce): the S registers: UW <- ROM B (one read: the successor's word, the branch
--     entry's side chosen by its condition, "no word" at a row's start or when no row runs, a reset word); UPC <- the
--     successor's address; at a row's start the class ROMs at the request's entry class or DQ's class; the
--     instruction latch, the take, the tail
--   run: not a register: in the state, from S registers only (5.3)
-- The operand former (upd78312_form, above) is a function of the instruction latch, FRM and `pre`, unchanged.
entity upd78312_seq is
  port (
    clk      : in  std_logic;
    h_ce     : in  std_logic;                      -- H (system control's ph1_ce)
    state_ce : in  std_logic;
    -- conditions (the datapath's registers, loaded before B)
    psw      : in  unsigned(15 downto 0);
    zl, t, co : in std_logic;
    -- the bus unit in this state (its S registers)
    c_busy   : in  std_logic;                     -- a cycle (data, fetch, refresh) occupies this state
    c_dcont  : in  std_logic;                     -- a data cycle runs in this state ...
    c_dlast  : in  std_logic;                     -- ... and this state is its last
    c_hold   : in  std_logic;                     -- an internal-RAM fetch holds the sequencer
    qn_c     : in  unsigned(1 downto 0);          -- bytes in the queue in this state
    fx_c     : in  std_logic;                     -- an external fetch's last state: its byte at the pins
    -- the bus unit: the queue as it will stand in the next state (this state's take done; valid from the clock behind S)
    qv       : in  unsigned(2 downto 0);
    qb0, qb1, qb2 : in unsigned(7 downto 0);
    qx       : in  std_logic;                     -- one more byte enters the queue at this S behind the view (the ROM's fetch)
    qxb      : in  unsigned(7 downto 0);          -- that byte (valid at S)
    pxb      : in  unsigned(7 downto 0);          -- the pin latch's byte (fx_c; valid at S)
    -- the interrupt controller
    req      : in  std_logic;
    req_kind : in  unsigned(3 downto 0);
    rq_take  : out std_logic;                     -- the controller's offer is taken: a row starts on it (at S)
    -- the reset sequence (system control): this state's word and the next state's (0 none, 1 - 4 the reset words,
    -- 5 - 7 its empty words: ROM B's all-zero entries 253 - 255)
    rsq      : in  unsigned(2 downto 0);
    rsq_n    : in  unsigned(2 downto 0);
    uw       : out uw_t;
    run      : out std_logic;
    first    : out std_logic;
    opr      : out opr_t;
    tail     : out unsigned(6 downto 0);
    tr0      : out unsigned(7 downto 0);
    pcinc    : out unsigned(2 downto 0);
    take     : out unsigned(2 downto 0);          -- bytes leaving the queue at the end of this state
    rs_take  : out unsigned(1 downto 0);          -- bytes the next row's decode takes (at B)
    qt       : out unsigned(15 downto 0)
  );
end entity;

architecture rtl of upd78312_seq is
  attribute rom_style : string;
  -- H
  signal ua  : unsigned(10 downto 0) := (others => '0');
  signal aq  : unsigned(8 downto 0) := (others => '0');
  attribute rom_style of aq : signal is "block";                 -- ROM A, 2048 x 9
  signal dq  : unsigned(8 downto 0) := (others => '1');
  attribute rom_style of dq : signal is "block";                 -- the decode ROM, 2048 x 9
  signal dqv : std_logic := '0';
  -- S
  signal uwv : std_logic_vector(UWB - 1 downto 0) := (others => '0');
  attribute rom_style of uwv : signal is "block";                -- ROM B, 256 x UWB
  signal clw : unsigned(CLSW - 1 downto 0) := (others => '0');
  attribute rom_style of clw : signal is "block";                -- the class table, 512 x CLSW
  signal frm_r : std_logic_vector(FRMW - 1 downto 0) := (others => '0');
  attribute rom_style of frm_r : signal is "block";              -- the former's control word, 512 x FRMW
  signal upc : unsigned(10 downto 0) := (others => '0');
  signal inrow, firstr, pre : std_logic := '0';
  signal il0, il1, il2, il3 : unsigned(7 downto 0) := (others => '0');
  signal rm, tk : unsigned(2 downto 0) := (others => '0');
  signal tail_r : unsigned(6 downto 0) := (others => '0');
  signal tr0_r : unsigned(7 downto 0) := (others => '0');
  -- combinational
  signal uw_c : uw_t;
  signal opr_c : opr_t;
  signal c_base : unsigned(10 downto 0);
  signal c_tail, c_nb, c_kind : unsigned(2 downto 0);
  signal c_pre : std_logic;
  signal c_ndec : unsigned(1 downto 0);
  signal wk : unsigned(2 downto 0);
  signal wkeep : std_logic;
  signal kval, keff, rm_n : unsigned(2 downto 0);
  signal run_c : std_logic;
  signal ua_d : unsigned(10 downto 0);
  signal dec_a : unsigned(10 downto 0);
  signal dqv_d : std_logic;
  signal p1 : unsigned(5 downto 0);
  attribute rom_style of p1 : signal is "distributed";          -- page table 1, 256 x 6
  signal p2 : unsigned(6 downto 0);
  attribute rom_style of p2 : signal is "distributed";          -- page table 2, PG2'length x 7
  signal be : unsigned(BRTW - 1 downto 0);
  attribute rom_style of be : signal is "distributed";           -- the branch table, 64 x BRTW
  signal go, adv, s_end, row_end, req_take, start : std_logic;
  signal s_addr : unsigned(10 downto 0);
  signal s_word : unsigned(7 downto 0);
  signal romb_a : unsigned(7 downto 0);
  signal romb_en : std_logic;
  signal cls_a : unsigned(8 downto 0);
  attribute keep_hierarchy : string;
  attribute keep_hierarchy of former : label is "yes";   -- reported as its own row in the utilisation

  function b2l(x : boolean) return std_logic is
  begin
    if x then return '1'; else return '0'; end if;
  end function;
  function cc_true(c : unsigned(3 downto 0); p : unsigned(15 downto 0)) return std_logic is
    variable cy, z, v, s : std_logic;
  begin
    cy := p(0); v := p(2); z := p(6); s := p(7);
    case to_integer(c) is
      when 0 => return cy;            when 1 => return not cy;
      when 2 => return z;             when 3 => return not z;
      when 4 => return v;             when 5 => return not v;
      when 6 => return s;             when 7 => return not s;
      when 8 => return not ((s xor v) or z);        -- gt
      when 9 => return not (s xor v);               -- ge
      when 10 => return s xor v;                    -- lt
      when 11 => return (s xor v) or z;             -- le
      when 12 => return not (z or cy);              -- h
      when others => return z or cy;                -- nh
    end case;
  end function;
  -- the condition of a branch entry (two-phase.md 5.4)
  function bcond(c : natural; o : opr_t; p : unsigned(15 downto 0); zl, t, co, rq : std_logic) return std_logic is
    variable e : std_logic;
  begin
    case c is
      when CN_T  => return t xnor o.o_ts(0);
      when CN_CC => return cc_true(o.o_cc, p);
      when CN_END =>                                -- [M] CMPME ...: "End if C = 0 or Z = 0": end = the condition fails
        case to_integer(o.o_ec) is
          when 0 => e := p(6); when 1 => e := not p(6); when 2 => e := p(0); when others => e := not p(0);
        end case;
        return not e;
      when CN_LB => return co;
      when CN_NZ => return not zl;
      when CN_Z  => return zl;
      when CN_XIT => return rq;                     -- a string's way out: a request pending
      when others => return '1';
    end case;
  end function;
begin
  former : entity work.upd78312_form port map (f => frm_r, b0 => il0, b1 => il1, b2 => il2, b3 => il3, pre => pre, opr => opr_c);
  uw_c <= to_uw(uwv);
  -- the class table's word (CLS_* in the package)
  c_base <= clw(CLS_BASE_H downto CLS_BASE_L);
  c_tail <= clw(CLS_TAIL_H downto CLS_TAIL_L);
  c_nb <= clw(CLS_NB_H downto CLS_NB_L);
  c_kind <= clw(CLS_KIND_H downto CLS_KIND_L);
  c_pre <= clw(CLS_PRE_L);
  c_ndec <= clw(CLS_NDEC_H downto CLS_NDEC_L);

  -- the word's byte need: the first-word kind in a row's first word (5.2), else the word's k
  wk <= FWK_K(to_integer(c_kind)) when firstr = '1' else uw_c.k;
  wkeep <= FWK_KEEP(to_integer(c_kind)) when firstr = '1' else uw_c.keep(0);
  kval <= "000" when wk = 7 or wkeep = '1' else wk;   -- ^k waits and leaves the bytes in the queue
  keff <= kval when firstr = '0' or kval > ("0" & c_ndec) else ("0" & c_ndec);
  rm_n <= (rm + 2) when run_c = '1' and wk = 7 else
          kval when run_c = '1' and kval > rm else rm;
  take <= (others => '0') when run_c = '0' else
          "010" when wk = 7 else
          kval - rm when kval > rm else "000";
  pcinc <= (others => '0') when run_c = '0' or wk = 7 else
           keff - tk when keff > tk else "000";

  -- run: decided in the state from S registers only (5.3)
  run_p : process (all)
    variable have : unsigned(3 downto 0);
    variable busw, ok : std_logic;
  begin
    ok := '1';
    have := ("0" & rm) + ("00" & qn_c) + ("000" & fx_c);
    if rsq /= 0 then
      null;                                         -- a reset word needs no byte (the bus rules below hold)
    elsif wk = 7 then
      if ("0" & qn_c) + ("00" & fx_c) < 2 then ok := '0'; end if;
    elsif ("0" & wk) > have then
      ok := '0';
    end if;
    -- the data cycle in hand: the word behind a cycle start waits for its last state
    if c_dcont = '1' and c_dlast = '0' then ok := '0'; end if;
    if uw_c.bk = BK_RD and c_dlast = '0' then ok := '0'; end if;
    -- the bus
    busw := b2l(uw_c.bk = BK_RA or uw_c.bk = BK_WA or uw_c.bk = BK_J or uw_c.bk = BK_J1 or uw_c.bk = BK_JT or
                uw_c.dbl = "1" or uw_c.ack /= ACK_NONE);
    if busw = '1' and c_busy = '1' then ok := '0'; end if;
    if c_hold = '1' then ok := '0'; end if;
    -- no row: "no word"; the reset sequence's words run by the same rules (README 4.1)
    if rsq = 0 and inrow = '0' then ok := '0'; end if;
    run_c <= ok;
  end process;

  -- M: UA and ROM A; the decode
  ua_d <= (c_base + 1) when firstr = '1' else (upc + 1);
  p1 <= PG1(to_integer(qb0));
  p2 <= PG2(to_integer(p1(4 downto 0)) * 16 + to_integer(qb1(7 downto 4))) when p1(5) = '1' else (others => '0');
  dec_a <= (p2 & qb1(3 downto 0)) + 256 when p1(5) = '1' else "000" & qb0;
  dqv_d <= b2l(qv >= 2) when p1(5) = '1' else b2l(qv >= 1);
  m_p : process (clk)
  begin
    if rising_edge(clk) then
      if h_ce = '1' then
        ua <= ua_d;
        aq <= ROMA(to_integer(ua_d));
        dq <= DECR(to_integer(dec_a));
        dqv <= dqv_d;
      end if;
    end if;
  end process;

  -- B: the successor (the branch entry's side by its condition, as the condition's register stands before B)
  be <= BRT(to_integer(aq(5 downto 0)));
  go <= bcond(to_integer(be(BRT_C_H downto BRT_C_L)), opr_c, psw, zl, t, co, req_take);
  succ_p : process (all)
  begin
    if aq(8) = '1' then
      if go = '1' then
        s_addr <= be(BRT_HA_H downto BRT_HA_L); s_word <= be(BRT_HW_H downto BRT_HW_L); s_end <= be(BRT_HE);
      else
        s_addr <= be(BRT_FA_H downto BRT_FA_L); s_word <= be(BRT_FW_H downto BRT_FW_L); s_end <= be(BRT_FE);
      end if;
    else
      s_addr <= ua; s_word <= aq(7 downto 0); s_end <= b2l(aq(7 downto 0) = W_END);
    end if;
  end process;
  adv <= inrow and run_c;                           -- the running word completes in this state
  row_end <= (not inrow) or (adv and s_end);
  req_take <= req and not c_pre;                    -- not behind the 01 prefix
  start <= row_end and b2l(rsq_n = 0) and (req_take or dqv);
  romb_a <= "11111" & rsq_n when rsq_n /= 0 else
            to_unsigned(W_NONE, 8) when row_end = '1' else
            s_word;
  romb_en <= b2l(rsq_n /= 0) or row_end or adv;     -- a word that stands keeps ROM B's output register
  cls_a <= ENTC(to_integer(req_kind)) when req_take = '1' else dq;

  b_p : process (clk)
    procedure ilw(i : natural; v : unsigned(7 downto 0)) is
    begin
      case i is
        when 0 => il0 <= v;
        when 1 => il1 <= v;
        when 2 => il2 <= v;
        when others => il3 <= v;
      end case;
    end procedure;
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        if romb_en = '1' then uwv <= ROMB(to_integer(romb_a)); end if;
        if start = '1' then
          clw <= CLS(to_integer(cls_a));
          frm_r <= FRM(to_integer(cls_a));
        end if;
        if adv = '1' and s_end = '0' then upc <= s_addr; end if;
        if rsq_n /= 0 then
          inrow <= '0';
        elsif start = '1' then
          inrow <= '1';
        elsif row_end = '1' then
          inrow <= '0';
        end if;
        if start = '1' then firstr <= '1'; elsif run_c = '1' then firstr <= '0'; end if;
        -- the ending row's tail, its R0 and its prefix bit are kept for the next row
        if inrow = '1' and row_end = '1' then
          tail_r <= TAILS(to_integer(c_tail));
          tr0_r <= opr_c.r0;
          pre <= c_pre;
        end if;
        -- the take: bytes removed from the queue by this row, bytes counted into PC
        if start = '1' then rm <= "00" & (not req_take); else rm <= rm_n; end if;
        if start = '1' then tk <= "000"; elsif run_c = '1' and keff > tk and wk /= 7 then tk <= keff; end if;
        -- the instruction latch: byte i is the queue's byte i - rm as it arrives (the decode's bytes at the start)
        if start = '1' then
          il0 <= qb0;
          il1 <= qb1;
          il2 <= qb2;
          if qx = '1' then
            if qv = 1 then il1 <= qxb; elsif qv = 2 then il2 <= qxb; elsif qv = 3 then il3 <= qxb; end if;
          end if;
        else
          for i in 0 to 3 loop
            if i >= to_integer(rm_n) then
              if i - to_integer(rm_n) < to_integer(qv) then
                case i - to_integer(rm_n) is
                  when 0 => ilw(i, qb0);
                  when 1 => ilw(i, qb1);
                  when others => ilw(i, qb2);
                end case;
              elsif qx = '1' and i - to_integer(rm_n) = to_integer(qv) then
                ilw(i, qxb);
              end if;
            elsif fx_c = '1' and i = to_integer(rm) + to_integer(qn_c) then
              ilw(i, pxb);                          -- an external fetch's byte taken in the state it arrives in
            end if;
          end loop;
        end if;
      end if;
    end if;
  end process;

  uw <= uw_c;
  run <= run_c;
  first <= firstr;
  opr <= opr_c;
  tail <= tail_r;
  tr0 <= tr0_r;
  rs_take <= "01" when start = '1' and req_take = '0' else "00";
  rq_take <= start and req_take;   -- the decode takes the first byte (two-phase.md 5)
  qt <= il3 & il2 when c_nb = 2 else il2 & il1 when c_nb = 1 else il1 & il0;
end architecture;
