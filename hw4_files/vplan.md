# Verification plan — ALU (`dut/alu.sv`)

**Author:** Colby Tuttle · **Spec version:** `dut/specs/alu.md` + `lib/models/alu_model.py`, packet rev 8b9d934 · **Date:** 2026-09-25

> The plan is the argument; the tests in `test_alu.py` are its evidence.
> Every test names the rows below that it covers, and every feature row names
> the test that covers it.

## 1. Scope

**In scope:** The 8-bit (`WIDTH = 8`, default) ALU. That means all eight
operations (`op` = 0..7), the `result` bus, and the three flags `zero`, `carry`
and `overflow`, checked against the golden model `alu_model()` *and* against
hand-computed values taken from the spec.

**Out of scope:** Any `WIDTH` other than 8, timing and synthesis, and power.
Undriven or X/Z inputs are also out. See §7.

**Assumptions about the environment:** The design is purely combinational. It
has no clock, no reset and no state. Inputs are driven to known 0/1 values,
the logic settles for one timestep (`Timer(1, "ns")`), then all four outputs
are sampled. The golden model is the reference: where the prose and the model
disagree or the prose is silent, the model wins, and the disagreement is
recorded in §5.

## 2. Feature list

One row per behavior. `Req` cites `specs/alu.md` (§ = heading), or the model
where the prose is silent.

| ID  | Feature | Req | Priority | How it is verified |
|-----|---------|-----|----------|--------------------|
| F1  | ADD: `result = (a + b) mod 2^8` | Operations, op 0 | H | directed (T1) |
| F2  | SUB: `result = (a − b) mod 2^8` | Operations, op 1 | H | directed (T2) |
| F3  | AND: bitwise `a & b` | Operations, op 2 | M | directed (T3) |
| F4  | OR: bitwise `a \| b` | Operations, op 3 | M | directed (T3) |
| F5  | XOR: bitwise `a ^ b` | Operations, op 4 | M | directed (T3) |
| F6  | SLT: `1` iff `a < b` as **signed** two's-complement values, else `0` | Operations, op 5 | H | directed (T4) |
| F7  | SLL: `a << sh`, vacated bits are 0, bits shifted out are lost | Operations, op 6 | H | directed (T5) |
| F8  | SRL: `a >> sh`, **logical** (vacated MSBs are 0) | Operations, op 7 | H | directed (T5) |
| F9  | `zero` = 1 iff `result == 0`, for **every** op | Flags · zero | H | directed (T1–T6, focused in T6) |
| F10 | ADD `carry` = carry out of the MSB (`a + b ≥ 2^8`) | Flags · carry | H | directed (T1) |
| F11 | SUB `carry` = **borrow** (`1` iff `a < b` unsigned) | *model only* (see A2) | H | directed (T2) |
| F12 | ADD `overflow` = **signed** overflow (same-sign operands, result sign differs) | Flags · overflow + model (see A1) | H | directed (T1) |
| F13 | SUB `overflow` = **signed** overflow (opposite-sign operands, result sign ≠ `a`'s sign) | Flags · overflow + model (see A1) | H | directed (T2) |
| F14 | `carry = overflow = 0` for AND, OR, XOR, SLT, SLL, SRL | Flags · carry / overflow | M | directed (T3, T4, T5, T6) |
| F15 | Shift amount `sh = b[2:0]`, upper bits of `b` ignored (`b = 9` shifts by 1, `b = 8` shifts by 0) | Operations · Shift amount | H | directed (T5) |
| F16 | Purely combinational: outputs depend only on the current `a, b, op` | Timing | L | implicit: every test drives a vector and checks it with no reset or history (see §7) |

## 3. Coverage model

The operand classes used below are **ZERO** `00`, **ONE** `01`,
**MAXPOS** `7F`, **MINNEG** `80`, **ALLONES** `FF`, **POS** `02–7E`, and
**NEG** `81–FE`.

| ID | Coverpoint | Bins | Why these bins |
|----|-----------|------|----------------|
| C1 | `op` | 8 bins, one per op 0..7 | Every operation must be exercised at least once. |
| C2 | `a` class, `b` class | ZERO, ONE, MAXPOS, MINNEG, ALLONES, POS, NEG | These are the spec's named corners (`00/FF/7F/80`) plus the general interiors. |
| C3 | `carry` (ADD, SUB) | 0, 1 | A flag that is never seen at 1 is never checked (catches a stuck-at-0 like `drop_add_carry`). |
| C4 | `overflow` (ADD, SUB) | 0, 1, positive→negative, negative→positive | Overflow in *both* directions, since a one-sided formula bug would pass half the cases. |
| C5 | SLT sign pair | (+,+), (+,−), (−,+), (−,−), `a == b` | (+,−) and (−,+) are exactly where signed and unsigned compares disagree. |
| C6 | shift amount `sh` | 0, 1..6, 7 (= `WIDTH−1`); plus `b ≥ 8` with `b[7:3] ≠ 0` | The boundaries 0 and `WIDTH−1`, and proof that the upper bits of `b` are ignored. |
| C7 | `zero` | 0, 1 | Both values under every op (spec corner list). |
| C8 | ADD/SUB wrap distance | exactly at the wrap, one below, one above | The spec's "exactly at, and one either side" boundary list. |

**Crosses**

| ID | Cross | The interaction it is aimed at |
|----|-------|-------------------------------|
| X1 | `op` × `a` class × `b` class (ADD, SUB, AND, OR, XOR) | Operator-substitution bugs (e.g. AND→OR) only show on bit patterns where the two ops differ. Equal operands (`a == b`) hide XOR↔ZERO and SUB-borrow bugs. |
| X2 | `op` × `zero` | A zero flag computed from part of the result, or only for some ops, shows up only when each op produces 0 and non-0. |
| X3 | SLT sign pair × SLT result | Catches a signed→unsigned compare (`slt_unsigned`) and `<` vs `<=` (the `a == b` bin). |
| X4 | {SLL, SRL} × `sh` × asymmetric `a` (`81`, `01`, `80`) | Direction swaps (SLL↔SRL), arithmetic-vs-logical SRL, and off-by-one shift widths. A symmetric `a` such as `FF` or `81` alone cannot tell some of these apart. |
| X5 | ADD × (`carry`, `overflow`) ∈ {00, 01, 10, 11} | Carry and overflow are independent. A bug that computes overflow from carry is caught only when the two differ (`7F+01` → 0/1, `FF+01` → 1/0). |

**Illegal / ignore bins:** None for `op`. All eight 3-bit codes are defined,
so the spec's "undefined opcodes" clause cannot be reached at `WIDTH = 8`
(see A5). For shifts, the result bins for `b ≥ 8` are *not* ignored, because
the spec explicitly defines them (F15).

**Status:** This week the coverage model is an outline. The directed vectors
were chosen by hand to hit every bin above, but there are no automated
coverpoints yet to *measure* the hits (see §7).

## 4. Test matrix

| Test | Features | Coverage hit | Kind | Pass criterion |
|------|----------|--------------|------|----------------|
| T1 `test_add_boundaries` | F1, F9, F10, F12 | C2, C3, C4, C8, X5 | directed | All 12 vectors: the model equals the hand-computed `(result, zero, carry, overflow)`, and the DUT equals the model on all four outputs. |
| T2 `test_sub_boundaries` | F2, F9, F11, F13 | C2, C3, C4, C8, X1 (`a == b`) | directed | Same, 12 vectors, including 0−1 (borrow), `80−01`, `7F−FF` and `00−80` (overflow). |
| T3 `test_logic_ops` | F3, F4, F5, F14 | C1, C2, X1 | directed | 8 operand pairs × {AND, OR, XOR}. Each pair puts 00/01/10/11 in some bit column. `carry = overflow = 0`. |
| T4 `test_slt_signed` | F6, F14 | C5, X3 | directed | 12 vectors covering all four sign pairs, equal operands and the `7F`/`80` extremes. The result is 0/1 and `zero` is its inverse. |
| T5 `test_shift_amounts` | F7, F8, F14, F15 | C6, X4 | directed | `a` ∈ {81, 01, 80, FF} × `sh` 0..7 for both shifts, plus 6 vectors with `b ≥ 8` (`08, 09, 0F, FF, 80, 7A`) shifting by `b[2:0]`. |
| T6 `test_zero_every_op` | F9, F14 | C7, X2 | directed | For each of the 8 ops, one vector where `zero = 1` and one where `zero = 0`. The vector choice is self-checked against the model. |

**Traceability check:** Every F-row F1–F15 has at least one test. F16 is
covered implicitly and noted in §7. Every test names its F-rows in a comment in
`test_alu.py`.

## 5. Risk and spec ambiguity

| # | Ambiguity or risk | Where in the spec | How I resolved it | Residual |
|---|-------------------|-------------------|-------------------|----------|
| **A1** | **Overflow on unsigned operations.** The prose says overflow is set "when the mathematical result … does not fit in `WIDTH` bits" but never says *signed* or *unsigned*. Read as unsigned, `FF + 01 = 256` does not fit, so overflow should be 1; the RTL/model give 0. `7F + 01 = 128` fits unsigned, so overflow should be 0; the RTL/model give 1. Under the unsigned reading, overflow would be the same as carry and would carry no extra information. | Flags · overflow | **Assumed signed** (two's-complement), following the golden model. T1 pins both disagreeing vectors (`FF+01`, `7F+01`) so that a change to either reading fails loudly. | The spec should say "signed (two's-complement) overflow". A user of this ALU for unsigned math must use `carry`, not `overflow`. |
| **A2** | **SUB carry polarity.** The spec defines `carry` only for ADD ("carry out of the MSB"). For SUB, the model sets `carry = 1` when a **borrow** occurs (`00 − 01` → carry 1, `05 − 03` → carry 0). That is the opposite of the ARM/6502 convention, where `carry = NOT borrow`. | Flags · carry (only ADD is defined) | **Assumed borrow**, following the model (the comment there says `# borrow`). T2 checks both polarities. | A designer following the ARM convention would build an inverted SUB carry that the prose does not rule out. The spec should state the polarity. |
| **A3** | **Shift amount ≥ `WIDTH`.** The corner list asks for "shifts by `b ≥ WIDTH`", which invites the natural expectation that shifting by 8 or more clears the result (as Verilog `a << b` would). The spec instead keeps only `b[2:0]`, so `b = 8` shifts by **0** and `SLL(01, 08) = 01`, not `00`. | Operations · Shift amount vs. Corner cases | **Followed the explicit rule** (`sh = b[2:0]`). T5 checks `b = 08, 09, 0F, FF, 80, 7A`. | This one is well specified at `WIDTH = 8`; the risk is reader expectation. See A4 for other widths. |
| A4 | **Shift amount at non-power-of-2 `WIDTH`.** For `WIDTH = 6`, `$clog2(6) = 3` bits allows shift amounts of 6 and 7, which are ≥ `WIDTH`, so the result is 0. The "upper bits do not participate" rule does not say what happens then. For `WIDTH = 1`, `$clog2(1) = 0` makes `b[SH-1:0]` = `b[-1:0]`, an illegal slice, while the model quietly uses 1 bit. | Parameters; Shift amount | Out of scope (only `WIDTH = 8` is tested). Recorded here. | Unverified. The RTL and model may already diverge at `WIDTH = 1`. |
| A5 | **"Undefined opcodes" clause.** `op` is 3 bits and all 8 codes are defined, so no undefined opcode exists. The RTL's `default: result = '0` is unreachable. | Operations (last paragraph) | Noted. There is nothing to test at the current width. | Dead code. A hidden mutant on `default` cannot be found by any legal stimulus. |
| A6 | **Where the contract lives.** The handout says `alu.sv`'s header documents the ops and flags. In fact the header only points to `specs/alu.md`, and the flag semantics come from that file and the model. | `alu.sv` header | Used `specs/alu.md` and the model as the contract. | Documentation drift. |
| R1 | **Oracle risk.** The DUT is compared against a Python model written by the same author team. A shared misunderstanding would pass. | — | Every directed vector also carries a **hand-computed** expectation from the prose, and the test asserts the model matches it before checking the DUT. | Only the 152 hand vectors are independently checked. The rest of the 2^19 input space is not. |

**Priority:** The high-priority items are the arithmetic flags (F10–F13), where
A1 and A2 live and where students and designers most often disagree, followed
by SLT signedness (F6) and the shift-amount rule (F15). Logic ops (F3–F5) are
medium priority because the only likely bug is operator substitution, which T3
targets directly.

## 6. Closure criteria

- Functional coverage target: **100 %** of the bins and crosses in §3. This
  week it is met by construction (vectors chosen per bin) and not measured.
  Week 3 adds `cocotb-coverage` coverpoints to measure it.
- Mutation target: **8/8** on the released pool (achieved). **≥ 90 %** on the
  hidden pool.
- Assertions: none this week (combinational DUT, cocotb checks only).
- Tests green under **both** Verilator 5.020 and Icarus.

## 7. What this does NOT verify

These directed tests check 152 hand-picked vectors out of 2^16 operand pairs
per op (2^19 in total), so they are **not exhaustive**. A fault that only fires on an operand pair
none of them happened to use, such as a stuck bit in the middle of the adder or
a wrong result for one specific `a`, `b` pair, would survive. Only exhaustive
simulation (feasible here, 2^19 vectors) or a seeded random loop would reach
it, and both are planned for Week 3. The coverage model in §3 is an **outline,
not a measurement**: nothing yet records which bins were hit, so "100 %" is a
claim made by construction, not an observed number. **Only `WIDTH = 8` is
checked.** The parameterized behavior, including the non-power-of-2 and
`WIDTH = 1` shift-amount questions (A4), is out of reach because the testbench
and Makefile build only the default. **Signed-vs-unsigned overflow (A1) and
SUB-carry polarity (A2) are verified only against my assumed reading.** If the
spec author intended the other reading, these tests would pass a design that is
wrong, and only a clarified spec can close that. The unreachable `default`
branch (A5) cannot be exercised by any legal input. **Purely combinational
behavior (F16)** is checked only implicitly, by never relying on history. There
is no test that drives the same inputs after different prior vectors, and no
check for latches or glitches. **X/Z propagation, timing, synthesis results,
and gate-level equivalence** are all outside what a cocotb RTL simulation can
show. Finally, the tests share the golden model as their oracle, so any
behavior where the model itself is wrong *and* my hand values agree with it is
invisible to this plan.
