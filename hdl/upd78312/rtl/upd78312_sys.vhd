-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- System control (docs/upd78312/two-phase.md 1.2, 2.5, 7.3; cpu.md 2.1, 2.4, 3.10): the clock generator that makes
-- the two phase enables from the crystal enable, /RESET and the reset sequence, MM, RFM, STBC (CK1; HLT / STP not
-- built), the time base counter and the clock chain (cleared by /RESET).
--   The clock generator (crystal periods, `xtal_ce`): a phase lasts 4 crystal periods with CK1 = 1 (fXX / 8), 1
--   with CK1 = 0 (fXX / 2); the first phase of the state behind a write that changes CK1 lasts 2 (cpu.md 2.1,
--   two-phase.md 7.3: from S that state is 2 + 1; counted from ALE's fall the same is one state of 6 = 4 + 2
--   periods). `ph1_ce` is high in the clock that ends phase 1 (the edge H), `ph2_ce` in the clock that ends
--   phase 2 (the edge S); each is a registered decode, so two enable edges are as far apart as two crystal enables.
--   Everything else loads at S (ph2_ce).
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity upd78312_sys is
  port (
    clk      : in  std_logic;
    reset_n  : in  std_logic;                  -- /RESET (synchronous to clk)
    xtal_ce  : in  std_logic;                  -- one crystal period
    ph1_ce   : out std_logic;                  -- H: the clock that ends phase 1
    ph2_ce   : out std_logic;                  -- S: the clock that ends phase 2 (the state)
    rst      : out std_logic;
    run      : in  std_logic;                  -- the sequencer: the word of this state runs (a reset word stands)
    rsq_n    : out unsigned(2 downto 0);       -- the reset sequence's word for the next state
    rsq      : out unsigned(2 downto 0);       -- ... for this state
    mm, rfm, stbc : out unsigned(7 downto 0);
    tbc      : out unsigned(19 downto 0);
    e3, e6   : out std_logic;                  -- a 3- / 6-state edge at the end of this state
    n3       : out std_logic;                  -- a 3-state edge at the end of the next state
    -- the SFR port
    sfr_a    : in  unsigned(7 downto 0);
    sfr_wd   : in  unsigned(15 downto 0);
    sfr_we   : in  std_logic;                  -- a write cycle's data state (the whole state): stored at its S
    sfr_rd   : out unsigned(15 downto 0);
    sfr_own  : out std_logic
  );
end entity;

architecture rtl of upd78312_sys is
  -- the clock generator (crystal periods)
  signal xc : unsigned(1 downto 0) := (others => '0');
  signal phs : std_logic := '0';               -- 0: phase 1, 1: phase 2
  signal h_ce, s_ce : std_logic := '0';
  signal plen : unsigned(2 downto 0);
  signal sw_n, ck1_n : std_logic;
  -- S
  signal rst_r : std_logic := '1';
  signal rdone : std_logic := '0';
  signal rsq_r : unsigned(2 downto 0) := "000";   -- the reset sequence's word of this state (README 4.1)
  signal rsq_x : unsigned(2 downto 0);
  signal mm_r : unsigned(7 downto 0) := x"30";
  signal rfm_r : unsigned(7 downto 0) := x"10";
  signal stbc_r : unsigned(7 downto 0) := x"20";
  signal sw : std_logic := '0';                -- CK1 changed at the S that started this state
  signal tbc_r : unsigned(19 downto 0) := (others => '0');
  signal ch : unsigned(2 downto 0) := (others => '0');
  constant RESET_VEC : natural := 6;           -- cpu.md 3.10: the vector read's state behind the release
begin
  -- the phase length as the state stands; in the clock of an S edge (s_ce) the prescaler already counts the next
  -- state's first crystal period, so it takes CK1 and the switch as they will be after that edge (with one clock
  -- per crystal period, xtal_ce = '1', there is no clock between)
  sw_n <= '1' when sfr_we = '1' and sfr_a = x"44" and sfr_wd(5) /= stbc_r(5) else '0';
  ck1_n <= sfr_wd(5) when sw_n = '1' else stbc_r(5);
  plen <= "010" when (s_ce = '1' and sw_n = '1' and phs = '0') or (s_ce = '0' and sw = '1' and phs = '0') else
          "100" when (s_ce = '1' and ck1_n = '1') or (s_ce = '0' and stbc_r(5) = '1') else "001";
  gen : process (clk)
  begin
    if rising_edge(clk) then
      h_ce <= '0';
      s_ce <= '0';
      if xtal_ce = '1' then
        if ("0" & xc) + 1 >= plen then
          xc <= (others => '0');
          phs <= not phs;
          if phs = '0' then h_ce <= '1'; else s_ce <= '1'; end if;
        else
          xc <= xc + 1;
        end if;
      end if;
    end if;
  end process;
  ph1_ce <= h_ce;
  ph2_ce <= s_ce;

  st : process (clk)
  begin
    if rising_edge(clk) then
      if s_ce = '1' then
        -- SFR writes (cpu.md 3.1.1: MM, RFM, STBC are the CPU's own), at the S that ends the write's data state;
        -- CK1 acts from the next state (two-phase.md 2.5, 7.3). The bus unit gives sfr_we for FF44H only to MOV
        -- STBC,#byte with its check byte right (README 1.8)
        sw <= '0';
        if sfr_we = '1' then
          if sfr_a = x"40" then mm_r <= sfr_wd(7 downto 0); end if;
          -- RFM keeps RFLV, RFEN, RFT1, RFT0; bits 6, 5, 3, 2 are drawn 0 [M p.238, Figure 8-8] and read 0
          -- (docs/upd78312/generic-audit.md rows 4, 5)
          if sfr_a = x"41" then rfm_r <= sfr_wd(7 downto 0) and x"93"; end if;
          if sfr_a = x"44" and sfr_wd(5) /= stbc_r(5) then             -- HLT / STP: not built
            stbc_r(5) <= sfr_wd(5); sw <= '1';
          end if;
        end if;
        if ch = 5 then ch <= (others => '0'); else ch <= ch + 1; end if;
        -- the time base counts from the release (state 0 = the first state with /RESET high: TBC = 0)
        if rst_r = '0' then tbc_r <= tbc_r + 1; end if;
        rsq_r <= rsq_x;
        if rsq_r = 4 and run = '1' then rdone <= '1'; end if;
        rst_r <= not reset_n;
      end if;
      if reset_n = '0' then
        rst_r <= '1'; rdone <= '0'; sw <= '0'; rsq_r <= "000";
        mm_r <= x"30"; rfm_r <= x"10"; stbc_r <= x"20"; tbc_r <= (others => '0'); ch <= (others => '0');
      end if;
    end if;
  end process;
  rst <= rst_r;
  -- the reset sequence (cpu.md 3.10; README 4.1): its words in order, one per state, a word that stands (the bus
  -- rules: the vector's data state, a refresh in front of J) holding it: 1 the vector read (Ra(VEC), in state
  -- RESET_VEC behind the release), 2 its data state (Rd: D>PC,SPC), 5 6 7 three empty words, 3 J, 4 Jf; then done.
  -- With the vector in the internal ROM: the read in states 6 and 7, J in state 11 (cpu.md 3.10).
  rsq_p : process (all)
  begin
    if rst_r = '1' or rdone = '1' then
      rsq_x <= "000";
    elsif rsq_r = 0 then
      if tbc_r + 1 = RESET_VEC then rsq_x <= "001"; else rsq_x <= "000"; end if;
    elsif run = '0' then
      rsq_x <= rsq_r;
    else
      case to_integer(rsq_r) is
        when 1 => rsq_x <= "010";
        when 2 => rsq_x <= "101";
        when 5 => rsq_x <= "110";
        when 6 => rsq_x <= "111";
        when 7 => rsq_x <= "011";
        when 3 => rsq_x <= "100";
        when others => rsq_x <= "000";
      end case;
    end if;
  end process;
  rsq <= rsq_r;
  rsq_n <= rsq_x;
  mm <= mm_r;
  rfm <= rfm_r;
  stbc <= stbc_r;
  tbc <= tbc_r;
  e3 <= '1' when ch = 2 or ch = 5 else '0';
  e6 <= '1' when ch = 5 else '0';
  n3 <= '1' when ch = 1 or ch = 4 else '0';
  sfr_own <= '1' when sfr_a = x"40" or sfr_a = x"41" or sfr_a = x"44" else '0';
  sfr_rd <= x"00" & mm_r when sfr_a = x"40" else x"00" & rfm_r when sfr_a = x"41" else
            x"00" & stbc_r when sfr_a = x"44" else x"0000";
end architecture;
