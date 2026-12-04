# Verification plan — FWFT FIFO (`dut/fifo.sv`), Project 1

**Authors:** Colby Tuttle (checking: scoreboard, coverage), [Partner] (stimulus: driver, monitor, constraints) · **Spec version:** `dut/specs/fifo.md`, packet rev 8b9d934 · **Date:** 2026-12-03

> The plan is the argument; the regression and its coverage report are its
> evidence. Every test names the F-rows it covers, every F-row names the test
> that covers it, and every coverage item names the F-row it measures.

## 1. Scope

**In scope:** The FWFT FIFO at `WIDTH = 8`, `DEPTH = 8` (the defaults), and a
second build at `DEPTH = 6` (`make DEPTH=6`, see A5). That means all six behavior rules in
`fifo.md`: reset, write, read, simultaneous read+write, the `full`/`empty`/`count`
outputs, and FIFO ordering with the FWFT head on `rd_data`.

**Out of scope:** Other `WIDTH`s, timing and synthesis, X/Z on inputs, and
`rd_data` while `empty` (the spec says it is valid only when `!empty`, see A2).
`almost_full` is out of scope unless the Project 1 RTL has that port (see A3).

**Assumptions about the environment:** Synchronous design, one clock. The
driver sets inputs on the falling edge. The monitor reads the inputs the DUT
saw right after each rising edge, waits 1 ns, then reads `count`, `full`,
`empty`, `rd_data`. It runs on **every** edge, so idle and reset cycles are
judged too. The oracle is our own reference queue (`tb/ref_model.py`), written
from `fifo.md`. The packet's `FifoModel` runs beside it as a shadow, and any
disagreement between the two is reported separately from DUT mismatches (R1).

## 2. Feature list

`Req` cites `fifo.md` "Behavior" rule numbers.

| ID  | Feature | Req | Priority | How it is verified |
|-----|---------|-----|----------|--------------------|
| F1  | Reset: on an edge with `rst_n = 0`, `count → 0`, `empty = 1`, `full = 0` | 1 | H | scoreboard, every reset edge (T1, T6, T8) |
| F2  | Reset dominates: `wr_en`/`rd_en` held high during reset have no effect | 1 | H | scoreboard + S1 (T6, T8) |
| F3  | Write occurs iff `wr_en && !full` | 2 | H | scoreboard `count` + head (all) |
| F4  | Write while full is **dropped**: no overwrite, no corruption | 2 | H | X1 (count=8, wr) + drain check (T2, T8) |
| F5  | Read occurs iff `rd_en && !empty` | 3 | H | scoreboard (all) |
| F6  | Read while empty is **ignored**: `count` stays 0, does not wrap | 3 | H | X1 (count=0, rd) (T3, T8) |
| F7  | R+W with `0 < count < DEPTH`: both happen, `count` unchanged | 4 | H | X1 (1..7, wr_rd) (T4, T8) |
| F8  | R+W at **full**: only the read happens | 2, 3 (A1) | H | X1 (8, wr_rd) (T4, T8) |
| F9  | R+W at **empty**: only the write happens | 2, 3 (A1) | H | X1 (0, wr_rd) (T4, T8) |
| F10 | `full == (count == DEPTH)` on every edge | 5 | H | scoreboard + I2, C4 |
| F11 | `empty == (count == 0)` on every edge | 5 | H | scoreboard + I3, C3 |
| F12 | `count` is always in `0..DEPTH` and equals the model | 5 | H | scoreboard + I4 |
| F13 | Strict FIFO order under any interleave | 6 | H | scoreboard head check every `!empty` edge (T7, T8) |
| F14 | FWFT: `rd_data` shows the head whenever `!empty`, including the edge right after the first write | 3, 6 | H | scoreboard; X/Z while `!empty` is a mismatch |
| F15 | Pointer wrap-around for both pointers | corner list | M | C5 (T5, T8) |
| F16 | Every data bit stored and returned (no stuck or swapped bits) | 6 | M | C8 (T8) |

## 3. Coverage model

Implemented in `cov/fifo_coverage.py` (cocotb-coverage 1.2). **Sampling
point:** once per edge, after the scoreboard judges it. Occupancy is the
reference queue's count **before** the edge, so a DUT with a broken `count` or
flag cannot fake coverage.

| ID | Coverpoint | Bins | Why these bins | F-rows |
|----|-----------|------|----------------|--------|
| C1 | `count` before the edge | 0, 1, …, DEPTH (9 bins) | Each level, not just regions: a counter bug can fire at one level (e.g. `count` MSB stuck at 0 only shows at 8). | F3–F12 |
| C2 | `op` | idle, wr, rd, wr_rd | Every handshake combination. | F3–F9 |
| C3 | `empty` edge | rise, fall | A flag never seen to change is never checked changing. | F11 |
| C4 | `full` edge | rise, fall | Same, for `full`. | F10 |
| C5 | pointer wrap | wr, rd | Each pointer wraps at least once. | F15 |
| C6 | write burst length | 1, 2–3, 4–7, ≥8 | Bursty traffic; ≥ DEPTH is a run long enough to fill the FIFO from empty. | F3, F4 |
| C7 | read burst length | 1, 2–3, 4–7, ≥8 | Same, draining. | F5, F6 |
| C8 | accepted write data | `00`, `FF`, `55`, `AA`, other | Stuck-at and bit-swap faults show only when the bit pattern exercises them. | F16 |
| S2 | occupancy when reset hits | empty, partial, full | Reset must clear a FIFO that holds data, including a full one. | F1 |
| S3 | first op after reset release | wr, rd, wr_rd | Pointers that were not cleared show up on the first access. | F1, F2 |

**Crosses**

| ID | Cross | The interaction it is aimed at |
|----|-------|-------------------------------|
| **X1** | C1 `count` × C2 `op` (36 bins) | The core of the plan. Contains write-while-full (8, wr), read-while-empty (0, rd), r+w at both boundaries (0 and 8, wr_rd), and r+w at every interior level. In HW4, six of 17 extra bugs fired **only** in the wr_rd column. |
| **S1** | reset × `op` (rst = 1 rows only) | **Security & Trust:** a write, a read, and both, asserted *during* reset. Reset must dominate. |

**Ignore bins.**
- S1 ignores every `rst = 0` row, so it measures only ops during reset.
- C5 has no "both pointers wrap on the same edge" bin, because it is
  **unreachable**: if accepted writes and reads since reset are both multiples
  of DEPTH, `count` is 0 or DEPTH, and at those levels only one of the two can
  happen (F8, F9). The first draft had this bin; it never closed, and the proof
  is why it was removed (see `ai_log.md`).

**Illegal bins** (any hit fails the test; checked on the DUT's own outputs, not the model):
I1 `full && empty`; I2 `full != (count == DEPTH)`; I3 `empty != (count == 0)`;
I4 `count > DEPTH`; and a both-pointers-wrap event (the unreachable bin above).

## 4. Test matrix

T1–T7 are the HW4 directed tests, kept as a fast smoke suite. T8 is the
constrained-random regression and is expected to close the coverage model on
its own.

| Test | Features | Coverage hit | Kind | Pass criterion |
|------|----------|--------------|------|----------------|
| T1 `test_reset_state` | F1, F11 | C1 (0) | directed | Zero scoreboard mismatches after reset and idle. |
| T2 `test_fill_then_overwrite` | F3, F4, F10, F13 | X1 (8, wr), C4 rise | directed | Over-writes dropped; drained data equals the first DEPTH words. |
| T3 `test_drain_then_overread` | F5, F6, F11 | X1 (0, rd), C3 | directed | `count` stays 0 on over-reads; refill reads back in order. |
| T4 `test_simultaneous_rw` | F7, F8, F9 | X1 wr_rd column, all 9 levels | directed | `count` unchanged at 1..7; at 8 only the read, at 0 only the write. |
| T5 `test_pointer_wrap` | F13, F15 | C5 | directed | ~5·DEPTH entries streamed; order intact. |
| T6 `test_reset_midstream` | F1, F2 | S1, S2 (partial) | directed | Reset with both enables high clears the FIFO; it then fills and drains normally. |
| T7 `test_random` | F13 | X1 partial | random | 800 cycles, seed 20261011, zero mismatches. |
| T8 `test_crv_regression` | F1–F16 | **all** | constrained-random (`crv/`, pyvsc) | Seeded (`SEED`, `NCYC`); zero mismatches, zero oracle errors, zero illegal hits; closes the model **on its own** (`make TESTCASE=test_crv_regression`); per-seed coverage, holes, curve and occupancy written to `reports/`. |

**Traceability check:** Every F-row F1–F16 has at least one test and at least
one coverage item or scoreboard check. Every coverage item names its F-rows.

## 5. Risk and spec ambiguity

| # | Ambiguity or risk | Where in the spec | How we resolved it | Residual |
|---|-------------------|-------------------|-------------------|----------|
| **A1** | **R+W at the boundaries.** Rule 4 covers r+w only when "not full, not empty". At full, a design could let the write in because a slot frees the same edge; at empty, it could bypass the word straight out. | Rule 4 | Rules 2 and 3 read literally: at full only the read happens, at empty only the write. Both oracles agree. X1 (0, wr_rd) and (8, wr_rd) pin both cases. | If the author meant the other reading, both oracles and the DUT could agree and be wrong. Only a clarified spec closes this. |
| **A2** | **`rd_data` while empty.** Valid only when `!empty`, so we do not compare it then. | Ports, `rd_data` | Not checked while empty. | A bug that changes `rd_data` only while empty is invisible (HW4 FINDINGS residual 1). Not a functional bug per spec. |
| **A3** | **Handout vs. spec.** The Project 1 handout mentions `almost_full`, overflow/underflow behavior, and "optional" FWFT; `fifo.md` has no `almost_full` and says the FIFO **is** FWFT. | Handout vs `fifo.md` | Followed `fifo.md`. The monitor reads `almost_full` only if the port exists; the scoreboard then checks it and coverage adds C9. **Confirm against the Project 1 packet RTL.** | Threshold for `almost_full` is unspecified if it appears. |
| A4 | **Reset timing.** "while `rst_n==0`, on the next clock edge" | Rule 1 | Treated as synchronous: the edge that samples `rst_n = 0` clears the FIFO. | None at RTL level. |
| A5 | **Power-of-two DEPTH hides wrap bugs.** At DEPTH 8 the pointers overflow 7→0 by themselves, so deleting the wrap compare is an equivalent mutant (HW4 FINDINGS residual 2). | Parameters | Second build at DEPTH = 6 (`make DEPTH=6`). Every component reads DEPTH from the DUT's parameter. | Other WIDTHs remain unverified. |
| A6 | **Counter width.** `count` needs $clog2(DEPTH+1) bits and wraps 0 → 15 on a bad decrement. | — | X1 (0, rd) plus I4 (`count > DEPTH`). | None. |
| R1 | **Oracle risk.** A model written by us can share our misreading. | — | Two oracles: our reference queue and the packet `FifoModel`, stepped together; disagreement is its own error class. | Both could share a misreading of A1. |
| R2 | **Words never read out.** Only the head is observed, so data left in the FIFO at the end of a test is never checked (HW4 residual 4). | — | `FifoEnv.finish()` drains to empty before every test ends; the scoreboard reports any words left. | None if the drain is in place. |

**Priority:** X1 first, especially the wr_rd column and the 0/DEPTH rows,
because that is where the HW4 extra mutants lived and where A1 sits. Then reset
(S1–S3, the Security & Trust thread), then wrap (C5, A5), then data patterns.

## 6. Closure criteria

- Functional coverage: **100 %** of the bins in §3, measured by
  `cocotb-coverage` and written to `reports/` per seed, with zero illegal hits.
- Scoreboard: zero DUT mismatches and zero oracle disagreements on every seed.
- Convergence: `reports/convergence.csv` records coverage and open bins per
  seed; each hole that took more than the first seed to close is explained in
  REPORT.pdf (closed by a constraint change preferred; a directed test must be
  justified).
- Mutation: **8/8** released; target **≥ 90 %** on the hidden pool.
- Reproducibility: every result reproduces from its seed and command line.

## 7. What this does NOT verify

The coverage model says which situations were reached, not that every bug in
them was observed: a bin can be hit while the corrupted value stays behind the
head and the test ends (R2). Only `WIDTH = 8`, and `DEPTH` 8 and 6, are built,
so width-dependent faults are out of reach. `rd_data` while empty is never
compared (A2). Boundary r+w (A1) is verified only against our reading. The
model samples once per clock 1 ns after the edge, so glitches, hold-time
problems and anything that settles later are invisible, as are X/Z on inputs,
timing, and synthesis. Finally, both oracles were written from the same spec
text, so a misreading that both share passes.
