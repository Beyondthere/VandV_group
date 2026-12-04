# Contributions — Group 21 · Project 1 (FIFO constrained-random verification)

> This file and the git history should agree. Every claim below cites a commit
> or a file.

**Members:** Colby Tuttle · Matthew Krumholz
**Repo:** https://github.com/Beyondthere/VandV_group
**Graded commit:** the final commit on `main` at the submission deadline
**Last updated:** 2026-12-03

---

## Who owned what

| Member | What they owned | Evidence (commits / files) | Approx. share |
|--------|-----------------|----------------------------|--------------:|
| Matthew Krumholz | Repo structure; the HW4-based layered testbench (driver, monitor, scoreboard); pyvsc stimulus and coverage model; test list; harness integration and the mutant-run fix; all Eustis test and mutation runs; FINDINGS.md and ai_log.md | `2e6d4ee`, `8d2e920`, `d66e81d`, `614b715`, `ea7e617`, `8b01b4c`, `314810b`, `e805065` | 70 % |
| Colby Tuttle | Verification plan draft; report (draft, filled from the Eustis results, final PDF); coverage-closure follow-up; CONTRIBUTIONS.md | `ea6de3c`, `64a5f79`, `9f99742`, `d7ade9d`, `7309548`, `0e92e5c`, `4350fbc` | 30 % |

**Shared or paired work:** coverage closure was done together. From Matthew's run output, Colby identified the unreachable `both_wrap` bin and the stale `crv/coverage.py` and `crv/txn.py` copies that left the burst-length coverpoints at 0/4; Matthew applied the fixes and reran on Eustis to 178/178 bins. The vplan was drafted by Colby (`ea6de3c`) and finished by Matthew (`614b715`).

**What slipped, and who picked it up:** the first mutation run failed on the clean baseline. The first layout hard-coded the RTL path, so the harness's mutant swap could not reach it, and the default regression (5 seeds × 3,000 cycles) was heavy enough to time out. Matthew repacked the suite into `tb/fifo_crv` with the provided Makefile and cut the default to 3 seeds × 400 cycles (`8b01b4c`, `314810b`), after which the released pool scored 8/8.

---

## Non-code contributions

Real work that leaves a thin git trace.

| Member | Contribution | Where it shows |
|--------|--------------|----------------|
| Matthew Krumholz | Created the repo and its folder structure, and added the spec and the deliverable templates | `2e6d4ee`, `8d2e920`, `d66e81d` |
| Matthew Krumholz | Brought his HW4 testbench in as the starting point, then archived the old version | `8d2e920` (`Code/Layered_env.py`), `ea7e617` (`Code/old/`) |
| Matthew Krumholz | Finished the vplan, including the risk and closure sections | `614b715` (`Deliverables/vplan.md`), moved to `Final_zip/` in `8b01b4c` |
| Matthew Krumholz | Ran the full suite (11/11) and the released mutation pool (8/8) on Eustis, and debugged the harness timeout | `8b01b4c`, `314810b`; FINDINGS.md; REPORT §6–7 |
| Matthew Krumholz | Assembled the submission folder: final `crv/stim.py`, `tb/env.py`, `test_fifo.py` and FINDINGS.md | `314810b` (`Final_zip/`) |
| Matthew Krumholz | Wrote the AI log, and removed a stray Word lock file | `e805065` (`Final_zip/ai_log.md`) |
| Colby Tuttle | Report: drafted all 11 sections with the traceability table and environment figure, filled them from Matthew's Eustis results, and exported the PDF | `64a5f79`, `9f99742`, `7309548`, `4350fbc` |
| Colby Tuttle | Set up the Eustis flow on his own account and ran the test suite | — |
| Colby Tuttle | Contributions record | CONTRIBUTIONS.md |

---

## AI assistance

Consistent with the course policy and `ai_log.md`. The verifier is a named person.

| Where | Used for | Verified by | Where the verification shows |
|-------|----------|-------------|------------------------------|
| `vplan.md` | Claude drafted the plan from `fifo.md` and flagged the spec gaps | Colby Tuttle, Matthew Krumholz | `vplan.md` §5 |
| `tb/env.py` | Claude rebuilt Matthew's HW4 testbench into the project environment | Matthew Krumholz | clean RTL: 11/11 tests passed |
| `crv/stim.py`, `test_fifo.py` | Claude wrote the pyvsc generator, the coverage model and the tests | Matthew Krumholz | corner-mode assertions pass; released pool 8/8; coverage 178/178 |
| Harness integration | Claude repacked the suite into `tb/fifo_crv` after Matthew pasted the harness Makefile | Matthew Krumholz | `ai_log.md` entries 4–5 |
| Report and planning (Colby) | Claude drafted the report, the work split and the Eustis setup steps; every number comes from Matthew's Eustis runs | Colby Tuttle | REPORT.pdf, FINDINGS.md |
| Study copy, not submitted (Colby) | Claude built a separate reference implementation of both layers to learn each part; it is not in this repo | Colby Tuttle | — |

---

## Attestation

- [ ] Every claim above can be traced to the repo history.
- [ ] Both members have read this file and agree it is accurate.
- [ ] Each member has separately submitted their confidential individual peer eval, if the course requires one for Project 1.
