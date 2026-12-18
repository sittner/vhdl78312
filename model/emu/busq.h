/* Copyright (C) 2026 Sascha Ittner */
/* SPDX-License-Identifier: GPL-3.0-or-later */
// uPD78312 bus unit, prefetch queue and execution-unit sequencing, state by state: the C++ form of
// hdl/upd78312/seqmodel/busq.py, for arbitrary programs.
// The CPU model (cpu78k3_cycle.cpp) executes an instruction functionally, turns it into a micro-program with the real
// addresses and data, and run() advances the time until that micro-program is finished.
//
// Each state t:
//   1. the bus unit completes a cycle ending at t (a fetched byte enters the queue at t);
//   2. the execution unit runs its micro-program as far as it can at t;
//   3. if the bus is idle: a pending data request starts (data before prefetch); otherwise a fetch starts when the
//      queue has room. The bus unit does not look ahead: a fetch that can start, starts.
// The bus unit sees a slot the execution unit frees one state later (a byte that arrives while the execution unit
// waits for it never counts). Operand bytes kept in the queue for a data cycle (address, immediate) leave it when that cycle starts.
//
// Code in internal RAM (fetch region 2; captured 2026-11-17, sets q6 / q6b / q6c): the bus unit does not prefetch there.
// A fetch (3 states, ALE only) starts one state after the execution unit asks for bytes that are not in the queue
// ("need"): the next opcode once the previous instruction is finished (a read has delivered its data), or the rest of
// the instruction once its first byte is taken (for some classes one state later: `ask`). The burst goes on while the
// need lasts; the bus unit sees its end one state late, so one more byte is fetched when the queue has room.
// The execution unit stands still during these cycles and goes on when the burst ends. A branch target in internal
// RAM gets a 2-state cycle with its address that delivers nothing; the first burst fetches the target byte.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <vector>

namespace upd78k3 {

enum class BK : uint8_t { R, W, I, PR, PW, TR, TW, X };   // external read / write, internal (ALE only), counter unit
                                                  // read / write (ends on the 3-state counter clock), timer unit read /
                                                  // write (ends on the 6-state timer clock), held (bus busy, no ALE)

struct MStep {
	enum Op : uint8_t { TAKE, PEEK, EXEC, BUS, RELEASE, STOP, BRANCH, FRESH, WAITBYTE, UNTIL } op = EXEC;   // UNTIL: until n states after the opcode was taken; WAITBYTE: until the next
	                                                                                        // byte is in the queue (not taken); FRESH: n states if the byte
	                                                                                        // just taken came in this state
	int n = 0;             // TAKE / PEEK: bytes; EXEC: states; BUS: length; BRANCH: extra state before the target fetch
	BK kind = BK::X;       // BUS
	bool gap = false;      // BUS: not in the state right after a fetch ends
	bool wr = false;       // BUS: a write (for the trace; internal cycles do not show the direction on the bus)
	int addr = -1;         // BUS: address, -1 unknown; BRANCH: target
	int data = -1;         // BUS: data, -1 unknown
	int dbytes = 1;        // BUS: data width (internal cycles move 16-bit words in one cycle)
	int set_m = -1;        // BUS: a write to MM: the wait count that applies to the cycles starting after this one ends
	bool serial = false;   // TAKE / PEEK: bytes that wait in the queue are taken one per state
	bool async = false;    // BUS: the execution unit does not wait for the cycle (a branch computes its target meanwhile)
	bool first = false;    // BUS: it goes before a fetch also when asked for in the state a fetch ends
	bool pre = false;      // BUS: asked for one state before it can start (the next element of a string): it is an old
	                       // request when a fetch ends in the state it can start, and goes first
};

struct BusRec {            // one bus cycle, reported when it starts
	uint64_t t;            // state of its first state (ALE)
	char kind;             // 'F' external fetch, 'f' internal fetch (ROM / RAM), 'q' internal-ROM fetch without ALE, 'R' / 'W' external data,
	                       // 'I' internal data cycle, 'X' bus held without ALE
	bool wr;
	int addr, data, dbytes, len;
};

class BusQ {
public:
	int qsize = 3;                               // bytes, including the opcode of the executing instruction

	// One divider chain: the counter-unit clock has 3 states, the timer-unit clock 6. A counter-unit read ends on
	// phase 0 of the 3, a write on phase 2; timer-unit reads and writes end on phase 0 of the 6, which is a counter
	// read phase. set_clk_phase() sets both from one phase (0-5) of state 0.
	// After /RESET the chain is in one of 3 of its 6 phases: the divide-by-2 is cleared, the divide-by-3 before it runs
	// through reset (measured 2026-11-17 over 24 warm resets: phase 2, 3 or 4 here). The default is one of them.
	int pclk = 3, pclk_phase = 2;                // counter-unit clock: period in states, phase of state 0
	int tclk = 6, tclk_phase = 2;                // timer-unit clock
	void set_clk_phase(int ph) { tclk_phase = ((ph % 6) + 6) % 6; pclk_phase = tclk_phase % 3; }
	int m = 0;                                   // MM.PW1-0: wait states of external cycles (set by the cycle that writes MM)
	std::function<int(uint16_t)> fetch_region;   // 0 external (4 + m), 1 internal ROM (2), 2 internal RAM (3, not measured in detail)
	std::function<uint8_t(uint16_t)> peek;       // code byte for the trace
	std::function<void(const BusRec &)> on_cycle;
	uint64_t t = 0;                              // current state
	uint64_t fetches = 0, dropped = 0, resync = 0;
	struct TuCycle { int addr; int64_t end; bool wr; int dbytes; };
	std::vector<TuCycle> tu_log;                 // counter- and timer-unit cycles since its user last cleared it: address, the state they end in

	void reset(uint16_t pc) {
		t = 0; queue_.clear(); fetch_addr_ = ptr_ = pc;
		bus_ = 0; bus_end_ = 0; fetch_keep_ = false; last_fetch_end_ = -10; block_until_ = 0;
		req_valid_ = false; force_ = false; eu_wait_ = 0; eu_bus_ = false; cur_early_ = false; last_ext_ = true;
		phase1_done_ = false; snap_ = 0; arrived_ = -1; m_next_ = -1;
		need_prev_ = false; bus_ram_ = false; bus_wr_ = false; t_op_ = -1;
	}

	// Run one micro-program to its end. op_addr: address of the opcode byte, which keeps its queue slot until the
	// program ends (or RELEASE); -1 for sequences without an opcode (interrupt entry, macro service).
	// the state the next instruction byte is (or will be) in the queue: when the next instruction can start
	int64_t next_byte_time() const {
		if (have(ptr_)) return t;
		if (bus_ == 'F' && fetch_keep_ && bus_addr_ == ptr_) return bus_end_;
		return t + 4;
	}
	bool stuck = false;                          // a micro-program did not finish (a model error): set by run()
	// ins_len, ask, ntake: for code in internal RAM: the instruction's length (the request made with the first byte
	// covers all of it), whether that request comes one state after the opcode is taken, and the number of bytes from
	// the opcode on that the program takes (the rest stays in the queue for the data cycle)
	// skip: bytes before the opcode that run as a step of their own (the 01 prefix; the first byte of the 08 page):
	// until the byte after them is taken the request is for one byte
	// keep_ofs: the byte whose slot lasts to the end of the instruction (0: the opcode; n: the byte n behind it, the
	// bytes before it are freed as they are taken)
	void run(const std::vector<MStep> &prog, int op_addr, int ins_len = 1, int ask = 0, int ntake = -1, int skip = 0, int keep_ofs = 0) {
		size_t pc = 0;
		uint64_t t_start = t;
		int rem = -1;
		bool op_taken = false, blocked_bytes = false;
		uint16_t blocked_last = 0;
		int64_t step_t = -1;
		const bool ram_code = op_addr >= 0 && is_ram((uint16_t)op_addr);
		const bool rom_code = op_addr >= 0 && fetch_region && fetch_region((uint16_t)op_addr) == 1;
		const uint16_t ins_last = (uint16_t)(op_addr + ins_len - 1);
		if (ntake < 0) ntake = ins_len;
		const uint16_t op_first = (uint16_t)(op_addr + skip);
		int keep = op_addr >= 0 ? (uint16_t)(op_addr + keep_ofs) : -1;
		take_lo_ = (uint16_t)(op_first + 1); take_n_ = op_addr >= 0 && !keep_ofs ? ntake - 1 - skip : 0;
		if (op_addr >= 0 && (uint16_t)op_addr != ptr_) {   // the previous program did not end where this one starts:
			resync++;                                       // a missing branch step; refetch (not a chip behaviour)
			flush();
			fetch_addr_ = ptr_ = op_addr;
			block_until_ = t; force_ = true;
		}
		for (;;) {
			if (!phase1_done_) { complete(); phase1_done_ = true; ram_start(); }
			// 2. execution unit (it stands still during a fetch cycle in internal RAM, from the state after its start)
			bool gated = bus_ == 'F' && bus_ram_ && (gate_from_ < (int64_t)t || gate_now_);
			if (gated && eu_wait_ >= (int64_t)t) eu_wait_++;      // its exec states do not run either
			bool blocked = gated;
			while (!blocked && !eu_bus_ && (int64_t)t >= eu_wait_) {
				if (pc >= prog.size()) {
					free_below(-1);                         // the opcode's slot is freed at the end
					take_n_ = 0;
					return;
				}
				blocked_bytes = false;
				const MStep &st = prog[pc];
				switch (st.op) {
				case MStep::TAKE: case MStep::PEEK:
					if (rem < 0) { rem = st.n; step_t = t; }
				{
					bool pause = false;
					while (rem && have(ptr_)) {             // one byte at a time, as the bytes arrive
						if (st.serial && last_take_ == (int64_t)t) { eu_wait_ = t + 1; pause = true; break; }
						// code in the internal ROM: a byte that comes in in the very state it is first wanted is taken one
						// state later (not an opcode; not a byte the execution unit has been waiting for) [F: 1 capture, code in the measured chip's mask ROM; the records are not part of this repository]
						if (rom_code && arrived_ >= 0 && (uint16_t)arrived_ == ptr_ && !(op_addr >= 0 && ptr_ == (uint16_t)op_addr)
						    && std::max<int64_t>(step_t, st.serial ? last_take_ + 1 : 0) == (int64_t)t
						    && rom_late_ != (int64_t)t) { rom_late_ = t + 1; eu_wait_ = t + 1; pause = true; break; }
						fresh_ = arrived_ >= 0 && (uint16_t)arrived_ == ptr_;
						if (op_addr >= 0 && ptr_ == op_first) { op_taken = true; t_op_ = t; }
						ptr_++; rem--; last_take_ = t;
						if (st.op == MStep::TAKE || (keep_ofs && (int16_t)((uint16_t)keep - ptr_) >= 0)) free_below(keep);
					}
					if (pause) break;
				}
					if (rem) { blocked = true; waiting_ = true; blocked_bytes = true; blocked_last = (uint16_t)(ptr_ + rem - 1); break; }
					if (st.op == MStep::TAKE) free_below(keep);
					rem = -1; pc++;
					break;
				case MStep::EXEC: eu_wait_ = t + st.n; pc++; break;
				case MStep::FRESH: if (fresh_) eu_wait_ = t + st.n; pc++; break;
				case MStep::UNTIL: eu_wait_ = std::max<int64_t>(t, t_op_ + st.n); pc++; break;
				case MStep::WAITBYTE: if (have(ptr_)) pc++; else blocked = true; break;
				case MStep::BUS:
					if (req_valid_) { blocked = true; break; }   // a request of the previous program has not started yet
					// the last bus cycle of a program: the next decode overlaps it; the execution unit goes on once
					// the cycle has started
					req_ = st; req_early_ = pc == prog.size() - 1; req_valid_ = true; req_t_ = t;
					req_from_ = st.pre ? t + 1 : t;
					if (!st.async) eu_bus_ = true;
					pc++;
					break;
				case MStep::STOP:                           // flush, no prefetch until the next branch
					flush();
					force_ = false;                         // a target fetch that has not started yet is dropped too
					block_until_ = INT64_MAX;
					pc++;
					break;
				case MStep::RELEASE: free_below(-1); op_addr = -1; keep = -1; pc++; break;
				case MStep::BRANCH: {
					flush();
					fetch_addr_ = ptr_ = (uint16_t)st.addr;
					// the target fetch: 1 state after the bus is free (external address setup); none for an internal
					// target or after an internal cycle
					int extra = fetch_region && fetch_region(fetch_addr_) ? 0 : st.n;
					// a sequential fetch in the internal ROM is not on the bus and does not hold up the target fetch
					// (bench: RET in the mask ROM back into internal RAM)
					if (bus_ == 'F' && bus_rom_) bus_ = 0;
					if (bus_) block_until_ = std::max<int64_t>(t + extra, bus_end_ + (last_ext_ ? extra : 0));
					else block_until_ = t + extra;
					force_ = true;                          // the target fetch goes before pending data requests
					pc++;
					break;
				}
				}
			}
			arbitrate(keep);
			// the need for bytes as the bus unit sees it in the next state (code in internal RAM): the opcode when the
			// execution unit waits for it; with the opcode taken, the rest of the instruction (from `ask` states after
			// the opcode). Not while a read is running or asked for: its data belongs to the instruction before.
			{
				bool need = false;
				if (ram_code || (op_addr < 0 && is_ram(fetch_addr_))) {
					if (op_taken && ins_len > 1) need = !have(ins_last) && (int16_t)(ins_last - ptr_) >= 0 && (int64_t)t >= t_op_ + ask;
					else need = blocked_bytes && !have(op_taken || op_addr < 0 ? blocked_last : ptr_);   // an opcode: 1 byte
				}
				bool rd_busy = (bus_ == 'D' && !bus_wr_ && bus_end_ > (int64_t)t) || (req_valid_ && !req_.wr && req_.kind != BK::X);
				rd_busy = rd_busy || (bus_ == 'F' && bus_ram_ && !fetch_keep_ && bus_end_ > (int64_t)t);   // nor during a target cycle
				need_prev_ = need && !rd_busy;
			}
			t++;
			phase1_done_ = false;
			if (t - t_start > 100000) {             // a micro-program that cannot finish: a model error
				stuck = true;
				fprintf(stderr, "busq: stuck at step %zu of %zu, ptr %04X, fetch %04X, queue %zu, bus %c, t %llu\n",
					pc, prog.size(), ptr_, fetch_addr_, queue_.size(), bus_ ? bus_ : '-', (unsigned long long)t);
				return;
			}
		}
	}

private:
	struct QE { uint16_t addr; };
	std::vector<QE> queue_;                  // fetched bytes not yet freed, in address order
	uint16_t fetch_addr_ = 0, ptr_ = 0;      // next prefetch address; next byte the execution unit looks at
	char bus_ = 0;                           // 0 idle, 'F' fetch, 'D' data
	int64_t bus_end_ = 0, last_fetch_end_ = -10, block_until_ = 0, eu_wait_ = 0;
	uint16_t bus_addr_ = 0;
	bool fetch_keep_ = false;                // the fetch in progress enters the queue (false: dropped by a flush)
	MStep req_; bool req_valid_ = false, req_early_ = false;
	int64_t req_t_ = -1, req_from_ = -1;     // the state the request was made in; the first state it can start in
	bool force_ = false, eu_bus_ = false, cur_early_ = false, last_ext_ = true, phase1_done_ = false;
	int snap_ = 0, arrived_ = -1;            // queue fill after the bus completion of this state; the byte that came in
	bool fresh_ = false;                     // the byte taken last came in in the state it was taken
	int64_t last_take_ = -1;                 // the state the last byte was taken in
	bool waiting_ = false, was_waiting_ = false;   // the execution unit waits for a byte (this state / the state before)
	int m_next_ = -1;                        // wait count written by the data cycle in progress
	int64_t rom_end_ = -1;                   // the state the last internal-ROM fetch ends in
	int64_t rom_late_ = -1;                  // internal ROM: the state a byte that came in when first wanted is taken in
	bool need_prev_ = false;                 // code in internal RAM: the execution unit asked for bytes in the state before
	bool bus_ram_ = false, bus_wr_ = false;  // the cycle in progress: a fetch in internal RAM; a write
	bool bus_rom_ = false;                   // the fetch in progress is a sequential one in the internal ROM
	bool gate_now_ = false;                  // the fetch in progress stops the execution unit in its first state too
	int64_t t_op_ = -1, gate_from_ = -1;     // the state the opcode was taken in; the state the fetch in progress started
	uint16_t take_lo_ = 0; int take_n_ = 0;  // the bytes the running instruction takes (they go to the execution unit that
	                                         // waits for them and hold no queue slot)

	bool is_ram(uint16_t a) const { return fetch_region && fetch_region(a) == 2; }
	// a fetch in internal RAM: starts before the execution unit's step, which then does not run
	void ram_start() {
		if (bus_ || !need_prev_ || req_valid_ || force_ || !is_ram(fetch_addr_) || (int64_t)t < block_until_) return;
		int fill = 0;
		for (auto &q : queue_) if (!(take_n_ > 0 && (uint16_t)(q.addr - take_lo_) < (uint16_t)take_n_)) fill++;
		if (fill >= qsize) return;
		if (on_cycle) on_cycle({t, 'f', false, fetch_addr_, peek ? peek(fetch_addr_) : -1, 1, 3});
		bus_ = 'F'; bus_end_ = t + 3; bus_addr_ = fetch_addr_; fetch_keep_ = true; bus_ram_ = true; gate_from_ = t; gate_now_ = true;
		last_ext_ = false;
		fetch_addr_++;
		fetches++;
	}

	bool have(uint16_t a) const { for (auto &q : queue_) if (q.addr == a) return true; return false; }
	void flush() { queue_.clear(); snap_ = 0; arrived_ = -1; if (bus_ == 'F' && fetch_keep_) { fetch_keep_ = false; dropped++; } }
	// free the bytes the execution unit has passed (below ptr_), except the opcode at keep
	void free_below(int keep) {
		size_t w = 0;
		for (auto &q : queue_)
			if ((int16_t)(q.addr - ptr_) >= 0 || (keep >= 0 && q.addr == (uint16_t)keep)) queue_[w++] = q;
		queue_.resize(w);
	}
	void complete() {                        // 1. bus completion
		arrived_ = -1;
		if (bus_ && bus_end_ == (int64_t)t) {
			if (bus_ == 'F') {
				if (fetch_keep_) { queue_.push_back({bus_addr_}); arrived_ = bus_addr_; }
				last_fetch_end_ = t;
				bus_ram_ = false;
			} else {
				if (!cur_early_) eu_bus_ = false;
				if (m_next_ >= 0) { m = m_next_; m_next_ = -1; }   // a write to MM has ended
			}
			bus_ = 0;
		}
		snap_ = (int)queue_.size();          // the queue as the bus unit sees it in this state
		was_waiting_ = waiting_;             // the execution unit was waiting for a byte when this state began
		waiting_ = false;
	}
	void arbitrate(int op_addr) {            // 3. arbitration
		// a sequential fetch in the internal ROM is not a bus cycle: a data request (or a branch target) does not wait
		// for it; the byte is fetched again afterwards (bench: DEC r ; RET in the mask ROM: the pop right after RET)
		if (bus_ == 'F' && bus_rom_ && ((req_valid_ && !force_) || (force_ && (int64_t)t >= block_until_))) {
			bus_ = 0; fetch_addr_ = bus_addr_; rom_end_ = -1;
		}
		if (bus_) return;
		// the fill the bus unit sees: slots freed in this state do not count yet, except the byte that came in and
		// was used at once
		int vis = snap_ - (arrived_ >= 0 && was_waiting_ && !have((uint16_t)arrived_) ? 1 : 0);
		// a ROM fetch sees a freed slot in the same state [F: 2 captures, code in the measured chip's mask ROM; the records are not part of this repository]
		if (fetch_region && fetch_region(fetch_addr_) == 1) vis = (int)queue_.size();
		// a request made in the very state a fetch ends does not stop the next fetch when the queue has room: the bus
		// unit goes on fetching, the data cycle follows (bench: POP's first read after NOP, and at m = 1). Not when the
		// execution unit had been waiting for that byte.
		bool late_req = req_valid_ && !force_ && req_t_ == (int64_t)t && last_fetch_end_ == (int64_t)t && vis < qsize
		                && (int64_t)t >= block_until_ && !was_waiting_ && !(fetch_region && fetch_region(fetch_addr_))   // (external fetches only)
		                && !req_.first;
		bool data = req_valid_ && !force_ && !late_req && (int64_t)t >= req_from_;
		if (data) {
			if (req_.gap && (int64_t)t == last_fetch_end_) return;   // not in the state right after a fetch
			BK k = req_.kind;
			int64_t end = t + req_.n + ((k == BK::R || k == BK::W) ? m : 0);
			if (k == BK::PR || k == BK::PW) {
				int want = k == BK::PW ? 2 : 0;
				end += (((want - (end + pclk_phase)) % pclk) + pclk) % pclk;
				tu_log.push_back({req_.addr, end, req_.wr, req_.dbytes});
			}
			if (k == BK::TR || k == BK::TW) {
				int want = 0;
				end += (((want - (end + tclk_phase)) % tclk) + tclk) % tclk;
				tu_log.push_back({req_.addr, end, req_.wr, req_.dbytes});
			}
			if (on_cycle) on_cycle({t, k == BK::R ? 'R' : k == BK::W ? 'W' : k == BK::X ? 'X' : 'I', req_.wr, req_.addr, req_.data,
			                        req_.dbytes, (int)(end - t)});
			bus_ = 'D'; bus_end_ = end; req_valid_ = false; bus_wr_ = req_.wr;
			last_ext_ = k == BK::R || k == BK::W;
			m_next_ = req_.set_m;
			cur_early_ = req_early_;
			// the last cycle of an instruction: the next one starts 1 state after a read has started, and 1 state before
			// a write ends (bench: stores one after the other; PUSH PSW after MOV MM,#byte)
			if (req_early_) { eu_bus_ = false; eu_wait_ = req_.wr ? std::max<int64_t>(end - 1, t + 1) : t + 1; }
			free_below(op_addr);                 // the operand bytes kept for the cycle leave the queue
		} else if ((vis < qsize || force_) && (int64_t)t >= block_until_) {
			int region = fetch_region ? fetch_region(fetch_addr_) : 0;
			if (region == 2) {
				// internal RAM: no prefetch (ram_start()). A branch target gets a 2-state cycle with its address; it
				// delivers nothing, and the execution unit stands still as during a fetch (from the next state on)
				if (!force_) return;
				if (on_cycle) on_cycle({t, 'f', false, fetch_addr_, peek ? peek(fetch_addr_) : -1, 1, 2});
				bus_ = 'F'; bus_end_ = t + 2; bus_addr_ = fetch_addr_; fetch_keep_ = false; bus_ram_ = true; gate_from_ = t; gate_now_ = false;
				last_ext_ = false; force_ = false;
				return;
			}
			// internal ROM: 2 states; a sequential fetch that starts as the one before ends takes 1 (bench: routines
			// in the mask ROM get their bytes one per state from 2 states after the bus is free)
			int len = region == 1 ? ((int64_t)t == rom_end_ && !force_ ? 1 : 2) : 4 + m;
			if (region == 1) rom_end_ = t + len;
			bus_rom_ = region == 1 && !force_;
			// an internal-ROM fetch shows an ALE (with the address) only as a branch target; the sequential ones are
			// not on the bus at all (bench: routines in the mask ROM): kind 'q'
			char fk = !region ? 'F' : (region == 1 && !force_) ? 'q' : 'f';
			if (on_cycle) on_cycle({t, fk, false, fetch_addr_, peek ? peek(fetch_addr_) : -1, 1, len});
			bus_ = 'F'; bus_end_ = t + len; bus_addr_ = fetch_addr_; fetch_keep_ = true;
			last_ext_ = !region;
			fetch_addr_++;
			force_ = false;
			fetches++;
		}
	}
};

}   // namespace upd78k3
