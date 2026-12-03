# FINDINGS — HW4 Layered FIFO testbench · Colby Tuttle

> The number is where the argument starts, not where it ends. This file says
> what the number means and what it does not cover.

## Score

| Pool | found | total | % |
|------|------:|------:|--:|
| released (practice) | 8 | 8 | 100 % |
| hidden (reported at grading) | — | — | — |

**Command run** (from `code/`, cocotb 1.9.2):

```bash
just test fifo icarus    # TESTS=7 PASS=7 FAIL=0
just mutate fifo         # ==== found/total = 8/8 = 100.0% ====   (Icarus)
```

**Verilator note.** `just test fifo` (Verilator 5.020) fails to *build* the
unmodified packet, including the starter, because Verilator promotes the
`WIDTHEXPAND` lint warning on `fifo.sv:27` (`cnt == DEPTH`) to an error, and
`tb/fifo/Makefile` does not pass `-Wno-WIDTHEXPAND`. This is a tool-flow issue,
not a design or testbench bug. The suite is also green under Verilator with
`make -C tb/fifo SIM=verilator EXTRA_ARGS=-Wno-WIDTHEXPAND` (7/7). Mutation
scoring uses Icarus.

## Architecture

```
                 FifoTxn(wr_en, rd_en, wr_data)
   test seq. --------------------------------> FifoDriver --pins--> +------+
                                               (falling edge)       | fifo |
   FifoScoreboard <--(FifoTxn, FifoObs)-- FifoMonitor <--pins------ +------+
   (FifoModel(8,8) oracle)                (rising edge: inputs; +1 ns: outputs)
```

- **`FifoDriver`** turns transactions into pins. `cycle(wr_en, rd_en, wr_data)`
  drives on the falling edge and returns after the rising edge that consumes
  the transaction. `reset()` can hold the enables high during reset. The driver
  has no model and no checks, so Project 1 can reuse it unchanged.
- **`FifoMonitor`** is passive. On *every* rising edge it records the inputs
  the DUT just saw (including `rst_n`), waits 1 ns, and records `count`,
  `full`, `empty` and `rd_data`. Because it watches every edge, idle and reset
  cycles are judged too, not just the cycles a test drives.
- **`FifoScoreboard`** steps `FifoModel(8, 8)` with the observed transaction.
  The model's gating uses the pre-edge state. The scoreboard then compares
  `count`, `full`, `empty`, and (when `!empty`) the FWFT head `rd_data` on
  every cycle. It also counts how often each corner was hit, and each test
  asserts that its own corners were actually reached.
- **`FifoEnv`** wires the three parts together. Its `cycle()` waits for the
  scoreboard to judge the edge, so tests can steer stimulus from `model.count`.

## Corner-case checklist

Hits are the scoreboard's counters from one passing run ("directed" sums the
six directed tests). Each test also asserts that the corners it targets were
reached, so a test whose stimulus misses its corner fails.

| Corner | Covered by | Hits (directed / random) | Status |
|--------|-----------|-------------------------:|:------:|
| `full` asserted exactly at `count == DEPTH` | `test_fill_then_overwrite`, `test_simultaneous_rw`, `test_pointer_wrap`, `test_reset_midstream` | 10 / 127 | ✅ |
| `empty` asserted exactly at `count == 0` | every test | 54 / 127 | ✅ |
| Write-while-full is **dropped** | `test_fill_then_overwrite` (4 over-writes, then drain and check the data) | 7 / 96 | ✅ |
| Read-while-empty is **ignored** | `test_drain_then_overread` (over-reads right after reset and after draining, then refill and check) | 8 / 84 | ✅ |
| Simultaneous r+w leaves `count` unchanged | `test_simultaneous_rw` (3 back-to-back r+w at every occupancy 1..7), `test_pointer_wrap` (streaming) | 58 / 187 | ✅ |
| Simultaneous r+w **at the boundaries** (at full only the read happens; at empty only the write) | `test_simultaneous_rw`, levels 8 and 0 | 2 / 67 | ✅ |
| Pointer wrap (`wr_ptr` and `rd_ptr`) | `test_pointer_wrap`: ~5·DEPTH entries streamed at gaps of 1, 4 and 7 | 13 / 46 | ✅ |
| Reset (idle, and mid-stream with both enables high) | `test_reset_state`, `test_reset_midstream` (every test also starts with one) | 21 / 3 reset cycles | ✅ |
| FIFO ordering under random interleave | `test_random`: 800 cycles, seed 20261011, with phases biased toward fill, drain and balanced | 678 head checks | ✅ |

## Last mutant caught, and how

**The last released mutant my suite caught was `ignore_empty`: it fell to
`test_drain_then_overread`, whose first over-read right after reset makes the
mutant decrement `cnt` from 0 to 15 (the 4-bit counter wraps), so the
scoreboard sees `count = 15, empty = 0` where the model says `0, 1`.**

How I got there. Each row was measured with `just mutate fifo`, running a
growing subset of the tests:

| Suite | found/total | Newly found | Gap closed |
|-------|------------:|-------------|-----------|
| Starter (3 writes, checks `count` once) | 1/8 | `count_wr_dec` | — |
| Full scoreboard, reset and idle only | 1/8 | `empty_offbyone` (and `count_wr_dec` is lost, since there are no writes) | **observability**: `empty` is now checked every cycle |
| + `test_fill_then_overwrite` | 7/8 | `full_offbyone`, `ignore_full`, `count_wr_dec`, `rd_data_wrptr`, `mem_corrupt`, `wrptr_wrap_early` | **reachability**: the FIFO is now filled, over-written and drained |
| + `test_drain_then_overread` | **8/8** | `ignore_empty` | **reachability**: the fill test drained to empty but never *read* while empty |
| Full suite (7 tests) | 8/8 | — | — |

## Survivors

None on the released pool.

| Mutant | What it changes | Reachable by my stimulus? | Observable by my checks? | Why it survived |
|--------|-----------------|---------------------------|--------------------------|-----------------|
| — | — | — | — | — |

**Stress test beyond the released pool.** I wrote 17 more bugs of the kind the
hidden pool describes, and the suite finds **17/17**, every one as a genuine
test failure (not a build crash). They include:
- six that misbehave **only on a simultaneous read+write**: `count + 1` on
  r+w, a write dropped when `rd_en` is high, a read dropped when `wr_en` is
  high, memory not written on r+w, a write accepted at full when `rd_en` is
  high, and r+w storing the head instead of `wr_data`;
- a reset that is ignored while `wr_en` is high;
- pointers or count not reset, `rd_ptr` wrapping early, a read that
  increments the count, reads gated on `full`, `rd_data` off by one slot, a
  dropped data bit, and the `count` MSB stuck at 0.

Running the same 17 bugs with only the reset, fill and drain tests scores
**10/17**. All six simultaneous-r+w bugs and the reset-with-`wr_en` bug
survive. That is the hidden pool's "observability trap" in miniature: those
bugs are only *reachable* when both enables overlap, which is why
`test_simultaneous_rw` and the random loop exist.

## Residual risk: what the suite still cannot catch

1. **`rd_data` while empty (observability, by design).** The spec says
   `rd_data` is valid only when `!empty`, so the scoreboard does not compare
   it when the FIFO is empty. A bug that changes `rd_data` only while empty
   never reaches a checked output. I confirmed this with a mutant that drives
   `rd_data = 0` when `cnt == 0`: it **survived**. Per the spec this is not a
   functional bug, but a consumer that wrongly samples `rd_data` while empty
   would see the difference.
2. **Pointer-wrap logic at power-of-two `DEPTH` (reachability, equivalent
   mutant).** At `DEPTH = 8`, the pointers are 3 bits, so `ptr + 1` overflows
   from 7 to 0 by itself, exactly like the explicit `ptr == DEPTH-1 ? 0 : ptr+1`.
   A mutant that deletes the wrap compare **survived**: no stimulus can tell
   them apart at this depth. It would break at a non-power-of-two `DEPTH`
   (for example 6), which this testbench never builds. (The released
   `wrptr_wrap_early` *is* caught, because it wraps at 6, which is visible.)
3. **Other parameters (reachability).** Only `WIDTH = DEPTH = 8` is elaborated.
   Width-dependent faults, such as a `count` field that is too narrow at
   another `DEPTH`, are out of reach.
4. **Entries still queued when a test ends (observability).** A stored entry is
   only checked when it reaches the head. The directed tests all drain to empty,
   but the random test can end with entries still inside, and corruption to
   those is never observed. Draining at the end of `test_random` would close
   this.
5. **Shared-oracle faults (observability of the check).** `FifoModel` mirrors
   the RTL's choices on the boundary behavior the spec only implies. At full,
   r+w performs the read and drops the write; at empty, it performs the write
   and ignores the read (spec rule 4 covers only not-full and not-empty). If the
   intended behavior differs, a wrong RTL output would match a wrong model and
   pass.
6. **Sub-cycle behavior (observability).** Outputs are sampled once, 1 ns after
   each rising edge. Glitches, hold-time problems, and anything that settles
   later in the cycle are invisible to a zero-delay RTL simulation that samples
   once per clock.

## If I had another day

I would drain the FIFO at the end of `test_random` (closing risk 4) and add a
second build at a non-power-of-two `DEPTH` (for example 6), with
`FifoModel(8, 6)`. That turns the equivalent mutant in risk 2 into a findable
one, and it needs no testbench changes, since the driver, monitor and
scoreboard already take `DEPTH` as a parameter.

## Statement of AI use

I used **Claude** (Anthropic, Claude Opus 5.5), an AI assistant, on this
assignment. The AI wrote a large share of the submitted work. I have stated
below which parts it produced and which parts I did, so the two can be told
apart.

**What the AI did**
- Designed and drafted `test_fifo.py`: the driver / monitor / scoreboard
  architecture around `FifoModel`, the six directed corner tests, the seeded
  random loop, and the per-corner hit counters.
- Ran the suite and the mutation harness in its own environment. It
  diagnosed and fixed a timing bug in its first draft, measured the score
  progression, and wrote 17 extra mutants (plus 2 probes for mutants no test
  could catch) to stress-test the suite.
- Found that the course packet's `tb/fifo/Makefile` does not build under
  Verilator 5.020 (a `WIDTHEXPAND` lint error in `fifo.sv`), and worked around
  it without changing any files.
- Drafted `FINDINGS.md`, including the corner checklist and the residual-risk
  analysis.

**What I did**
- Gave it the assignment and the course packet, and directed the work.
- Ran the suite and the mutation scoring myself on Eustis and confirmed the
  results: `just test fifo icarus` passed 7/7 and `just mutate fifo` found 8/8.
- Reviewed both files, added my name, and checked that I can explain how the
  driver, monitor and scoreboard divide the work, since Project 1 builds on
  them.

**Verification:** every number reported in `FINDINGS.md` was reproduced on my
own Eustis run before submission.

**Citation:** Anthropic. (2026). *Claude* (Claude Opus 5.5) [Large language
model]. https://claude.ai. Used October 11, 2026.
