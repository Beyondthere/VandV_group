"""FIFO tests. Directed tests trace to vplan section 4.

Reproduce a random run exactly:
    SEEDS="1 2 3" N_CYC=3000 make
The seed list and N_CYC are logged at the start of every CRV test.
"""
import os
import random

import cocotb

from tb.env import FifoEnv, DEPTH, WIDTH, MASK
from crv import stim as cov
from crv.stim import run_seeds, run_corner_modes

SEEDS = [int(s) for s in os.environ.get("SEEDS", "1 2 3").split()]
N_CYC = int(os.environ.get("N_CYC", 400))
COV_TARGET = float(os.environ.get("COV_TARGET", 100))
COV_ENFORCE = os.environ.get("COV_ENFORCE", "0") == "1"


async def make_env(dut):
    env = FifoEnv(dut)
    await env.start()
    return env


# ---------------------------------------------------------------- directed
@cocotb.test()
async def test_fill_and_overwrite(dut):          # F2 F3 F10 F11
    env = await make_env(dut)
    for i in range(DEPTH):
        await env.step(wr=1, data=0x10 + i)
    for bad in (0xEE, 0xDD, 0xCC):               # write-while-full: dropped
        await env.step(wr=1, data=bad)
    await env.drain()


@cocotb.test()
async def test_drain_and_overread(dut):          # F4 F5 F6
    env = await make_env(dut)
    for i in range(4):
        await env.step(wr=1, data=0x20 + i)
    await env.drain()
    for _ in range(4):                           # read-while-empty: ignored
        await env.step(rd=1)
    await env.step(wr=1, data=0xA5)              # pointers must not have moved
    await env.step(wr=1, data=0x5A)
    await env.drain()


@cocotb.test()
async def test_simultaneous_rw(dut):             # F7 F8 F9
    env = await make_env(dut)
    await env.step(wr=1, rd=1, data=0x31)        # at empty: only the write happens
    for i in range(1, 5):
        await env.step(wr=1, data=0x31 + i)
    for i in range(12):                          # mid-occupancy: count unchanged
        await env.step(wr=1, rd=1, data=0x60 + i)
    while env.occ < DEPTH:
        await env.step(wr=1, data=0x80 + env.occ)
    await env.step(wr=1, rd=1, data=0xF0)        # at full: write dropped, read happens
    await env.step(wr=1, rd=1, data=0xF1)
    await env.drain()


@cocotb.test()
async def test_wrap_around(dut):                 # F11 F12
    env = await make_env(dut)
    n = 0
    for offset in range(DEPTH + 1):
        for _ in range(offset):
            await env.step(wr=1, data=n); n += 1
        for _ in range(offset):
            await env.step(rd=1)
        for _ in range(DEPTH):
            await env.step(wr=1, data=n); n += 1
        await env.drain()


@cocotb.test()
async def test_reset_mid_run(dut):               # F1
    env = await make_env(dut)
    for level in (0, 3, DEPTH):                  # reset from empty / partial / full
        await env.step(rst=1)
        for i in range(level):
            await env.step(wr=1, data=0x40 + i)
        await env.step(rst=1)
        await env.step(wr=1, data=0xC3)          # fresh FIFO: only this entry
        await env.step(rd=1)
        await env.step(rd=1)                     # now empty: ignored


@cocotb.test()
async def test_reset_with_requests(dut):         # F1 F13 (security thread)
    env = await make_env(dut)
    mid = max(2, DEPTH // 2)
    levels = sorted({0, 1, mid, DEPTH - 1, DEPTH})
    for level in levels:
        for wr in (0, 1):
            for rd in (0, 1):
                await env.step(rst=1)
                for i in range(level):
                    await env.step(wr=1, data=0x30 + i)
                await env.step(rst=1, wr=wr, rd=rd, data=0x99)   # reset must win
                assert env.occ == 0
                await env.step(wr=1, data=0xA5)
                await env.step(rd=1)


@cocotb.test()
async def test_data_patterns(dut):               # F14
    env = await make_env(dut)
    pats = [0, MASK] + [1 << i for i in range(WIDTH)] + [MASK ^ (1 << i) for i in range(WIDTH)]
    for i in range(0, len(pats), DEPTH):
        for p in pats[i:i + DEPTH]:
            await env.step(wr=1, data=p)
        await env.drain()


@cocotb.test()
async def test_random_interleaving(dut):         # your original HW4 test, unchanged
    call = await make_env(dut)
    rng = random.Random(1)
    # (p_wr, p_rd) phases: write-heavy reaches full, read-heavy reaches empty
    for p_wr, p_rd in [(0.5, 0.5), (0.9, 0.2), (0.2, 0.9), (0.7, 0.7)]:
        for _ in range(150):
            await call.step(
                wr=int(rng.random() < p_wr),
                rd=int(rng.random() < p_rd),
                data=rng.getrandbits(WIDTH),
            )
    await call.drain()


# ------------------------------------------------------------------ random
@cocotb.test()
async def test_crv_regression(dut):              # F2-F12 F14
    env = await make_env(dut)
    dut._log.info(f"CRV seeds={SEEDS} N_CYC={N_CYC} "
                  f"cmd='SEEDS=\"{' '.join(map(str, SEEDS))}\" N_CYC={N_CYC} make'")
    await run_seeds(env, SEEDS, N_CYC, dut._log.info)


@cocotb.test()
async def test_crv_corner_modes(dut):            # F3 F5 F8 F9
    env = await make_env(dut)
    await run_corner_modes(env, SEEDS[0] + 1000, 200, dut._log.info)


@cocotb.test()
async def test_zz_coverage_report(dut):
    pct = cov.summary(dut._log.info)
    if COV_ENFORCE:
        assert pct >= COV_TARGET, f"coverage {pct:.1f}% < target {COV_TARGET}%"
