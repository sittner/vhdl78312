-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312 datapath (docs/upd78312/two-phase.md 2.2, 3, 4; cpu.md 2.2, 2.3, 3.4, 7), two edges per state in the
-- counting of cpu.md 2.2: H (eh, the middle of the state) and S (es, its end).
--   The ring is the word's one source onto 16 lines, held from the state's start to its end (no register RV): the
--   file at the port's address, L, PC, PSW, SP, Q, BP, the controller's level, the formed operands, QT, and D: in a
--   read cycle's data state the read data themselves, else the register D.
--   H: the sinks of the transfer proper: TA, TB (0 with clr), DO, AS, the file's write (the transfer, the tail, or the
--     bus unit's store in a write cycle's data state), D (the read data in a data state).
--   S: the pass's results L, the flags, ZL, CO, T; the registers with a writer in the transfer and one in the pass,
--     one flip-flop each (two-phase.md 2.5, cpu.md 7): PSW, BP, Q, AD, PC (with its count), SP (its count, a store
--     to FFFCH / FFFDH), N, RBL; BT (the bus unit's register) takes spc_v under spc_ld at S.
--   The register file: one access per state (two-phase.md 3), single-port LUT RAM, the address from the state's
--   start: the bus unit's port (bown: an internal-RAM cycle's data state or an internal-RAM fetch's last) or the
--   transfer's register.
--   The multiply / divide step's partial result reaches TB through L: the generator gives every step word without
--   `clr` the transfer L>TB (two-phase.md 4.4).
-- The outputs the sequencer's decision reads at S are the next values (two-phase.md 5.1, 5.4): psw_nx, zl_nx, co_nx;
-- `ad` is the address path's AD: the ring when the word transfers into AD (its own T1: cpu.md 2.2), else AD.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_tab_pkg.all;

entity upd78312_dp is
  port (
    clk     : in  std_logic;
    rst     : in  std_logic;                        -- /RESET: PSW <- 0 (cpu.md 3.10)
    eh, es  : in  std_logic;                        -- the edges H and S
    run     : in  std_logic;                        -- the word runs in this state
    first   : in  std_logic;                        -- the row's first word: the tail is its transfer
    uw      : in  uw_t;
    opr     : in  opr_t;
    tail    : in  unsigned(6 downto 0);             -- valid | from D | file name (TAILS)
    tr0     : in  unsigned(7 downto 0);             -- the row before's R0 descriptor (for the tail)
    pcinc   : in  unsigned(2 downto 0);             -- bytes taken in this state: PC counts them
    rdata   : in  unsigned(15 downto 0);            -- the bus unit's read data
    d_ld    : in  std_logic;                        -- this state is a read cycle's data state
    -- the bus unit's port to the file, SP and PSW
    bfa     : in  unsigned(7 downto 0);
    bown    : in  std_logic;                        -- the port is the bus unit's in this state
    bwide   : in  std_logic;
    bfrd    : out unsigned(15 downto 0);            -- the file at the port's address (asynchronous)
    bw_en   : in  std_logic;                        -- a write cycle's data state (file at H, SP / PSW at S)
    bw_sel  : in  unsigned(1 downto 0);             -- 0 file, 1 SP, 2 PSW
    bw_d    : in  unsigned(15 downto 0);
    lvl     : in  unsigned(2 downto 0);             -- the source LVL (the controller's level)
    msb     : in  unsigned(7 downto 0);             -- the macro-service channel's address (FEE0H + 4 n: low byte)
    qt      : in  unsigned(15 downto 0);            -- the source QT
    psw     : out unsigned(15 downto 0);
    psw_nx  : out unsigned(15 downto 0);            -- PSW's next value (the decision at S)
    sp      : out unsigned(15 downto 0);
    pc      : out unsigned(15 downto 0);
    ad      : out unsigned(15 downto 0);
    dout    : out unsigned(15 downto 0);
    as_o    : out unsigned(7 downto 0);
    zl_nx, t, co_nx : out std_logic;
    spc_ld  : out std_logic;                        -- BT <- spc_v at S (the bus unit's register)
    spc_v   : out unsigned(15 downto 0)
  );
end entity;

architecture rtl of upd78312_dp is
  subtype u16 is unsigned(15 downto 0);
  subtype u8 is unsigned(7 downto 0);
  -- H
  signal ta_r, tb_r, d_r, do_r : u16 := (others => '0');
  signal as_r : u8 := (others => '0');
  signal lane_e, lane_o : lane_t := (others => (others => '0'));
  -- S
  signal l_r, ad_r, pc_r, q_r, sp_r, psw_r : u16 := (others => '0');
  signal bp_r : u8 := (others => '0');
  signal t_r, zl_r, co_r : std_logic := '0';
  signal n_r, rbl_r : unsigned(2 downto 0) := (others => '0');

  signal xfer : std_logic;                          -- a transfer happens (the word's own, or the tail)
  signal tsel : unsigned(4 downto 0);               -- the file name of the transfer
  signal tfb : unsigned(1 downto 0);                -- its byte select
  signal fa_x : u8;                                 -- the transfer's file address
  signal fw_x : std_logic;                          -- the transfer's width (pair)
  signal fa : u8;                                   -- the port's address
  signal fwide : std_logic;
  signal frd : u16;
  signal is_sp, is_pswp : std_logic;                -- the file name means SP ([SP+byte]) / the PSW (list bit 5)
  signal ring : u16;
  signal src : natural range 0 to 15;
  signal fsnk : std_logic;

  -- the ALU
  signal fn : natural range 0 to 127;
  signal alu_r, step_q : u16;
  signal alu_z, alu_cy, alu_ac, alu_v, sh_out : std_logic;
  signal psw_f : u16;
  signal bbyte, bsrc : u8;
  signal bval, bnew : std_logic;
  signal sk, alu_on, step : std_logic;
  signal psw_d : u16;
  signal bp_d : u8;

  function b2l(x : boolean) return std_logic is
  begin
    if x then return '1'; else return '0'; end if;
  end function;
  function par(v : u8) return std_logic is
    variable p : std_logic := '1';
  begin
    for i in 0 to 7 loop p := p xor v(i); end loop;
    return p;
  end function;
  -- fixed register names: descriptor = valid | pair | rss | sp | number
  constant D_RA  : u8 := x"A1";
  constant D_RC  : u8 := x"A2";
  constant D_RXR : u8 := x"A0";
  constant D_RAX : u8 := x"E0";
  constant D_RDE : u8 := x"C6";
  constant D_R54 : u8 := x"C2";
  constant D_R76 : u8 := x"C3";
  constant D_RU  : u8 := x"C5";
begin
  ---------------------------------------------------------------------------------------------------------------------
  -- the transfer's file name and descriptor (the word's, or the tail's in a row's first word)
  xfer <= run and ((not first) or tail(6));
  sk <= run and not first;                          -- the word's own transfer
  tsel <= tail(4 downto 0) when first = '1' else uw.fsel;
  tfb <= "00" when first = '1' else uw.fbyte;
  fsnk <= tail(6) when first = '1' else uw.fwr(0);
  src <= SRC_D when first = '1' and tail(5) = '1' else SRC_L when first = '1' else to_integer(uw.src);

  dsc_p : process (all)
    variable d : u8;
    variable rb : unsigned(2 downto 0);
  begin
    case to_integer(tsel) is
      when FS_R0  => if first = '1' then d := tr0; else d := opr.r0; end if;
      when FS_R1  => d := opr.r1;
      when FS_RA  => d := D_RA;
      when FS_RC  => d := D_RC;
      when FS_RAX => d := D_RAX;
      when FS_RDE => d := D_RDE;
      when FS_RXR => d := D_RXR;
      when FS_R54 => d := D_R54;
      when FS_R76 => d := D_R76;
      when FS_RU  => d := D_RU;
      when FS_RT  => d := opr.rt;
      when FS_RB  => d := opr.rb;
      when FS_RX  => d := opr.rx;
      when FS_RS  => d := opr.rs;
      when FS_RNP => d := "1100" & '0' & n_r;
      when others => d := x"C0";
    end case;
    is_sp <= b2l(to_integer(tsel) = FS_RB) and d(4);
    is_pswp <= b2l(to_integer(tsel) = FS_RNP and n_r = 5) and opr.o_usr(0);
    -- the address: FE80H + (7 - RB) x 16 + the register (RSS moves bytes 0 - 3 by 4 and pairs 0, 1 by 2); RB = RBL
    -- in the row, but in a row's first word (the tail of the row before) the PSW's bank that RBL takes at this word's
    -- S: the bank latch loads ahead of the tail, so a POPU whose popped PSW changes the bank writes its final UP into
    -- the new bank (the chip's function tests, fw/itest/README.md "FPGA against the chip")
    rb := rbl_r;
    if first = '1' then rb := psw_r(14 downto 12); end if;
    if to_integer(tsel) = FS_RMP then
      fa_x <= msb;
      fw_x <= '1';
    elsif to_integer(tsel) = FS_RMC then
      fa_x <= msb + 2;
      fw_x <= '1';
    else
      if d(6) = '1' then
        fa_x <= '1' & not rb & d(2) & (d(1) or (d(5) and psw_r(5))) & d(0) & '0';
      else
        fa_x <= '1' & not rb & d(3) & (d(2) or (d(5) and psw_r(5))) & d(1 downto 0);
      end if;
      fw_x <= d(6);
    end if;
    if tfb = 2 then fa_x(0) <= '1'; end if;
    if tfb /= 0 then fw_x <= '0'; end if;
  end process;

  -- the port: one address for the whole state
  fa <= bfa when bown = '1' else fa_x;
  fwide <= bwide when bown = '1' else fw_x;
  frd <= lane_o(to_integer(fa(7 downto 1))) & lane_e(to_integer(fa(7 downto 1))) when fwide = '1' else
         x"00" & lane_o(to_integer(fa(7 downto 1))) when fa(0) = '1' else
         x"00" & lane_e(to_integer(fa(7 downto 1)));
  bfrd <= frd;

  ring_p : process (all)
  begin
    case src is
      when SRC_FILE =>
        if is_sp = '1' then ring <= sp_r;
        elsif is_pswp = '1' then ring <= psw_r;
        else ring <= frd; end if;
      when SRC_BP  => ring <= x"00" & bp_r;
      when SRC_D   => if d_ld = '1' then ring <= rdata; else ring <= d_r; end if;
      when SRC_I   => ring <= opr.imm;
      when SRC_TG  => ring <= opr.tg;
      when SRC_L   => ring <= l_r;
      when SRC_LVL => ring <= x"000" & '0' & lvl;
      when SRC_PC  => ring <= pc_r;
      when SRC_PSW => ring <= psw_r;
      when SRC_Q   => ring <= q_r;
      when SRC_QT  => ring <= qt;
      when SRC_SP  => ring <= sp_r;
      when SRC_TGM => ring <= opr.ma0;
      when others  => ring <= (others => '0');
    end case;
  end process;

  ---------------------------------------------------------------------------------------------------------------------
  -- the ALU's function: the word's, with op / stp / cmp resolved (100 + fn: add adc sub sbc and xor or)
  fn_p : process (all)
  begin
    case to_integer(uw.afn) is
      when AF_OP  => fn <= 100 + to_integer(opr.o_fn);
      when AF_CMP => fn <= 102;
      when AF_STP => if opr.o_stp(0) = '1' then fn <= AF_DEC; else fn <= AF_INC; end if;
      when AF_ADD => fn <= 100;
      when others => fn <= to_integer(uw.afn);
    end case;
  end process;

  alu : process (all)
    variable w : boolean;
    variable a, bb, r, y, qn : u16;
    variable x18, y18, s18 : unsigned(17 downto 0);
    variable cin, sub, c4, cout, so : std_logic;
    variable adj : u8;
  begin
    w := uw.aw(0) = '1';
    if w then a := ta_r; bb := tb_r; else a := x"00" & ta_r(7 downto 0); bb := x"00" & tb_r(7 downto 0); end if;
    sub := b2l(fn = 102 or fn = 103 or fn = AF_DEC or (fn = AF_ADJ and psw_r(1) = '1'));
    case fn is
      when 101 => cin := psw_r(0);
      when 103 => cin := not psw_r(0);
      when AF_INC | AF_DS => cin := '1';
      when 102 => cin := '1';
      when AF_ADJ => cin := psw_r(1);
      when others => cin := '0';
    end case;
    -- ADJ4 ([M] 10.6.8, the table of conditions): low +6 when AC or A3-0 >= 10; high +6 when CY or A7-4 >= 10, or
    -- AC = 0 with A3-0 >= 10 and A7-4 = 9
    adj := x"00";
    if psw_r(1) = '0' then
      if a(3 downto 0) > 9 or psw_r(4) = '1' then adj(3 downto 0) := x"6"; end if;
      if a(7 downto 4) > 9 or psw_r(0) = '1' or (psw_r(4) = '0' and a(3 downto 0) > 9 and a(7 downto 4) = 9) then
        adj(7 downto 4) := x"6";
      end if;
    else
      if psw_r(4) = '1' then adj(3 downto 0) := x"6"; end if;
      if psw_r(0) = '1' then adj(7 downto 4) := x"6"; end if;
    end if;
    if fn = AF_INC or fn = AF_DEC then y := (others => '0');
    elsif fn = AF_ADJ then y := x"00" & adj;
    else y := bb; end if;
    if fn = AF_MS then                                   -- TB + (Q0 ? TA : 0)
      x18 := "00" & bb;
      if q_r(0) = '1' then y18 := "00" & a; else y18 := (others => '0'); end if;
    elsif fn = AF_DS then                                -- (TB << 1 | Q15) - TA
      if w then x18 := '0' & bb & q_r(15); else x18 := "000000000" & bb(7 downto 0) & q_r(15); end if;
      y18 := not ("00" & a);
    else
      x18 := "00" & a;
      if sub = '1' then
        y18 := "00" & (not y);
        if not w then y18(17 downto 8) := (others => '0'); end if;
      else
        y18 := "00" & y;
      end if;
    end if;
    s18 := x18 + y18 + ("00000000000000000" & cin);
    c4 := x18(4) xor y18(4) xor s18(4);
    if w then cout := s18(16); else cout := s18(8); end if;
    so := '0';
    qn := q_r;
    case fn is
      when AF_PA => r := a;
      when AF_PB => r := bb;
      when 104 => r := a and bb;
      when 105 => r := a xor bb;
      when 106 => r := a or bb;
      when AF_SL | AF_SR | AF_SH =>
        if fn = AF_SL or (fn = AF_SH and opr.o_left(0) = '1') then
          if w then so := bb(15); else so := bb(7); end if;
        else
          so := bb(0);
        end if;
        if fn = AF_SH then
          case to_integer(opr.o_shin) is
            when 1 => cin := so; when 2 => cin := psw_r(0); when others => cin := '0';
          end case;
        else
          cin := '0';
        end if;
        if fn = AF_SL or (fn = AF_SH and opr.o_left(0) = '1') then
          r := bb(14 downto 0) & cin;
        else
          r := '0' & bb(15 downto 1);
          if w then r(15) := cin; else r(7) := cin; end if;
        end if;
      when AF_D4M =>
        if opr.o_ror(0) = '1' then r := x"00" & a(3 downto 0) & bb(7 downto 4);
        else r := x"00" & bb(3 downto 0) & a(3 downto 0); end if;
      when AF_D4A =>
        if opr.o_ror(0) = '1' then r := x"00" & a(7 downto 4) & bb(3 downto 0);
        else r := x"00" & a(7 downto 4) & bb(7 downto 4); end if;
      when AF_MS =>
        if w then
          r := cout & s18(15 downto 1);
          qn := s18(0) & q_r(15 downto 1);
        else
          r := x"00" & s18(8 downto 1);
          qn := '0' & q_r(15 downto 1);
          qn(7) := s18(0);
        end if;
      when AF_DS =>
        if w then so := not s18(17); else so := not s18(9); end if;
        if so = '1' then r := s18(15 downto 0); else r := x18(15 downto 0); end if;
        qn := q_r(14 downto 0) & so;
      when others => r := s18(15 downto 0);
    end case;
    if not w then r(15 downto 8) := (others => '0'); end if;
    alu_r <= r;
    step_q <= qn;
    alu_z <= b2l(r = 0);
    sh_out <= so;
    if sub = '1' then alu_ac <= not c4; else alu_ac <= c4; end if;
    if fn = AF_ADJ then
      alu_cy <= adj(5) or psw_r(0);
    elsif sub = '1' then
      alu_cy <= not cout;
    else
      alu_cy <= cout;
    end if;
    if w then alu_v <= (x18(15) xnor y18(15)) and (x18(15) xor s18(15));
    else alu_v <= (x18(7) xnor y18(7)) and (x18(7) xor s18(7)); end if;
  end process;

  -- the flags of the pass (written when the word says `!`)
  flags_p : process (all)
    variable p : u16;
    variable top : std_logic;
  begin
    p := psw_r;
    if uw.aw(0) = '1' then top := alu_r(15); else top := alu_r(7); end if;
    if fn = AF_SH then
      p(0) := sh_out; p(2) := par(alu_r(7 downto 0)); p(1) := '0';
      if opr.o_shf(0) = '1' then p(7) := top; p(6) := alu_z; p(4) := '0'; end if;
    elsif fn = AF_ADJ then
      p(4) := alu_ac; p(0) := alu_cy; p(6) := alu_z; p(7) := top; p(2) := par(alu_r(7 downto 0));
    elsif fn >= 104 and fn <= 106 then
      p(2) := par(alu_r(7 downto 0)); p(1) := '0'; p(6) := alu_z; p(7) := top;
    else
      p(4) := alu_ac; p(2) := alu_v; p(7) := top; p(6) := alu_z;
      p(1) := b2l(fn = 102 or fn = 103 or fn = AF_DEC);
      if not (fn = AF_INC or fn = AF_DEC) then p(0) := alu_cy; end if;
    end if;
    psw_f <= p;
  end process;

  -- the Boolean processor's byte: the ring when the word names BP as a sink (two-phase.md 4.5), else BP, or a PSW
  -- byte (no bus: the class's bit operand is FFFEH / FFFFH)
  bbyte <= ring(7 downto 0) when (sk and uw.ld_bp(0)) = '1' else bp_r;
  bsrc <= psw_r(15 downto 8) when opr.o_bpsw(0) = '1' and opr.mab(0) = '1' else
          psw_r(7 downto 0) when opr.o_bpsw(0) = '1' else bbyte;
  bval <= bsrc(to_integer(opr.bitn));
  with to_integer(opr.o_bf) select bnew <=
    '0' when 0,
    '1' when 1,
    not bval when 2,
    psw_r(0) when others;

  alu_on <= b2l(uw.afn /= AF_NONE);
  step <= b2l(fn = AF_MS or fn = AF_DS);

  bp_p : process (all)
    variable v : u8;
  begin
    v := bbyte;
    if uw.bop = BO_MOD and opr.o_bpsw(0) = '0' then v(to_integer(opr.bitn)) := bnew; end if;
    bp_d <= v;
  end process;

  -- PSW at S: the ring (PSW, PSWL, PSWH, BANK, the list's bit 5), a write cycle's store to FFFEH / FFFFH, the flags
  -- of the pass, the Boolean processor's bit (a word has at most one of the writers but the store: gen_core.py)
  psw_p : process (all)
    variable p : u16;
    variable v : std_logic;
  begin
    p := psw_r;
    if sk = '1' then
      if uw.ld_psw(0) = '1' then p := ring; end if;
      if uw.ld_pswl(0) = '1' or (fsnk = '1' and is_pswp = '1' and uw.fbyte = 1) then
        p(7 downto 0) := ring(7 downto 0);
      end if;
      if uw.ld_pswh(0) = '1' or (fsnk = '1' and is_pswp = '1' and uw.fbyte = 2) then
        p(15 downto 8) := ring(7 downto 0);
      end if;
      if uw.ld_bank(0) = '1' or uw.ld_bankl(0) = '1' then
        p(14 downto 12) := ring(2 downto 0);
        p(5) := opr.o_rss(0);
      end if;
    end if;
    if bw_en = '1' and bw_sel = 2 then
      if bwide = '1' then p := bw_d;
      elsif bfa(0) = '0' then p(7 downto 0) := bw_d(7 downto 0);
      else p(15 downto 8) := bw_d(7 downto 0); end if;
    end if;
    if run = '1' then
      if alu_on = '1' and uw.af(0) = '1' then p := psw_f; end if;
      v := bval xor opr.binv(0);
      case to_integer(uw.bop) is
        when BO_CY =>
          case to_integer(opr.o_bf) is
            when 3 => p(0) := v;
            when 4 => p(0) := p(0) and v;
            when 5 => p(0) := p(0) or v;
            when others => p(0) := p(0) xor v;
          end case;
        when BO_MOD =>
          if opr.o_bpsw(0) = '1' then
            if opr.mab(0) = '1' then p(8 + to_integer(opr.bitn)) := bnew;
            else p(to_integer(opr.bitn)) := bnew; end if;
          end if;
        when BO_PSW =>
          case to_integer(opr.o_bf) is
            when 0 => p(to_integer(opr.o_pb)) := '0';
            when 1 => p(to_integer(opr.o_pb)) := '1';
            when others => p(to_integer(opr.o_pb)) := not p(to_integer(opr.o_pb));
          end case;
        when BO_IE0 => p(9) := '0';
        when others => null;
      end case;
    end if;
    p(15 downto 8) := p(15 downto 8) and x"72";       -- PSWH keeps bits 6, 5, 4, 1 (cpu.md 3.4.5)
    psw_d <= p;
  end process;

  h_p : process (clk)
  begin
    if rising_edge(clk) then
      if eh = '1' then
        if d_ld = '1' then d_r <= rdata; end if;
        if sk = '1' and uw.ld_ta(0) = '1' then ta_r <= ring; end if;
        if run = '1' and uw.clr(0) = '1' then tb_r <= (others => '0');
        elsif sk = '1' and uw.ld_tb(0) = '1' then tb_r <= ring; end if;
        if sk = '1' and uw.ld_as(0) = '1' then as_r <= ring(15 downto 8); end if;
        if sk = '1' and uw.ld_do(0) = '1' then do_r <= ring;
        elsif sk = '1' and uw.ld_dol(0) = '1' then do_r(7 downto 0) <= ring(7 downto 0);
        elsif sk = '1' and uw.ld_doh(0) = '1' then do_r(15 downto 8) <= ring(7 downto 0); end if;
      end if;
    end if;
  end process;

  s_p : process (clk)
  begin
    if rising_edge(clk) then
      if es = '1' then
        if run = '1' and alu_on = '1' then l_r <= alu_r; end if;
        if sk = '1' and uw.ld_ad(0) = '1' then ad_r <= ring;
        elsif run = '1' and alu_on = '1' and uw.ad(0) = '1' then ad_r <= alu_r; end if;
        if sk = '1' and uw.ld_q(0) = '1' then q_r <= ring;
        elsif run = '1' and alu_on = '1' and step = '1' then q_r <= step_q; end if;
        if sk = '1' and uw.ld_pc(0) = '1' then pc_r <= ring;
        elsif sk = '1' and uw.ld_pcl(0) = '1' then pc_r(7 downto 0) <= ring(7 downto 0);
        elsif sk = '1' and uw.ld_pch(0) = '1' then pc_r(15 downto 8) <= ring(7 downto 0);
        else pc_r <= pc_r + pcinc; end if;
        if run = '1' and alu_on = '1' and b2l(fn = AF_SL or fn = AF_SR or fn = AF_SH) = '1' then co_r <= sh_out; end if;
        if run = '1' and alu_on = '1' and uw.z(0) = '1' then zl_r <= alu_z; end if;
        if run = '1' and uw.bop = BO_TEST then t_r <= bval; end if;
        if run = '1' and uw.nop /= NO_NONE then
          if uw.nop = NO_Z0 then n_r <= "000"; elsif uw.nop = NO_S7 then n_r <= "111";
          elsif uw.nop = NO_INC then n_r <= n_r + 1; else n_r <= n_r - 1; end if;
        end if;
        if run = '1' and uw.spm = 1 then sp_r <= sp_r + 1;
        elsif run = '1' and uw.spm /= 0 then sp_r <= sp_r - 1;
        elsif bw_en = '1' and bw_sel = 1 then
          if bwide = '1' then sp_r <= bw_d;
          elsif bfa(0) = '0' then sp_r(7 downto 0) <= bw_d(7 downto 0);
          else sp_r(15 downto 8) <= bw_d(7 downto 0); end if;
        end if;
        if (sk and uw.ld_bp(0)) = '1' or (run = '1' and uw.bop = BO_MOD and opr.o_bpsw(0) = '0') then bp_r <= bp_d; end if;
        psw_r <= psw_d;
        if sk = '1' and uw.ld_bankl(0) = '1' then rbl_r <= ring(2 downto 0);
        elsif run = '1' and first = '1' then rbl_r <= psw_r(14 downto 12); end if;
      end if;
      if rst = '1' then psw_r <= (others => '0'); rbl_r <= "000"; end if;
    end if;
  end process;

  -- the register file: the transfer's write, or the bus unit's store (a write cycle's data state), at H
  ram : process (clk)
    variable a : u8;
    variable wd : u16;
    variable wide, we : std_logic;
  begin
    if rising_edge(clk) then
      -- every variable assigned in every clock: none of them is a register (the multicycle check found the address,
      -- the data and the width as flip-flops loading every clock while they kept their value between writes)
      we := '0'; a := fa_x; wide := fw_x; wd := ring;
      if eh = '1' then
        -- the list's PSW slot (POPU bit 5) is RP5's place: the file takes the popped word as read (the PSW takes it
        -- masked beside it), only the read side chooses the PSW (the chip's function tests: finding 5)
        if xfer = '1' and fsnk = '1' and is_sp = '0' then
          we := '1'; a := fa_x; wide := fw_x; wd := ring;
        elsif bw_en = '1' and bw_sel = 0 then
          we := '1'; a := bfa; wide := bwide; wd := bw_d;
        end if;
      end if;
      if we = '1' then
        if wide = '1' then
          lane_e(to_integer(a(7 downto 1))) <= wd(7 downto 0);
          lane_o(to_integer(a(7 downto 1))) <= wd(15 downto 8);
        elsif a(0) = '0' then
          lane_e(to_integer(a(7 downto 1))) <= wd(7 downto 0);
        else
          lane_o(to_integer(a(7 downto 1))) <= wd(7 downto 0);
        end if;
      end if;
    end if;
  end process;

  -- BT (the bus unit's, at S): the ring (the sink SPC) or the pass (the flag spc)
  spc_ld <= (sk and uw.ld_spc(0)) or (run and alu_on and uw.spc(0));
  spc_v <= alu_r when uw.spc(0) = '1' else ring;

  psw <= psw_r;
  psw_nx <= psw_d;
  sp <= sp_r;
  pc <= pc_r;
  ad <= ring when (sk and uw.ld_ad(0)) = '1' else ad_r;
  dout <= do_r;
  as_o <= as_r;
  zl_nx <= alu_z when (run and alu_on and uw.z(0)) = '1' else zl_r;
  co_nx <= sh_out when (run and alu_on and b2l(fn = AF_SL or fn = AF_SR or fn = AF_SH)) = '1' else co_r;
  t <= t_r;
end architecture;
