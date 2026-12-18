-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312's analog-to-digital converter (hdl/upd78312/README.md 17; [M] = the user's manual, PDF pages): 4.5
-- [M p.165 - 171], Figure 4-57 (the block) [M p.166], Figure 4-58 (ADM) [M p.168], with the rules measured on the
-- chip (cpu.md 6.7) and the core's outside as README 17 decides it [O].
--   The block [M p.165 - 166]: four inputs AN0 - AN3 and the trigger P23/INTE2 into one input circuit controlled by
--   ADM; the selected input sampled and held; SAR (8) set bit by bit against the resistor string's taps by "Control";
--   "When 8-bit comparison terminates ... The result is latch-input to the ADCR register and the interrupt request
--   flag (ADF) is set to 1." The core has no comparator: per channel an 8-bit value `an`, a start pulse `ad_start`
--   out and a busy input `ad_busy` (README 17); SAR takes the selected value at the conversion's end
--   (the decided "the value is latched at the end") and moves into ADCR with ADF's pulse, as the block's SAR -> ADCR.
--   Registers: ADM FF68H [M p.168; reset 00H]: CS 7, TRG 6, FR 4, ANI1 - 0 2 - 1, MS 0 (bits 5 and 3 "0": read 0 [O]);
--   read back as written (CS is never cleared by the hardware: "continued until the ADM register is rewritten"
--   [M p.169]). ADCR FF6AH, read only [M p.73]; "not affected by RESET input" [M p.169]: no reset, power-up FFH [O].
--   The sequencer (cpu.md 6.7 [C: check-periph-parts A28]): ten steps of 12 states (FR = 1, "120 states") or 18
--   (FR = 0, "180 states") [M p.168], counted on the timer chain's 6-state edges (`e6`: the S that ends a state with
--   e6 = 1) behind a divider by 2 / 3 that the start resets; the data sheet's sampling time is 24 / 36 states [M
--   p.476]: two steps sample, eight steps decide one SAR bit each. The start: CS = 1 written with TRG = 0 is taken
--   at the first 6-state edge whose state is AD_START_ST - 1 or more states behind the write cycle's first state (the
--   core stores the write at the S that ends the cycle's state 1, README 1.4; AD_START_ST in upd78312_periph_pkg); with
--   TRG = 1 nothing runs until EXIF2's set pulse ("a valid edge ... (INTE2), conversion operation is initialized and
--   performed consecutively" [M p.167]), which starts it at the first 6-state edge at or behind the pulse (the timer's
--   TRG, cpu.md 6.7), and every later pulse re-initialises it. The end: the tenth step's edge, or with the selected
--   channel's busy high at that edge the first S behind it that samples busy low (the stretch, README 17:
--   "busy counts only if it rises before the chip's time is over"). At the end SAR takes an(sel); ADCR := SAR and ADF's
--   set pulse in the state behind (ADF "one state behind the tenth step's edge, ADCR and ADF change together",
--   cpu.md 6.7; the timer's form f -> r -> q). The next conversion starts at once ("regardless of whether or not an
--   interrupt request is acknowledged" [M p.169]): at the end's edge, behind a stretch at the first 6-state edge at or
--   behind the end [O]; in scan mode on the next input AN0 ... ANI1-0 [M p.169], in select mode
--   on the same. Any write of ADM stops the conversion (stretched or not), "then initialized. In this case, the ADF
--   flag is not set and the ADCR register is not updated." [M p.169]; CS = 0 stops [M p.167].
--   `ad_start(k)`: one state, in the state behind the start's S, for the channel then converted (the first start,
--   every automatic restart, every TRG restart; none when a write stops a conversion). `ad_busy(k)` and `an(k)` are
--   sampled at S (the top level synchronises them, README 6). Busy tied '0' = the chip, state for state.
--   Macro service (ADMS FFE1H, not built) is the controller's; its request is ADF itself.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_periph_pkg.all;

entity upd78312_adc is
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;
    state_ce : in  std_logic;
    e6       : in  std_logic;                     -- the chain's 6-state edge at the end of this state
    p_a      : in  unsigned(7 downto 0);
    p_wd     : in  unsigned(15 downto 0);
    p_we     : in  std_logic;
    p_wide   : in  std_logic;
    rd       : out unsigned(15 downto 0);
    exif2    : in  std_logic;                     -- EXIF2's set pulse (TRG)
    an       : in  adc_an_t;                      -- AN0 - AN3: the converted values
    ad_start : out std_logic_vector(3 downto 0);  -- the conversion's start, one state, per channel
    ad_busy  : in  std_logic_vector(3 downto 0);  -- per channel: high stretches a conversion (the header)
    adf      : out std_logic                      -- ADF's set pulse (one state)
  );
end entity;

architecture rtl of upd78312_adc is
  signal adm : unsigned(7 downto 0) := (others => '0');
  signal adcr : unsigned(7 downto 0) := (others => '1');          -- no reset [M p.169]; power-up FFH [O]
  signal sar : unsigned(7 downto 0) := (others => '1');
  signal dl : std_logic_vector(AD_START_ST - 3 downto 0) := (others => '0');   -- the write's way to the sequencer
  signal pend : std_logic := '0';                                  -- a start waiting for a 6-state edge
  signal run : std_logic := '0';                                   -- the ten steps count
  signal hold : std_logic := '0';                                  -- the chip's time is over, busy still high
  signal dv : unsigned(1 downto 0) := (others => '0');             -- the step divider (6-state edges in this step)
  signal stp : unsigned(3 downto 0) := (others => '0');            -- steps done
  signal sel : unsigned(1 downto 0) := (others => '0');            -- the input converted
  signal adf_r, adf_q : std_logic := '0';                          -- the end's state, ADF's set pulse
  signal st_q : std_logic_vector(3 downto 0) := (others => '0');   -- ad_start
begin
  process (clk)
    variable w : unsigned(7 downto 0);
    variable c6, go, fin : boolean;
    variable sl : unsigned(1 downto 0);
    variable st : std_logic_vector(3 downto 0);
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        c6 := e6 = '1';
        go := false;
        fin := false;
        sl := sel;
        st := "0000";
        adf_r <= '0';
        -- the write: stop, initialise; CS = 1 with TRG = 0 a start on its way [M p.167, p.169]
        if sfr_wr(p_a, p_wide, p_we, 16#68#) then
          w := sfr_wb(p_a, p_wd, 16#68#) and x"D7";
          adm <= w;
          run <= '0'; hold <= '0'; pend <= '0';
          dl <= (others => '0');
          dl(0) <= w(7) and not w(6);
          if w(0) = '1' then sel <= w(2 downto 1); else sel <= "00"; end if;
        else
          for i in dl'high downto 1 loop dl(i) <= dl(i - 1); end loop;
          dl(0) <= '0';
          if adm(7) = '1' and adm(6) = '1' and exif2 = '1' then        -- TRG: initialised, then started
            if adm(0) = '1' then sl := adm(2 downto 1); else sl := "00"; end if;
            go := true;
          elsif dl(dl'high) = '1' or pend = '1' then
            go := true;
          elsif run = '1' and c6 then                                  -- one 6-state edge of the running step
            if (adm(4) = '1' and dv = 1) or dv = 2 then                -- FR = 1: 2 edges (12 states), FR = 0: 3 (18)
              dv <= "00";
              stp <= stp + 1;
              if stp = 9 then                                          -- the tenth step: the chip's time is over
                if ad_busy(to_integer(sel)) = '1' then
                  run <= '0'; hold <= '1';
                else
                  fin := true;
                end if;
              end if;
            else
              dv <= dv + 1;
            end if;
          elsif hold = '1' and ad_busy(to_integer(sel)) = '0' then     -- the stretch's end
            fin := true;
          end if;
          if fin then
            sar <= an(to_integer(sel));
            adf_r <= '1';
            hold <= '0';
            if adm(0) = '0' and sel /= adm(2 downto 1) then sl := sel + 1;   -- scan: AN0 ... ANI1-0
            elsif adm(0) = '0' then sl := "00";
            end if;
            go := true;
          end if;
          if go then
            if c6 then                                                 -- the start: the divider and the steps reset
              run <= '1'; pend <= '0'; hold <= '0';
              dv <= "00"; stp <= (others => '0');
              st(to_integer(sl)) := '1';
            else
              run <= '0'; hold <= '0'; pend <= '1';
            end if;
          end if;
          sel <= sl;
        end if;
        if adf_r = '1' then adcr <= sar; end if;                       -- ADCR with ADF's pulse (the header)
        adf_q <= adf_r;
        st_q <= st;
        if rst = '1' then
          adm <= (others => '0'); dl <= (others => '0'); pend <= '0'; run <= '0'; hold <= '0'; sel <= "00";
          adf_r <= '0'; adf_q <= '0'; st_q <= "0000";
        end if;
      end if;
    end if;
  end process;
  adf <= adf_q;
  ad_start <= st_q;
  rdp : process (all)
    function byte(a : unsigned(7 downto 0); adm_v, adcr_v : unsigned(7 downto 0)) return unsigned is
    begin
      case to_integer(a) is
        when 16#68# => return adm_v;
        when 16#6A# => return adcr_v;
        when others => return x"FF";
      end case;
    end function;
  begin
    rd <= byte(p_a + 1, adm, adcr) & byte(p_a, adm, adcr);
  end process;
end architecture;
