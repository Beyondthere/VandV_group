# FINDINGS — HW5 Constrained-random FIFO testbench · Colby Tuttle

> The number is where the argument starts, not where it ends. This file says
> what the number means and what it does not cover.

## Score: HW4 directed vs HW5 constrained-random

| Pool | HW4 directed (`tb/fifo`) | HW5 CRV (`tb/fifo_crv`) |
|------|------------------------:|------------------------:|
| **released** (8, same mutants in both folders) | **8/8** | **8/8** |
| **hidden** (10, reported at grading) | — | — |
| *reference:* untouched HW5 starter on released | | 3/8 |
| *stress pool I wrote* (24 mutants, below) | 24/24 | 24/24 |
| *rare data × boundary state* (3 mutants, below) | **0/3** | **3/3** (seeds 20261101, 1 and 2) |

**Command run** (from `code/`, cocotb 1.9.2, pyvsc 0.9.5.27214109393, Icarus):

```bash
just test fifo_crv icarus    # TESTS=1 PASS=1, ~61 s on Eustis, trace digest 15ad050783f000b1
just mutate fifo_crv         # ==== found/total = 8/8 = 100.0% ====
```

**About the "must exceed HW4" bar.** My HW4 directed suite already scored
8/8 on the released pool, so the released pool cannot show an improvement:
both suites saturate it. The hidden-pool comparison happens at grading. The
evidence I can report locally is the two extra pools:
- **On 24 general-purpose bugs, both suites tie at 24/24.** These are the 17
  from HW4, including the six simultaneous-read+write traps, plus 7 new
  state-specific ones.
- **On 3 "rare data at a boundary state" bugs, CRV wins 3/3 to 0/3**, on every
  seed tried. This is the class where shaping matters (see "What CRV catches"
  below).

## What CRV catches that my directed suite missed

| Mutant | When it misbehaves | HW4 | HW5 | Why HW5 reaches it |
|--------|-------------------|:---:|:---:|--------------------|
| `wwf_overwrite_if_data00` | A write while full is *accepted* (overwriting the head) when `wr_data == 0x00` | missed | found | Needs write-while-full **and** data `00` on the same cycle. HW4 had 96 write-while-full cycles with uniform data, so P(at least one with `00`) ≈ 31% (its seed missed). HW5 has ~380 write-while-full cycles with `00` weighted to ~4%, about 16 expected hits. |
| `data_ff_into_slot6` | Data `FF` written into memory slot 6 is stored as `7F` | missed | found | Needs `FF` **and** the write pointer at 6. HW5's data `dist` puts ~4% on `FF`, and ~110 pointer wraps put every slot under the write pointer many times. |
| `underflow_if_data55` | A read while empty is *accepted* (underflow) when `wr_data == 0x55` | missed | found | Needs a read while empty **and** `55` on the data bus. HW5 has ~465 read-while-empty cycles with `55` weighted to ~3%. |

**Caveat (so this isn't over-claimed).** I wrote these three bugs to probe
exactly what my constraints bias toward: boundary states combined with corner
data values (`00`, `FF`, `55` are in my `wr_data` dist). They show the
*mechanism*, that biasing state × data reaches cross-products uniform stimulus
rarely hits. They are not an unbiased sample. A bug keyed to an arbitrary
value such as `0x37` gets no help from the data bias, and both suites would
hit it only by chance (see residual risk 1). None of the 8 released mutants
falls in this class, which is why the released numbers tie.

## Constraint design, and why it is built this way

**Transaction (`FifoTxn`, `@vsc.randobj`).** It has three random fields,
`wr_en`, `wr_data` and `rd_en` (all `vsc.rand_bit_t`), and two non-random
inputs fed before every `randomize()`. `count` (`vsc.uint32_t`) is the FIFO's
current occupancy. `mode` is the phase: FILL, DRAIN or STREAM.

**Legality, provable every cycle.** All four `wr_en`/`rd_en` combinations are
legal, because the RTL drops a write while full and ignores a read while
empty (spec rules 2 and 3). So the constraints never forbid a combination;
they only shape how often each one occurs. `c_legal` asserts that the fed-in
state is real (`count <= DEPTH`, `mode <= STREAM`). Those fields are
non-random, so a bad value is a loud `SolveFailure`, not silent garbage.
Reset is also legal stimulus: at about 8% of phase ends the sequence resets
for one cycle while holding random enables.

**A pyvsc defect I had to work around.** The handout suggests `vsc.dist` weights
inside `vsc.if_then`. In the pinned pyvsc, **a `dist` inside `if_then` (or
`implies`) is applied unconditionally**: the guard is ignored. The Week 5
demo shows this for `implies`; I measured it for `if_then`:

| Constraint written | P(wr_en) at `count == 0` | P(wr_en) at `count == 5` | Intended |
|--------------------|------:|------:|------|
| `if_then(count==0): dist 90/10`, `else_then: dist 10/90` | 0.49 | 0.49 | 0.90 / 0.10 |
| single `if_then(count==0): dist 90/10` | 0.90 | **0.91** | 0.90 / 0.50 |
| unconditional `dist` on a 0–99 roll + `if_then(roll < P)` | **0.90** | **0.12** | 0.90 / 0.10 ✅ |

So the shaping is built from the parts that *are* gated correctly:
1. `c_rolls`: an **unconditional** `vsc.dist` makes two rolls uniform on
   0–99, and `vsc.solve_order` solves the rolls before the enables. Without
   it, the solver skewed the roll and gave 0.72 instead of 0.90.
2. `c_shape`: `vsc.if_then(mode == …)`, then an
   **`if_then` / `else_if` / `else_then`** chain over occupancy bands (EMPTY 0,
   LOW 1–2, MID 3–5, HIGH 6–7, FULL 8), picks two threshold percentages,
   `p_wr` and `p_rd`.
3. `c_enables`: `if_then(roll_wr < p_wr): wr_en == 1`, `else_then: wr_en == 0`,
   and the same for `rd_en`.

A separate `c_data` constraint uses an unconditional `dist` to put about 18% of
the weight on the corner values `00`, `FF`, `55`, `AA`, `01` and `80`.

**Shaping table: P(enable) in %, as (write, read).**

| mode | EMPTY | LOW | MID | HIGH | FULL |
|------|------:|----:|----:|-----:|-----:|
| FILL | 90, 20 | 90, 10 | 90, 10 | 90, 10 | 80, 15 |
| DRAIN | 15, 80 | 10, 90 | 10, 90 | 10, 90 | 20, 90 |
| STREAM | 60, 60 | 85, 60 | 80, 80 | 60, 85 | 60, 60 |

STREAM is the handout's rule: push writes near empty, push reads near full,
and keep both enables high mid-range, so simultaneous read+write is frequent.
On its own, that rule is a restoring force toward the *middle*: the FIFO would
rarely sit at full or empty. `mode` adds hysteresis. FILL keeps writing *at*
full (write-while-full, read+write at full), and DRAIN keeps reading *at*
empty. The sequence parks at the boundary for 6–16 cycles, then switches.
15% of FILL and DRAIN phases turn around at a random level instead, so every
occupancy is a turning point.

**Measured effect.** These are occupancy histograms from 2,500 cycles in
simulation. The uniform baseline is the same testbench with every
probability set to 50/50.

| | empty | 1 | 2 | 3 | 4 | 5 | 6 | 7 | full | write-while-full | read-while-empty | fills / drains |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Uniform 50/50 | 9.4% | 15.8 | 13.6 | 10.9 | 10.5 | 11.5 | 11.8 | 11.4 | **5.1%** | 64 | 116 | 63 / 100 |
| **HW5 constraints** | **25.1%** | 9.5 | 7.3 | 8.3 | 7.4 | 7.3 | 5.3 | 9.4 | **20.4%** | **379** | **465** | **118 / 126** |

The distribution is U-shaped. Time at full is 4× the uniform baseline and
write-while-full attempts are 6×, while every middle occupancy still gets 5% or
more of the cycles. That is boundary bias, not just a wider range. For
contrast, the starter's 40 uniform cycles are too short to fill the FIFO.
That is consistent with `full_offbyone` and `ignore_full` surviving it in
its 3/8 score.

## Reproducibility

- `random.seed(SEED)` is called **once**, before the loop. pyvsc and the phase
  schedule both draw from the stdlib `random` module, so the whole stimulus
  stream is fixed by `SEED`. The default is 20261101; override it with
  `CRV_SEED=<n>`.
- The scoreboard hashes every applied transaction into a **trace digest**,
  printed at the end of each run. The same seed gave the identical digest
  `15ad050783f000b1` on repeated runs and under different `PYTHONHASHSEED`
  values, so the solver's output does not depend on Python's hash
  randomization.
- Every mismatch message starts with `seed <n> cycle <k>`, and the final
  assert repeats `CRV_SEED=<n>`, so a failure can be replayed exactly.

**Seed sweep** (clean RTL, 2,500 cycles each):

| Seed | Result | Fills / drains | Time at empty / full | Trace digest |
|------|:------:|---------------:|-------------:|--------------|
| 20261101 (default) | PASS | 118 / 126 | 25.1% / 20.4% | `15ad050783f000b1` |
| 1 | PASS | 87 / 157 | 27.1% / 15.1% | `a087dea979709e1f` |
| 2 | PASS | 102 / 155 | 25.7% / 17.4% | `8dc955e7ad7c547f` |
| 3 | PASS | 106 / 152 | 24.2% / 18.0% | `2107c85abf74ddaf` |
| 4 | PASS | 101 / 137 | 23.3% / 19.5% | `5deebb75ea6aedba` |

## Scoreboard and stimulus self-checks

The driver, monitor and scoreboard are my HW4 classes. The driver is
unchanged. The scoreboard predicts with `FifoModel(8, 8)` and checks `count`,
`full`, `empty`, and (when `!empty`) the FWFT head on every cycle, including
reset and idle cycles. New for HW5, the test then **asserts that the random
walk actually reached** each of these, so a constraint change cannot silently
stop exercising a mutant:
- `full` and `empty`
- simultaneous read+write (mid-range, at full, and at empty)
- write-while-full and read-while-empty
- both pointer wraps
- **every occupancy 0..8**
- at least 20 fills to full and 20 drains to empty

## Survivors

None on the released pool.

| Mutant | What it changes | Reachable by my stimulus? | Observable by my checks? | Why it survived |
|--------|-----------------|---------------------------|--------------------------|-----------------|
| — | — | — | — | — |

The 24-mutant stress pool comes from my HW4 analysis. It includes six bugs
that only misbehave on a simultaneous read+write (the hidden pool's
"observability trap" class), reset-with-enables bugs, pointer and count reset
bugs, and 7 state-specific bugs new for HW5, such as reset ignored while full,
`full` wrong only at one pointer value, and underflow at one read-pointer
value. Both suites find all 24.

One caution: the two reset bugs (`rst_ignored_when_full` and
`rdptr_reset_skip7`) are most likely found at **power-up**. The counter or
pointer starts as X, and the broken reset never clears it. So their detection
does not prove that a reset *while full* was exercised. The CRV run does
reset at random occupancies (16 reset cycles with seed 20261101), but I did not
isolate which cycle caught them.

## Residual risk: what the suite still cannot catch

1. **Rare values the constraints do not favor (reachability).** Data shaping
   favors six corner values. A fault keyed to a specific *other* value at a
   specific state, for example `0x37` written into slot 2 while full, is
   reached only by uniform chance. My stress results show this cuts both ways:
   biasing the states and values I *chose* is what beat the directed suite,
   and anything I did not think to bias gets no such help.
2. **`rd_data` while empty (observability, by design).** The spec says `rd_data`
   is valid only when `!empty`, so the scoreboard does not compare it then. A
   mutant that drives `rd_data = 0` when empty **survives** (confirmed).
3. **Pointer-wrap logic at `DEPTH = 8` (reachability, equivalent mutant).**
   3-bit pointers roll over from 7 to 0 by themselves, so deleting the explicit
   wrap compare changes nothing at this depth. That mutant **survives**
   (confirmed), and it would only become findable at a non-power-of-two `DEPTH`.
4. **Other parameters (reachability).** Only `WIDTH = DEPTH = 8` is built.
5. **Shared-oracle faults (observability of the check).** `FifoModel` and the
   RTL agree on boundary read+write behavior that the spec only implies: at
   full only the read happens, and at empty only the write. If the intent
   differs, both would be wrong together.
6. **Entries left inside at the end of the run (observability).** An entry is
   checked only when it reaches the head. The run ends wherever the random
   walk is, so corruption in still-queued entries is never seen.
7. **Seed-dependence of rare cross-products (reachability).** The three
   "rare data" bugs were found on all three seeds tried, but a long-tail
   combination could be hit on one seed and missed on another. A nightly
   sweep over many seeds is the standard mitigation.
8. **Runtime.** pyvsc costs several milliseconds per `randomize()`, so one
   2,500-cycle run takes about 61 s on Eustis, and the mutation harness times
   out at 120 s per run. That leaves about 2× headroom: a much longer
   `CRV_NCYC`, or a slower grading machine, would need the harness timeout
   raised.

## If I had another day

I would replace the end-of-run idle with a drain to empty (closing risk 6),
sweep 50 seeds overnight with `CRV_SEED`, and add a `cocotb-coverage` cross
of `mode × occupancy band × (wr_en, rd_en)`. That would turn the histogram
into a measured coverage number with explicit holes rather than one I read off
by eye.

## Statement of AI use

I used **Claude** (Anthropic, Claude Opus 5.5), an AI assistant, on this
assignment. The AI wrote a large share of the submitted work. I have stated
below which parts it produced and which parts I did, so the two can be told
apart.

**What the AI did**
- Drafted `test_fifo.py`: the `@vsc.randobj` transaction, the constraint set,
  the phase schedule, the seeded regression, the trace digest, the occupancy
  histogram and the stimulus self-checks. It ported my HW4 driver, monitor
  and scoreboard into the file.
- Found and measured the pyvsc defect (a `dist` inside `if_then` ignores its
  guard), designed the workaround, and tuned the shaping table against a
  uniform baseline.
- Ran the tests, the mutation scoring, a 5-seed sweep, reproducibility checks,
  and 29 extra mutants (24 stress, 3 rare-data, 2 equivalent) in its own
  environment, against both my HW4 suite and this one.
- Drafted this `FINDINGS.md`.

**What I did**
- Gave it the assignment, the course packet, and my HW4 testbench and Eustis
  output. It used my HW4 run log to confirm that its copy of my HW4
  testbench matched mine exactly before porting it.
- Ran the suite and the mutation scoring myself on Eustis and confirmed the
  results: `just test fifo_crv icarus` passed with trace digest
  `15ad050783f000b1`, and `just mutate fifo_crv` found 8/8.
- The Eustis run reproduced the AI's run exactly: the same trace digest and
  the same occupancy histogram, cycle for cycle, which confirms the seed
  reproduces across machines.
- Reviewed both files and checked that I can explain the constraint design,
  why the pyvsc workaround is needed, and the reachability and observability
  tags.

**Verification:** every number reported for my own run (the pass, the 8/8 and
the trace digest) was reproduced on Eustis before submission. The stress-pool,
seed-sweep and baseline numbers come from the AI's runs, as stated above.

**Citation:** Anthropic. (2026). *Claude* (Claude Opus 5.5) [Large language
model]. https://claude.ai. Used November 1, 2026.
