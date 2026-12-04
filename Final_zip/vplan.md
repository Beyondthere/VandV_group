# Verification plan — Project 1 -- Constrained-Random Verification

**Group 21:** Matthew Krumholz and Colby Tuttle `dut/specs/fifo.md`  **Date:** 2026-12-03

> A vplan is an argument that "done" is definable before you write tests. Every
> row here is something we can defend in a signoff meeting. Rows we cannot defend
> are listed honestly in Section 5 and Section 6.

## 1. Scope

**In scope:** The six behaviors in the spec's contract (reset, write, read,
simultaneous r+w, flags, ordering) at the default `WIDTH=8, DEPTH=8`, plus a
regression at one non-default, non-power-of-two `DEPTH` (see R6).

**Out of scope:** timing issues , multi core operation, formal proof,
 The `almost_full` signal named in the assignment text does
not exist in the spec or RTL (see R1).

**Assumptions about the environment:** one clock, 10 ns period. Inputs are
driven on the falling edge and sampled 1 ns after the rising edge. `rst_n` is
synchronous and happens at start.

## 2. Feature list

| ID | Feature | Req | Priority | How it is verified |
|----|---------|-----------------|----------|--------------------|
| F1 | reset clears count/empty/full, from any state | B1 | H | directed + random |
| F2 | write iff `wr_en && !full` | B2 | H | random |
| F3 | write while full is dropped | B2 | H | directed + random |
| F4 | read iff `rd_en && !empty` | B3 | H | random |
| F5 | read while empty ignored | B3 | H | directed + random |
| F6 | rd_data = head whenever !empty | B3 | H | scoreboard |
| F7 | r+w mid-occupancy, count unchanged | B4 | H | random + directed |
| F8 | r+w at empty: only the write happens | B2/B3 (implied) | H | directed + random |
| F9 | r+w at full: write dropped, read happens | B2/B3 (implied) | H | directed + random |
| F10 | full/empty/count consistent | B5 | H | scoreboard + invariant check |
| F11 | strict FIFO order | B6 | H | scoreboard |
| F12 | pointer wrap | corner list | M | directed + random |
| F13 | wr/rd during reset do nothing (security) | B1 (silent) | M | directed + coverpoint |
| F14 | every data bit can be 0 and 1 | B6 | M | random data bins |

## 3. Coverage model

Collected from what the **monitor** observed plus the scoreboard's pre-edge state, not from what the driver intended.

| ID | Coverpoint | Bins | Why these bins |
|----|-----------|------|----------------|
| C1 | occupancy before the edge | 0, 1, mid, D-1, D |
| C2 | wr/rd request | 00, 01, 10, 11 |
| C3 | what actually happened | idle, write_only, read_only, both, wr_dropped, rd_ignored, wr_dropped_rd_done, wr_done_rd_ignored |
| C4 | wr pointer (pre-edge) | 0..D-1 |
| C5 | rd pointer (pre-edge) | 0..D-1 |
| C6 | wrap events | wr_wrap, rd_wrap, both_wrap |
| C7 | write data | zero, ones, 0x55, 0xAA, one-hot, other |
| C8 | count change | up, down, hold |
| C9 | reset + requests | rst_idle, rst_wr, rst_rd, rst_both |
| C10 | burst length (wr run, rd run) | 1, 2-3, 4-7, 8+ |

**Crosses**

| ID | Cross | The interaction it is aimed at |
|----|-------|-------------------------------|
- X1 = C1 x C2. The boundary x request grid (full+wr+rd, empty+wr+rd are the ones I care about).
- X2 = C1 x C8. Each boundary entered and left. (0,down) and (D,up) are impossible, ignored.
- X4 = C9 x occupancy. Reset at each occupancy.
- X5 = C4 x C5. Pointer offsets (for wrap).

Illegal: count > D, full and empty together, count differs from model. Write-while-full and read-while-empty are legal (spec defines them), so they are NOT excluded.
Ignored: rd_data when empty (spec says only valid when !empty).

## 4. Test matrix

| Test | Features | Kind | Pass criterion |
|------|----------|------|----------------|
| test_fill_and_overwrite | F2 F3 F10 F11 | directed |
| test_drain_and_overread | F4 F5 F6 | directed |
| test_simultaneous_rw | F7 F8 F9 | directed |
| test_wrap_around | F11 F12 | directed |
| test_reset_mid_run | F1 | directed |
| test_reset_with_requests | F1 F13 | directed |
| test_data_patterns | F14 | directed |
| test_crv_regression | F2-F12 F14 | random (pyvsc, seeded) |
| test_crv_corner_modes | F3 F5 F8 F9 | random, boundary modes |

## 5. Risk and spec ambiguity

| # | Ambiguity or risk | Where in the spec | How I resolved it | Residual |
|---|-------------------|-------------------|-------------------|----------|
| 1 | assignment says `almost_full`, spec and RTL have none | ignored it, **need to ask** |
| 2 | r+w at full / at empty not stated directly (B4 says "not full, not empty") | derived from B2+B3, tested both |
| 3 | wr/rd during reset not specified | assumed reset wins, tested |
| 4 | rd_data when empty undefined | not checked |
| 5 | non power-of-2 DEPTH | one run at DEPTH=6 |
| 6 | only cycle-level checking, no glitches | accepted |

## 6. Closure criteria

- Functional coverage: 100% of section 3 (minus the ignored bins). Any open bin gets named in the report.
- Mutants: 90% on the hidden pool (released-pool number goes in FINDINGS.md).
- Not verified: almost_full, DEPTH=1, async reset, rd_data when empty, parameter combos beyond the two we run.