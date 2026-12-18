-- Copyright (C) 2026 Sascha Ittner
-- SPDX-License-Identifier: GPL-3.0-or-later
-- The µPD78312's count unit and capture unit (hdl/upd78312/README.md 15; [M] = the user's manual, PDF pages): 4.3.1
-- [M p.96 - 120], Figure 4-11 [M p.97], and 4.3.2 [M p.121 - 124], Figure 4-30 [M p.121], with the rules measured on
-- the chip (cpu.md 6.4).
--   Registers [M p.72 - 74, p.100 - 105, p.122 - 123]: CR00 FF08H, CR01 FF0AH, CR10 FF0CH, CR11 FF0EH, UDC0 FF1CH, UDC1
--   FF1EH (16 bits; not affected by /RESET [M p.97 - 98]: here not reset); UDCC0 FF72H, UDCC1 FF7AH (CS 7, COV 6, CUF 5,
--   U/D 4 (1 down), I/E 3 (1 the CI pin), ENCLR 2, MOD 0; bit 1 reads 0); CRC FF74H (CM00 0, CM01 3, CM10 4, CM11 7:
--   1 = capture; cpu.md 6, Figure 4-14 [M p.103]); CUIM FF70H (ES0 0, CTRLM00 2, CTRLM01 3, ES1 4, CTRLM10 6, CTRLM11
--   7, Figure 4-15 [M p.105]); CPT0 FF10H, CPT1 FF12H (16 bits); CPTM FF64H (MOD0 0, CT0 3, MOD1 4, CT1 7, Figure 4-31
--   [M p.122]); FRCC FF60H (ALV0 0, ENPWM0 1, ALV1 2, ENPWM1 3, CCLK 4, OVF 7, Figure 4-32 [M p.123]: its PWM bits are
--   the PWM unit's, `frcc_pwm` out). Control registers reset to 00H.
--   The clock: the chain's 3-state edge (`e3`, fCLK / 3 [M p.97]). The bus side (cpu.md 3.1.1, 6.1): a read gives the
--   registers of the cycle's last state; a write of UDCn / CRnn / UDCCn is taken "at the unit's clock edge behind the
--   cycle's end, before that edge's count" [C: check-periph-parts A17]: the core stores it at the S that ends the
--   cycle's state 1 (README 1.4) and the unit takes it at the first 3-state edge that ends a cycle state k >= 3 (the
--   bus unit ends the write cycle one state in front of that edge, as the chip: README 15.3). CUIM, CRC, CPTn, CPTM and
--   FRCC are ordinary SFRs (stored at the core's instant).
--   Counting (cpu.md 6.4): UDCn counts at each count clock from the edge after the one that took CS = 1; a write of
--   UDCn while counting reaches the counter and is counted at that edge [A17]; normal mode wraps. Modulo mode (MOD = 1,
--   CRn1 in compare mode): a terminal flip-flop set by the count that brings UDCn to CRn1 (up) or 0000H (down); the
--   next count clears (up) or presets CRn1 (down) in place of counting [M p.108 - 111; A17, A19]; a write of UDCn
--   never sets it, a write while CS = 0 clears it [M p.108]; a CLR clear while counting down sets it ("the preset
--   operation is performed normally" [M p.110]).
--   Compare: CRF00 / CRF01 one state behind the count that makes the match (UDCn = CRn0 / the terminal condition or
--   UDCn = CRn1), CRF10 / CRF11 one count clock later (cpu.md 6.4 [C: A18]).
--   CLRn (P36 / P37's pin): through the remover and an edge detector, CU_CLR_DELAY states behind the pin's rise CRn0
--   captures UDCn (CMn0 = 1; CRFn0 one state behind) and, with ENCLR, UDCn is cleared at the next count clock (at the
--   same edge when that S is one), so the capture holds the count before the clear (cpu.md 6.4 [C: A20, A21]).
--   The capture unit (cpu.md 6.4 [C: A22, A23]): CPTn takes FRC = TBC2 - 17 (CCLK = 1: TBC4 - 19) at UDCn's count clock
--   (CTn = 1) while MODn = 1, none while the counter stands; OVF is set by the carry out of TBC17 / TBC19 and by a
--   write of 1, cleared by a write of 0.
--   The pins (CI0 P30, CTRL0 P31, CI1 P32, CTRL1 P33, CLR0 P36, CLR1 P37 [M p.48 - 49, p.89]): each through a noise
--   remover of CU_PIN_SAMPLES samples at S ([M p.98]: "three system clocks").
--   Known from the manual only (generic MANUAL_ONLY; cpu.md 7): the pin modes 1 - 4 and the external clock (I/E = 1)
--   (off: CUIM is stored, the counter counts as in mode 0 on the internal clock, I/E = 1 gives no clock), COV / CUF
--   (off: never set by the counter), the capture on EXIFn (CTn = 0) and CRn1's capture on TBF (off: none).
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.upd78312_periph_pkg.all;

entity upd78312_count is
  generic (MANUAL_ONLY : boolean := false);
  port (
    clk      : in  std_logic;
    rst      : in  std_logic;
    state_ce : in  std_logic;
    e3       : in  std_logic;                     -- the chain's 3-state edge at the end of this state
    tbc      : in  unsigned(19 downto 0);
    p_a      : in  unsigned(7 downto 0);
    p_wd     : in  unsigned(15 downto 0);
    p_we     : in  std_logic;
    p_wide   : in  std_logic;
    rd       : out unsigned(15 downto 0);
    ci, ctrl, clr : in std_logic_vector(1 downto 0);   -- the pins: CIn, CTRLn, CLRn
    tbf      : in  std_logic;                     -- TBF's set pulse (CRn1 capture)
    exif     : in  std_logic_vector(1 downto 0);  -- EXIF0 / EXIF1's set pulses (CPTn capture, CTn = 0)
    crf      : out std_logic_vector(3 downto 0);  -- CRF00, CRF01, CRF10, CRF11's set pulses (one state)
    frcc_pwm : out unsigned(3 downto 0)           -- FRCC bits 3 - 0 (ENPWM1, ALV1, ENPWM0, ALV0) for the PWM unit
  );
end entity;

architecture rtl of upd78312_count is
  subtype u16 is unsigned(15 downto 0);
  signal udc, cr0, cr1, cpt : cu_a16 := (others => (others => '0'));
  signal udcc : cu_a8 := (others => (others => '0'));
  signal crc, cuim, cptm : unsigned(7 downto 0) := (others => '0');
  signal frcc : unsigned(7 downto 0) := (others => '0');
  signal term, mp0, mp1, clp : std_logic_vector(1 downto 0) := (others => '0');
  signal crf_r, crf_q : std_logic_vector(3 downto 0) := (others => '0');   -- the edge's state, the set pulse
  -- the pins' removers: the samples (S), the filtered levels, the CLR chain
  signal smp : cu_smp_t := (others => (others => '0'));
  signal flt : std_logic_vector(5 downto 0) := (others => '0');   -- CI0, CTRL0, CI1, CTRL1, CLR0, CLR1
  constant CLR_L : natural := CU_CLR_DELAY - CU_PIN_SAMPLES - 2;    -- stages behind the edge register
  signal clc : cu_clc_t := (others => (others => '0'));               -- (0) the edge register, (CLR_L) the output
  -- the stored writes waiting for their edge (two, the older first)
  constant WS0 : cu_wslot := ('0', (others => '0'), (others => '0'), '0', (others => '0'));
  signal wq : cu_wsl_t := (others => WS0);

  function unitreg(a : unsigned(7 downto 0)) return boolean is
  begin
    return a(7 downto 3) = "00001" or a(7 downto 2) = "000111" or a(7 downto 1) = "0111001" or
           a(7 downto 1) = "0111101";                                  -- upd78312_biu's unit_of 1
  end function;
  function wr16(old : u16; a : unsigned(7 downto 0); d : u16; w : std_logic; adr : natural) return u16 is
    variable r : u16 := old;
  begin
    if sfr_wr(a, w, '1', adr) then r(7 downto 0) := sfr_wb(a, d, adr); end if;
    if sfr_wr(a, w, '1', adr + 1) then r(15 downto 8) := sfr_wb(a, d, adr + 1); end if;
    return r;
  end function;
  function b2l(x : boolean) return std_logic is
  begin
    if x then return '1'; else return '0'; end if;
  end function;
begin
  -- the samplers (S): CI0 CTRL0 CI1 CTRL1 CLR0 CLR1
  smpp : process (clk)
    variable pin : std_logic_vector(5 downto 0);
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        pin := clr(1) & clr(0) & ctrl(1) & ci(1) & ctrl(0) & ci(0);
        for i in 0 to 5 loop
          smp(i) <= smp(i)(CU_PIN_SAMPLES - 2 downto 0) & pin(i);
        end loop;
      end if;
    end if;
  end process;

  main : process (clk)
    variable c3 : boolean;
    variable ag : std_logic_vector(5 downto 0);
    variable rs, fl : std_logic_vector(5 downto 0);       -- a rising / falling edge of the filtered level now
    variable udcv, cr0v, cr1v, cptv : cu_a16;
    variable uccv : cu_a8;
    variable termv, mp0v, mp1v, clpv : std_logic_vector(1 downto 0);
    variable crfv : std_logic_vector(3 downto 0);
    variable q : cu_wsl_t;
    variable csold : std_logic_vector(1 downto 0);
    variable mode : natural range 0 to 4;
    variable ev, dn, up_e, dn_e, modu : boolean;
    variable cio, ctl : natural range 0 to 5;
    variable es : std_logic;
    variable frc : u16;
    variable n0, n1 : natural range 0 to 1;
    variable b : unsigned(7 downto 0);
    variable clo : std_logic_vector(1 downto 0);

    procedure take(s : cu_wslot) is
    begin
      for n in 0 to 1 loop
        udcv(n) := wr16(udcv(n), s.a, s.d, s.w, 16#1C# + 2 * n);
        cr0v(n) := wr16(cr0v(n), s.a, s.d, s.w, 16#08# + 4 * n);
        cr1v(n) := wr16(cr1v(n), s.a, s.d, s.w, 16#0A# + 4 * n);
        if sfr_wr(s.a, s.w, '1', 16#72# + 8 * n) then
          b := sfr_wb(s.a, s.d, 16#72# + 8 * n);
          uccv(n) := b and x"FD";
        end if;
        if (sfr_wr(s.a, s.w, '1', 16#1C# + 2 * n) or sfr_wr(s.a, s.w, '1', 16#1D# + 2 * n)) and
           uccv(n)(7) = '0' then
          termv(n) := '0';                                -- a write while the counter stands clears it [M p.108]
        end if;
      end loop;
    end procedure;
  begin
    if rising_edge(clk) then
      if state_ce = '1' then
        c3 := e3 = '1';
        -- the removers' filtered levels and their edges
        for i in 0 to 5 loop
          ag(i) := b2l(smp(i) = (CU_PIN_SAMPLES - 1 downto 0 => smp(i)(0)));
          rs(i) := ag(i) and smp(i)(0) and not flt(i);
          fl(i) := ag(i) and not smp(i)(0) and flt(i);
          if ag(i) = '1' then flt(i) <= smp(i)(0); end if;
        end loop;
        udcv := udc; cr0v := cr0; cr1v := cr1; cptv := cpt; uccv := udcc;
        termv := term; mp0v := mp0; mp1v := mp1; clpv := clp;
        crfv := "0000";
        csold := udcc(1)(7) & udcc(0)(7);
        -- the CLR chain: the rise of the filtered level, then CLR_L stages; its output acts now
        for n in 0 to 1 loop
          clo(n) := clc(n)(CLR_L);
          clc(n) <= clc(n)(CLR_L - 1 downto 0) & rs(4 + n);
          if rst = '1' then clc(n) <= (others => '0'); end if;
        end loop;
        -- the stored writes (the older first)
        q := wq;
        for k in 0 to 1 loop
          if q(k).v = '1' then
            if c3 and q(k).st >= 3 then
              take(q(k));
              q(k).v := '0';
            else
              q(k).st := q(k).st + 1;
            end if;
          end if;
        end loop;
        if q(0).v = '0' then q(0) := q(1); q(1) := WS0; end if;
        -- the capture on CLRn's remover output, the clear behind it (cpu.md 6.4)
        for n in 0 to 1 loop
          if clo(n) = '1' then
            if crc(4 * n) = '1' then cr0v(n) := udc(n); crfv(2 * n) := '1'; end if;
            if uccv(n)(2) = '1' then clpv(n) := '1'; end if;
          end if;
          -- CRn1's capture on TBF (MANUAL_ONLY)
          if MANUAL_ONLY and tbf = '1' and crc(4 * n + 3) = '1' then
            cr1v(n) := udc(n); crfv(2 * n + 1) := '1';
          end if;
        end loop;
        -- the counters
        frc := tbc(17 downto 2);
        if frcc(4) = '1' then frc := tbc(19 downto 4); end if;
        for n in 0 to 1 loop
          cio := 2 * n; ctl := 2 * n + 1;
          es := cuim(4 * n);
          mode := 0;
          if MANUAL_ONLY then
            case std_logic_vector(cuim(4 * n + 3 downto 4 * n + 2)) is
              when "01" => mode := 1;
              when "10" => mode := 2;
              when "11" => if es = '0' then mode := 3; else mode := 4; end if;
              when others => mode := 0;
            end case;
          end if;
          dn := uccv(n)(4) = '1';
          ev := false;
          up_e := (rs(cio) = '1') or (es = '1' and fl(cio) = '1');    -- CIn's valid edge (modes 0 - 2)
          case mode is
            when 0 | 1 =>
              if mode = 1 then dn := flt(ctl) = '1'; end if;         -- CTRLn high: down [M p.113]
              if uccv(n)(3) = '0' then ev := c3; elsif MANUAL_ONLY then ev := up_e; end if;
            when 2 =>
              if uccv(n)(3) = '0' then                               -- internal clock: the pins set the direction
                if rs(ctl) = '1' then dn := true; elsif up_e then dn := false; end if;
                ev := c3;
              else                                                   -- external: CIn up, CTRLn's rise down, both none
                dn_e := rs(ctl) = '1';
                ev := up_e xor dn_e;
                dn := dn_e;
              end if;
            when 3 =>                                                -- CIn's rise, CTRLn's level: high up, low down
              ev := rs(cio) = '1';
              dn := flt(ctl) = '0';
            when 4 =>                                                -- every edge of both [M p.117 - 118] [O: the sense]
              ev := (rs(cio) or fl(cio) or rs(ctl) or fl(ctl)) = '1';
              if rs(cio) = '1' then dn := flt(ctl) = '0';
              elsif fl(cio) = '1' then dn := flt(ctl) = '1';
              elsif rs(ctl) = '1' then dn := flt(cio) = '1';
              elsif fl(ctl) = '1' then dn := flt(cio) = '0'; end if;
          end case;
          uccv(n)(4) := b2l(dn);
          -- the clear behind a CLR at the count clock, in place of its count
          if clpv(n) = '1' and c3 then
            clpv(n) := '0';
            udcv(n) := (others => '0');
            termv(n) := b2l(uccv(n)(0) = '1' and crc(4 * n + 3) = '0' and dn);
            ev := false;
          end if;
          if ev and csold(n) = '1' and uccv(n)(7) = '1' then
            -- channel 1's flags one count clock behind the match
            if n = 1 then crfv(2) := crfv(2) or mp0v(1); crfv(3) := crfv(3) or mp1v(1); end if;
            mp0v(n) := '0'; mp1v(n) := '0';
            -- the capture unit's strobe: UDCn's count clock
            if cptm(4 * n) = '1' and cptm(4 * n + 3) = '1' then cptv(n) := frc; end if;
            modu := uccv(n)(0) = '1' and crc(4 * n + 3) = '0';
            if modu and termv(n) = '1' then
              termv(n) := '0';
              if dn then
                udcv(n) := cr1v(n);
                if MANUAL_ONLY then uccv(n)(5) := '1'; end if;
              else
                udcv(n) := (others => '0');
                if MANUAL_ONLY then uccv(n)(6) := '1'; end if;
              end if;
            else
              if dn then
                if udcv(n) = 0 and not modu and MANUAL_ONLY then uccv(n)(5) := '1'; end if;
                udcv(n) := udcv(n) - 1;
              else
                if udcv(n) = x"FFFF" and not modu and MANUAL_ONLY then uccv(n)(6) := '1'; end if;
                udcv(n) := udcv(n) + 1;
              end if;
              if crc(4 * n) = '0' and udcv(n) = cr0v(n) then
                if n = 0 then crfv(0) := '1'; else mp0v(1) := '1'; end if;
              end if;
              if modu then
                if (dn and udcv(n) = 0) or (not dn and udcv(n) = cr1v(n)) then
                  termv(n) := '1';
                  if n = 0 then crfv(1) := '1'; else mp1v(1) := '1'; end if;
                end if;
              elsif crc(4 * n + 3) = '0' and udcv(n) = cr1v(n) then
                if n = 0 then crfv(1) := '1'; else mp1v(1) := '1'; end if;
              end if;
            end if;
          end if;
          -- the capture unit's strobe on EXIFn (CTn = 0, MANUAL_ONLY)
          if MANUAL_ONLY and exif(n) = '1' and cptm(4 * n) = '1' and cptm(4 * n + 3) = '0' then cptv(n) := frc; end if;
        end loop;
        udc <= udcv; cr0 <= cr0v; cr1 <= cr1v; udcc <= uccv; term <= termv; mp0 <= mp0v; mp1 <= mp1v; clp <= clpv;
        cpt <= cptv;
        crf_r <= crfv;
        crf_q <= crf_r;
        -- FRCC's OVF: the carry out of TBC17 (CCLK = 1: TBC19)
        if (frcc(4) = '0' and tbc(17 downto 0) = (17 downto 0 => '1')) or
           (frcc(4) = '1' and tbc(19 downto 0) = (19 downto 0 => '1')) then
          frcc(7) <= '1';
        end if;
        -- the ordinary SFRs at the core's instant (README 1.4)
        if sfr_wr(p_a, p_wide, p_we, 16#60#) then frcc <= sfr_wb(p_a, p_wd, 16#60#) and x"9F"; end if;
        if sfr_wr(p_a, p_wide, p_we, 16#64#) then cptm <= sfr_wb(p_a, p_wd, 16#64#) and x"99"; end if;
        if sfr_wr(p_a, p_wide, p_we, 16#70#) then cuim <= sfr_wb(p_a, p_wd, 16#70#) and x"DD"; end if;
        if sfr_wr(p_a, p_wide, p_we, 16#74#) then crc <= sfr_wb(p_a, p_wd, 16#74#) and x"99"; end if;
        for n in 0 to 1 loop
          if sfr_wr(p_a, p_wide, p_we, 16#10# + 2 * n) or sfr_wr(p_a, p_wide, p_we, 16#11# + 2 * n) then
            cpt(n) <= wr16(cptv(n), p_a, p_wd, p_wide, 16#10# + 2 * n);
          end if;
        end loop;
        -- a unit register's write: held for its edge
        if p_we = '1' and unitreg(p_a) then
          if q(0).v = '0' then q(0) := ('1', p_a, p_wd, p_wide, "010");
          else q(1) := ('1', p_a, p_wd, p_wide, "010"); end if;
        end if;
        wq <= q;
        if rst = '1' then
          udcc <= (others => (others => '0')); crc <= (others => '0'); cuim <= (others => '0');
          cptm <= (others => '0'); frcc <= (others => '0'); term <= "00"; mp0 <= "00"; mp1 <= "00"; clp <= "00";
          crf_r <= "0000"; crf_q <= "0000"; wq <= (others => WS0);
        end if;
      end if;
    end if;
  end process;

  crf <= crf_q;
  frcc_pwm <= frcc(3 downto 0);

  rdp : process (all)
    -- the byte at address a: a(0) selects the byte of a 16-bit register, a(1) its channel (CRn0 / CRn1: a(2))
    function byte(a : unsigned(7 downto 0); u, c0, c1, cp : cu_a16; uc : cu_a8; crc_v, cuim_v, cptm_v, frcc_v : unsigned)
      return unsigned is
      variable r : u16;
    begin
      if a(7 downto 3) = "00001" then                          -- CR00 08H, CR01 0AH, CR10 0CH, CR11 0EH
        if a(1) = '0' then r := c0(to_integer(a(2 downto 2))); else r := c1(to_integer(a(2 downto 2))); end if;
      elsif a(7 downto 2) = "000100" then                      -- CPT0 10H, CPT1 12H
        r := cp(to_integer(a(1 downto 1)));
      elsif a(7 downto 2) = "000111" then                      -- UDC0 1CH, UDC1 1EH
        r := u(to_integer(a(1 downto 1)));
      else
        case to_integer(a) is
          when 16#60# => return frcc_v;
          when 16#64# => return cptm_v;
          when 16#70# => return cuim_v;
          when 16#72# => return uc(0);
          when 16#74# => return crc_v;
          when 16#7A# => return uc(1);
          when others => return x"FF";
        end case;
      end if;
      if a(0) = '0' then return r(7 downto 0); else return r(15 downto 8); end if;
    end function;
  begin
    rd <= byte(p_a + 1, udc, cr0, cr1, cpt, udcc, crc, cuim, cptm, frcc) &
          byte(p_a, udc, cr0, cr1, cpt, udcc, crc, cuim, cptm, frcc);
  end process;
end architecture;
