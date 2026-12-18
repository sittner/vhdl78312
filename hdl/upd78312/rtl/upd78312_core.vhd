-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312's CPU side joined (hdl/upd78312/README.md 1): system control, sequencer, datapath, bus unit, the
-- interrupt controller's minimum, the mask ROM (a block RAM, one port at RA: rom-fetch.md). Outward the
-- bus of hdl/upd78312/README.md 1, "The core's bus"; the peripherals' SFR port is a port group (p_*);
-- the capture view for the test bench.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_tab_pkg.all;

entity upd78312_core is
  generic (
    -- the internal ROM's contents at configuration (the core's addition, as bus_wait): false (the default) = all
    -- zero, loaded at run time through the write port below (a bitstream then holds no ROM code: README 1.7);
    -- true = the image MROM_IMG, which a bench passes (README 1.7): the 8 192 bytes in address order, byte a =
    -- MROM_IMG(8a to 8a + 7), its bit 7 first (a hex string literal of the image as it reads)
    MROM_INIT : boolean := false;
    MROM_IMG  : std_logic_vector(0 to 65535) := (others => '0')
  );
  port (
    clk      : in  std_logic;
    reset_n  : in  std_logic;
    xtal_ce  : in  std_logic;
    nmi_n    : in  std_logic;
    ea_n     : in  std_logic;
    bus_a    : out unsigned(15 downto 0);
    bus_as, bus_we, bus_rd, bus_wr : out std_logic;
    bus_dout : out unsigned(7 downto 0);
    bus_din  : in  unsigned(7 downto 0);
    bus_wait : in  std_logic;                     -- one more wait state of an external cycle (README 4.5); tie '0'
    -- the peripherals' port group (README 1.4; the units: upd78312_mcu): an SFR the CPU side does not own reads p_rd
    p_a      : out unsigned(7 downto 0);
    p_wd     : out unsigned(15 downto 0);
    p_we     : out std_logic;
    p_wide   : out std_logic;                     -- the access is 16 bits (README 1): valid with p_we and in a read's data state
    p_re     : out std_logic;                     -- an SFR read's data state (the state whose H takes p_rd), not the CPU's own SFRs
    p_rd     : in  unsigned(15 downto 0);
    p_flag   : in  std_logic_vector(14 downto 0);
    p_nmi_es : in  std_logic := '0';              -- INTM's ESNMI (the external interrupt unit): NMI's valid edge
    p_wdt    : in  std_logic := '0';              -- the watchdog's request pulse (the time base unit)
    p_prc    : in  std_logic := '0';              -- WDM's PRC (the time base unit)
    -- system control's signals for the peripherals (README 1.4): /RESET as the core has it (S), the time base
    -- TBC0 - 19 (S), the clock chain's 3- / 6-state edges at the end of this state
    p_rst    : out std_logic;
    p_tbc    : out unsigned(19 downto 0);
    p_e3, p_e6 : out std_logic;
    -- the capture view and the state's length (test bench)
    state_ce : out std_logic;                     -- S (system control's ph2_ce)
    h_ce     : out std_logic;                     -- H (system control's ph1_ce)
    lg_ale   : out std_logic;
    lg_a     : out unsigned(7 downto 0);
    dbg_pc   : out unsigned(15 downto 0);
    -- the internal ROM's second port (the core's addition, README 1.7: a loader writes the ROM at run time; unused
    -- (tied as the defaults) the core is the chip): a byte write at a 13-bit byte address, taken at any clock and committed into
    -- the block RAM at the next H; the word at mrom_ra (bits 12 - 1) read at every H without a write
    mrom_we  : in  std_logic := '0';
    mrom_wa  : in  unsigned(12 downto 0) := (others => '0');
    mrom_wd  : in  unsigned(7 downto 0) := (others => '0');
    mrom_ra  : in  unsigned(12 downto 0) := (others => '0');
    mrom_rq  : out unsigned(15 downto 0)
  );
end entity;

architecture rtl of upd78312_core is
  signal rom_en, bown, tpf : std_logic;
  signal ce, rst, run, first, d_ld, bwide, bw_en, spc_ld, zl_nx, t, co_nx, eh : std_logic;
  signal e3c, e6c, n3c : std_logic;
  signal rsq, rsq_n, pcinc, take, qv : unsigned(2 downto 0);
  signal rs_take : unsigned(1 downto 0);
  signal uw : uw_t;
  signal opr : opr_t;
  signal tail : unsigned(6 downto 0);
  signal tr0, bfa, as_o, qb0, qb1, qb2 : unsigned(7 downto 0);
  signal rdata, bfrd, bw_d, psw, psw_nx, sp, pc, ad, dout, spc_v, qt, vec : unsigned(15 downto 0);
  signal bw_sel : unsigned(1 downto 0);
  signal c_busy, c_dcont, c_dlast, c_hold, fx_c, req, qx, rq_take : std_logic;
  signal qxb, pxb : unsigned(7 downto 0);
  signal qn_c : unsigned(1 downto 0);
  signal req_kind : unsigned(3 downto 0);
  signal lvl : unsigned(2 downto 0);
  signal mm, rfm, stbc : unsigned(7 downto 0);
  signal tbc : unsigned(19 downto 0);
  signal sfr_a : unsigned(7 downto 0);
  signal sfr_wd, sfr_rd, s_rd, i_rd : unsigned(15 downto 0);
  signal sfr_we, sfr_re, sfr_wide, s_own, i_own : std_logic;
  signal rom_a : unsigned(12 downto 0);
  signal rom_b : unsigned(7 downto 0);
  signal rom_q : unsigned(15 downto 0) := (others => '0');
  signal ra0 : std_logic := '0';
  -- the internal ROM in two byte lanes (the even and the odd bytes of a word: one block RAM each, written byte by
  -- byte without byte enables)
  function lane(odd : natural) return mromb_t is
    variable r : mromb_t := (others => (others => '0'));
  begin
    if MROM_INIT then
      for i in 0 to 4095 loop r(i) := unsigned(MROM_IMG(16 * i + 8 * odd to 16 * i + 8 * odd + 7)); end loop;
    end if;
    return r;
  end function;
  signal mrom_e : mromb_t := lane(0);
  signal mrom_o : mromb_t := lane(1);
  -- the second port: the pending byte write (any clock), the read word (H)
  signal mw_p : std_logic := '0';
  signal mw_a : unsigned(11 downto 0) := (others => '0');
  signal mw_d : unsigned(7 downto 0) := (others => '0');
  signal mw_be : std_logic_vector(1 downto 0) := "00";
  signal mb_q : unsigned(15 downto 0) := (others => '0');
begin
  sys : entity work.upd78312_sys
    port map (clk => clk, reset_n => reset_n, xtal_ce => xtal_ce, ph1_ce => eh, ph2_ce => ce, rst => rst, run => run,
              rsq_n => rsq_n, rsq => rsq, mm => mm, rfm => rfm, stbc => stbc, tbc => tbc, e3 => e3c,
              e6 => e6c, n3 => n3c, sfr_a => sfr_a, sfr_wd => sfr_wd, sfr_we => sfr_we, sfr_rd => s_rd, sfr_own => s_own);
  -- the datapath's phase strobes (README 1, "The two edges")

  seq : entity work.upd78312_seq
    port map (clk => clk, h_ce => eh, state_ce => ce, psw => psw_nx, zl => zl_nx, t => t, co => co_nx, c_busy => c_busy,
              c_dcont => c_dcont, c_dlast => c_dlast, c_hold => c_hold, qn_c => qn_c, fx_c => fx_c, qv => qv,
              qb0 => qb0, qb1 => qb1, qb2 => qb2, qx => qx, qxb => qxb, pxb => pxb, req => req, req_kind => req_kind, rq_take => rq_take,
              rsq => rsq, rsq_n => rsq_n, uw => uw, run => run, first => first, opr => opr, tail => tail, tr0 => tr0,
              pcinc => pcinc, take => take, rs_take => rs_take, qt => qt);

  dp : entity work.upd78312_dp
    port map (clk => clk, rst => rst, eh => eh, es => ce, run => run, first => first, uw => uw,
              opr => opr, tail => tail, tr0 => tr0, pcinc => pcinc, rdata => rdata, d_ld => d_ld, bfa => bfa, bown => bown,
              bwide => bwide, bfrd => bfrd, bw_en => bw_en, bw_sel => bw_sel, bw_d => bw_d, lvl => lvl,
              msb => x"E0", qt => qt, psw => psw, psw_nx => psw_nx, sp => sp, pc => pc, ad => ad, dout => dout, as_o => as_o, zl_nx => zl_nx,
              t => t, co_nx => co_nx, spc_ld => spc_ld, spc_v => spc_v);

  biu : entity work.upd78312_biu
    port map (clk => clk, rst => rst, h_ce => eh, state_ce => ce, uw => uw, run => run, opr => opr, take => take,
              rs_take => rs_take, rsq => rsq, c_busy => c_busy, c_dcont => c_dcont, c_dlast => c_dlast,
              c_hold => c_hold, qn_c => qn_c, fx_c => fx_c, qv => qv, qb0 => qb0, qb1 => qb1, qb2 => qb2, qx => qx, qxb => qxb, pxb => pxb, ad => ad, dout => dout, as_i => as_o,
              spc_ld => spc_ld, spc_v => spc_v, psw => psw, sp => sp, bfrd => bfrd, rdata => rdata, d_ld => d_ld,
              bfa => bfa, bown => bown, bwide => bwide, bw_en => bw_en, bw_sel => bw_sel, bw_d => bw_d, mm => mm, rfm => rfm,
              tbc => tbc, e3 => e3c, e6 => e6c, n3 => n3c, vec => vec, ea_n => ea_n, tpf => tpf, sfr_a => sfr_a, sfr_wd => sfr_wd,
              sfr_wide => sfr_wide, sfr_we => sfr_we, sfr_re => sfr_re, sfr_rd => sfr_rd,
              rom_a => rom_a, rom_en => rom_en, rom_q => rom_q, rom_b => rom_b, bus_a => bus_a,
              bus_as => bus_as, bus_we => bus_we, bus_rd => bus_rd, bus_wr => bus_wr, bus_dout => bus_dout,
              bus_din => bus_din, bus_wait => bus_wait, lg_ale => lg_ale, lg_a => lg_a);

  ic : entity work.upd78312_ic
    port map (clk => clk, rst => rst, state_ce => ce, ie => psw(9), ie_nx => psw_nx(9), nmi_n => nmi_n,
              nmi_es => p_nmi_es, wdt => p_wdt, prc => p_prc,
              flag_set => p_flag, uw => uw, run => run, take => rq_take, req => req, req_kind => req_kind, vec => vec, lvl => lvl, sfr_a => sfr_a,
              sfr_wd => sfr_wd, sfr_we => sfr_we, sfr_rd => i_rd, sfr_own => i_own, tpf => tpf);

  sfr_rd <= s_rd when s_own = '1' else i_rd when i_own = '1' else p_rd;
  p_a <= sfr_a;
  p_wd <= sfr_wd;
  p_we <= sfr_we and not s_own and not i_own;
  p_re <= sfr_re and not s_own and not i_own;
  p_rst <= rst;
  p_tbc <= tbc;
  p_e3 <= e3c;
  p_e6 <= e6c;
  p_wide <= sfr_wide;                             -- the bus unit's k_wide: loads with CA at the S that ends T1, held
                                                  -- to the next cycle's (README 1)

  -- the internal ROM, 8 KiB: one block RAM of 4 K words of 16 bits with one port at RA, its address register,
  -- which loads the bus unit's path P at H (cpu.md 3.1.5, two-phase.md 2.3): a fetch takes the byte RA's bit 0
  -- selects, a data read the word (the vectors, the CALLT table) or that byte
  -- The second port (the core's addition, README 1.7): a byte write is held (mw_*) and committed at the next H into
  -- the byte lane (mrom_e / mrom_o) its address bit 0 selects; at an H without a write the port reads the word at
  -- mrom_ra (with a write: the old word at the write's address, read first). Port B has the one address of the two. Both ports
  -- act at H only, so the block RAM stays in the core's one constraint (two-phase.md 1.2; tools/mcpgen.py).
  mrom_p : process (clk)
    variable pb : unsigned(11 downto 0);
  begin
    if rising_edge(clk) then
      if eh = '1' and rom_en = '1' then
        rom_q(7 downto 0) <= mrom_e(to_integer(rom_a(12 downto 1)));
        rom_q(15 downto 8) <= mrom_o(to_integer(rom_a(12 downto 1)));
        ra0 <= rom_a(0);
      end if;
      if eh = '1' then                            -- port B: one address, the pending write's or mrom_ra
        if mw_p = '1' then pb := mw_a; else pb := mrom_ra(12 downto 1); end if;
        if mw_p = '1' and mw_be(0) = '1' then mrom_e(to_integer(pb)) <= mw_d; end if;
        if mw_p = '1' and mw_be(1) = '1' then mrom_o(to_integer(pb)) <= mw_d; end if;
        mb_q <= mrom_o(to_integer(pb)) & mrom_e(to_integer(pb));   -- read first
        mw_p <= '0';
      end if;
      if mrom_we = '1' then
        mw_p <= '1'; mw_a <= mrom_wa(12 downto 1); mw_d <= mrom_wd;
        mw_be <= (mrom_wa(0), not mrom_wa(0));
      end if;
    end if;
  end process;
  rom_b <= rom_q(15 downto 8) when ra0 = '1' else rom_q(7 downto 0);
  mrom_rq <= mb_q;

  state_ce <= ce;
  h_ce <= eh;
  dbg_pc <= pc;
end architecture;
