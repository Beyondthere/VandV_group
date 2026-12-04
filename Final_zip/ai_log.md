# ai_log.md: Project 1 (FIFO constrained-random verification)

**Team:** Group 21, Matthew Krumholz and Colby Tuttle  **AI used:** Claude (chat)  **Verified by:** Matthew Krumholz and Colby Tuttle

Rule I followed: the AI drafts, I run it, and only what I measured counts as evidence.
The AI could not run any code in its sandbox (no cocotb, pyvsc, or simulator), so
every "evidence" line below comes from my runs, not from the AI.

## What I brought vs. what the AI did

**What I brought (before the AI wrote anything):**
- My HW4 testbench (`Layered_env.py`): the Driver/Monitor/Scoreboard split, the
  `FifoCalls` helper, the golden-model oracle, and five directed/random tests.
- The assignment, the spec (`fifo.md`), the RTL, the model, and the `.md` templates.
- The mutation harness setup: I pasted its Makefile and my run output.

**What the AI did:**
- Filled in `vplan.md` from the spec and flagged spec gaps.
- Rebuilt my HW4 code into `tb/env.py`, added the pyvsc generator and the
  cocotb-coverage model in `crv/stim.py`, the `test_fifo.py` tests, and `FINDINGS.md`.
- Wrote `self_mutants.sh` to get survivors the released pool does not have.

**What I did that the AI could not:**
- Ran everything. I reported the baseline timeout and the clean/mutant results.
- Pasted the harness Makefile, which showed the AI's first layout was wrong
  (see entry 4). Without that, every mutant would have silently survived.
- Made the structure calls: collapse the files, keep `tb/` and `crv/`, merge
  driver/monitor/scoreboard/config into one file.
- Kept my HW4 names and tests, and asked for the original to be preserved.

## Entries

### 1. vplan.md
- **Asked:** fill the vplan from the spec, then make it terser.
- **Predicted wrong:** that the AI would invent behavior the spec does not state.
- **Evidence:** it did flag real gaps: no `almost_full` port anywhere, simultaneous
  r+w at full/empty only implied, reset-with-requests unspecified.
  TODO (me): confirm `almost_full` with the instructor.
- **Fix:** I kept these as risks in section 5, with "assumed" rather than "verified".

### 2. Layered environment (tb/env.py)
- **Asked:** turn my HW4 testbench into the project environment with coverage hooks.
- **Predicted wrong:** it might change my scoreboard semantics, or drift from my names.
- **Evidence:** it did change the scoreboard: it now takes monitor observations
  instead of driver intent, adds flag invariants, and handles reset. I asked for
  my original names and test back; `FifoCalls`, `.drive` and
  `test_random_interleaving` were restored. Clean RTL: 11 tests passed.
- **Fix:** none needed beyond restoring names.

### 3. pyvsc stimulus and coverage model (crv/stim.py)
- **Prediction before running** (I listed these as likely failure spots):
  (a) pyvsc will not be seeded by `random.seed`, so runs will not reproduce;
  (b) `vsc.dist` with `vsc.rng` may not work; (c) cross decorator order may leave
  crosses at 0 hits; (d) `detailed_coverage` may not have the shape assumed.
- **Evidence so far:** 11 tests passed on clean RTL. `test_crv_corner_modes`
  asserts specific cross bins were hit, so (b), (c) and (d) did not break:
  the dist/rng draw ran, and the X1 cross and `detailed_coverage` are populated.
- **Still unmeasured:**
  - (a) seed reproducibility. TODO: run twice with the same `SEEDS` and compare the
    logged `trace_hash`. Result: ______
  - Whether the generator shaped the distribution it claims (burst modes,
    near-full / near-empty). TODO: histogram of `occ_pre` from the run.
  - Overall coverage %. TODO: paste the `TOTAL x/y bins` line and the hole list.

### 4. Harness integration (the AI got this wrong first)
- **What went wrong:** the first delivery was a root-level layout with its own
  `Makefile.crv` that hard-coded `dut/fifo.sv`. The harness runs `make` in
  `tb/fifo_crv/` and swaps the RTL with `DUT=`. A hard-coded path would have
  ignored every mutant.
- **How it was caught:** I pasted the harness Makefile. I did not catch it by
  predicting it; the AI's own risk list had flagged the Makefile as a possible issue.
- **Fix:** repacked into `tb/fifo_crv/`, using the provided Makefile unchanged.

### 5. Baseline timeout
- **Symptom:** `ERROR: testbench does not pass on clean RTL (hang/timeout)`.
- **AI hypothesis:** the regression was too heavy for a harness that runs the
  suite once per mutant (5 seeds x 3000 cycles, a pyvsc `randomize_with()` per cycle).
- **Fix tried:** default load cut to 3 seeds x 400 cycles, with corner-mode draws
  halved, and `wall=` timing printed per seed.
- **Evidence:** after the repack and the lower load, baseline passed and the
  released pool scored 8/8. **I do not know which change fixed it**, the layout
  or the load, because I changed both together. TODO: run with the old defaults
  (`SEEDS="1 2 3 4 5" N_CYC=3000`) if I want to know.

### 6. Mutation results and survivors
- **Released pool:** 8/8 (100%). No survivors to analyze.
- **Predicted:** survivors would come from reset-with-requests, `rd_data` when
  empty, or rare pointer offsets (see FINDINGS.md).
- **Evidence:** TODO. Paste the `self_mutants.sh` output.
  The prediction under test: `rd_data_empty_zero` survives (unobservable by design);
  the other four are found.
- **Honest limit:** hand-made mutants test my suite, but they are not the hidden pool.

### 7. Colby's AI use (planning, report, coverage follow-up)
- **Used for:** splitting the assignment into the two roles; a first draft of
  `vplan.md` (`ea6de3c`); setup steps for running the suite and the mutation
  harness on Eustis; drafting the report and `CONTRIBUTIONS.md`. Claude also built
  a separate reference implementation of both layers so Colby could study each
  part; it is not in this repo and nothing from it was submitted.
- **Coverage follow-up:** from Matthew's run output (95.0 %, 170/179), Claude
  flagged two problems: the `both_wrap` bin is unreachable (both pointers on their
  last slot means count is 0 or DEPTH, where only one operation can happen), and
  stale copies of `crv/coverage.py` and `crv/txn.py` next to `crv/stim.py` shared
  coverpoint names, so C10 read a run counter that was never updated (0/4).
- **Evidence:** after `both_wrap` was removed and the stale files were deleted,
  Matthew's rerun reached 178/178 bins. Every number in the report comes from
  Matthew's Eustis runs, not from the AI.
- **Verified by:** Colby Tuttle (reviewed the report against the run output).

## What the AI got wrong, in one list
1. First layout ignored the harness (`DUT=` override, directory, `PYTHONPATH`).
2. A first write of `test_fifo.py` was a broken stub; the AI overwrote it before
   delivery, and it never reached my repo.
3. Defaults were heavy enough to be a plausible timeout cause.
4. It rebuilt my scoreboard's interface instead of only extending it (listed in
   entry 2; I reviewed the diff).

## Verification of AI output

| File | Verified by | How |
|------|-------------|-----|
| tb/env.py | TODO | clean run: 11 passed; released mutants 8/8 |
| crv/stim.py | TODO | corner assertions passed; seed repro and coverage % pending |
| vplan.md | TODO | reviewed against `fifo.md`; `almost_full` question open |
| FINDINGS.md | TODO | numbers filled from my harness output |
