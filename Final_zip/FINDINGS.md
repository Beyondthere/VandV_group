# FINDINGS — Group-21 · Matthew Krumholz and Colby Tuttle

> The number is the start of the argument, not the end of it. This file is
> where you say what the number means and what it does not cover.

## Score

| Pool | found | total | % |
|------|------:|------:|--:|
| released (practice) | 8 | 8 | 100.0 |
| hidden (reported at grading) | n/a | n/a | n/a |

**Command run:**

```bash
just mutate fifo_crv

python -m craft_mutate.mutate --tb tb/fifo_crv --pool tb/fifo_crv/mutants_released.yaml --sim icarus
[baseline] running clean fifo.sv through fifo_crv ...
  clean RTL: 11 tests passed.

  [found  ] full_offbyone        (test-failed)  -- full asserts one entry too early (cnt == DEPTH-1)
  [found  ] empty_offbyone       (test-failed)  -- empty asserts one entry too early (cnt == 1)
  [found  ] ignore_full          (test-failed)  -- writes are accepted even when full (overflow)
  [found  ] ignore_empty         (test-failed)  -- reads are accepted even when empty (underflow)
  [found  ] count_wr_dec         (test-failed)  -- a write-only cycle decrements the count
  [found  ] rd_data_wrptr        (test-failed)  -- rd_data reads from the write pointer instead of the read pointer
  [found  ] mem_corrupt          (test-failed)  -- stored data is corrupted (+1) on write
  [found  ] wrptr_wrap_early     (test-failed)  -- write pointer wraps one slot early

==== found/total = 8/8  =  100.0%  (threshold 90%) ====
```

## Survivors

**The released pool has no survivors (8/8).** T

## Residual risk

What this suite still cannot catch, by fault class:

1. **`rd_data` while empty.** The spec leaves it undefined, so it is not checked.
2. **Reset priority.** The spec is silent on `wr_en`/`rd_en` during reset.
3. **Parameter .** Only WIDTH=8, DEPTH=8.
4. **behavior.** Sampling is cycle-level only.
5. **`almost_full`.** Not in the spec or RTL, so nothing verifies it.

**If I had another day:** TODO. If a survivor was "reached but not noticed", add a check. If "not reached", add a constraint mode that targets that state. Pick whichever the real list points to.
