"""FIFO tests. Directed tests trace to vplan section 4.

Reproduce a random run exactly:
    SEEDS="1 2 3" N_CYC=3000 make -f Makefile.crv
The seed list and N_CYC are logged at the start of every CRV test.
"""
import os
import random

import cocotb
from cocotb_coverage.coverage import coverage_db

from tb.env import FifoEnv, DEPTH, WIDTH, MASK
from crv.txn import FifoGen
from crv import coverage as cov

SEEDS = [int(s) for s in os.environ.get("SEEDS", "1 2 3 4 5").split()]
N_CYC = int(os.environ.get("N_CYC", 3000))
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
                  f"cmd='SEEDS=\"{' '.join(map(str, SEEDS))}\" N_CYC={N_CYC} make -f Makefile.crv'")
    for seed in SEEDS:
        gen = FifoGen(seed)
        await env.step(rst=1)                    # clean start per seed
        for _ in range(N_CYC):
            wr, rd, data, rst = gen.next(env.occ)
            await env.step(wr=wr, rd=rd, data=data, rst=rst)
        await env.drain()
        dut._log.info(f"seed={seed} cycles={N_CYC} trace_hash={gen.trace_hash()}")


@cocotb.test()
async def test_crv_corner_modes(dut):            # F3 F5 F8 F9
    env = await make_env(dut)
    gen = FifoGen(SEEDS[0] + 1000)
    for target in ("full", "empty"):
        gen.force("edge", target)
        for _ in range(400):
            wr, rd, data, rst = gen.next(env.occ)
            await env.step(wr=wr, rd=rd, data=data, rst=rst)
    gen.force(None)
    hits = coverage_db["top.X1_occ_x_req"].detailed_coverage
    for b in (("D", "11"), ("0", "11"), ("D", "10"), ("0", "01")):
        assert hits.get(b, 0) > 0, f"corner {b} not hit in 800 edge-mode draws"


@cocotb.test()
async def test_zz_coverage_report(dut):
    pct = cov.summary(dut._log.info)
    if COV_ENFORCE:
        assert pct >= COV_TARGET, f"coverage {pct:.1f}% < target {COV_TARGET}%"
