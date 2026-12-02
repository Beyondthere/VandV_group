"""STUDENT STARTER -- Week 4 FIFO testbench.

Build a driver / monitor / scoreboard testbench around the FWFT FIFO. Use the
golden model (models.fifo_model.FifoModel) as your scoreboard and check count,
full, empty, and rd_data *every* cycle. Hit the corners: fill to full, drain to
empty, write-while-full (dropped), read-while-empty (ignored), simultaneous
read+write, and pointer wrap.

Run:            make                # (or make SIM=icarus)
Score:          cd code && just mutate fifo        # found/total (released pool)

++ added a Driver, Monitor and Scoreboard
++ added spec sheet tb recomendations
++ added a FifoCall class to more easily push and pop the FIFO
"""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, Timer
from models.fifo_model import FifoModel

WIDTH = 8
DEPTH = 8
MASK = (1 << WIDTH) - 1

class FifoCalls:
    # the calls cocotb can make with this Test bench

    def __init__(self, dut):
        self.drive = Driver(dut)
        self.monitor = Monitor(dut)
        self.score = Scoreboard()
        self.cyc = 0
        self.dut = dut

    async def start(self):
        cocotb.start_soon(Clock(self.dut.clk, 10, units="ns").start())
        await self.drive.reset()

    async def step(self, wr=0, rd=0, data=0):
        data &= MASK
        await self.drive.cycle(wr, rd, data)
        self.score.check(wr, rd, data, await self.monitor.sample(), self.cyc)
        self.cyc += 1

    async def drain(self):
        # runn the fifo empty
        while self.score.model.count > 0:
            await self.step(rd=1)

class Driver:
    # Pin wiggle driver. called the driver class
    #two functions for driving a fifo reset and the cycling in bits

    def __init__(self, dut):
        self.dut = dut

    async def reset(self):
        self.dut.wr_en.value = 0
        self.dut.rd_en.value = 0
        self.dut.wr_data.value = 0
        self.dut.rst_n.value = 0
        for _ in range(3):
            await RisingEdge(self.dut.clk)
            await Timer(1, units="ns")
        self.dut.rst_n.value = 1

    async def cycle(self, wr_en, rd_en, wr_data):
        await FallingEdge(self.dut.clk)
        self.dut.wr_en.value = wr_en
        self.dut.rd_en.value = rd_en
        self.dut.wr_data.value = wr_data
        await RisingEdge(self.dut.clk)


class Monitor:
    """Reads the pins back 1 ns after the rising edge. Knows nothing about the model."""

    def __init__(self, dut):
        self.dut = dut

    async def sample(self):
        await Timer(1, units="ns")
        empty = int(self.dut.empty.value)
        return {
            "count": int(self.dut.count.value),
            "full": int(self.dut.full.value),
            "empty": empty,
            "rd_data": int(self.dut.rd_data.value) if not empty else None,
        }


class Scoreboard:
    """FifoModel is the oracle; checks all four outputs every cycle."""

    def __init__(self):
        self.model = FifoModel(WIDTH, DEPTH)
        self.model.reset()

    def check(self, wr, rd, data, actual, cycle_num):
        m = self.model
        m.step(wr, data, rd)  # the model's argument order is (wr, data, rd)
        ctx = f"Cycle {cycle_num} (wr={wr} rd={rd} data={data:#x})"
        assert actual["count"] == m.count, f"{ctx}: count DUT={actual['count']} MODEL={m.count}"
        assert actual["full"] == int(m.full), f"{ctx}: full DUT={actual['full']} MODEL={int(m.full)}"
        assert actual["empty"] == int(m.empty), f"{ctx}: empty DUT={actual['empty']} MODEL={int(m.empty)}"
        if not m.empty:
            assert actual["rd_data"] == m.head, f"{ctx}: head DUT={actual['rd_data']} MODEL={m.head}"


#driver, monitor, and scorboard classes set up!
#will use the md spec file to test and make sure the HDL is doing what it's specs call for.

#from spec: Fill to `full` and write-while-full (dropped)
@cocotb.test()
async def test_fill_and_overwrite(dut):
    call = FifoCalls(dut)
    await call.start()
    for i in range(DEPTH):
        await call.step(wr=1, data=0x10 + i)
    for bad in (0xEE, 0xDD, 0xCC):          # write-while-full: must be dropped
        await call.step(wr=1, data=bad)
    await call.drain()

#from spec: drain to `empty` and read-while-empty
@cocotb.test()
async def test_drain_and_overread(dut):
    call = FifoCalls(dut)
    await call.start()
    for i in range(4):
        await call.step(wr=1, data=0x20 + i)
    await call.drain()
    for _ in range(4):                      # read-while-empty: must be ignored
        await call.step(rd=1)
    await call.step(wr=1, data=0xA5)         # pointers must not have moved
    await call.step(wr=1, data=0x5A)
    await call.drain()

#from spec: simultaneous r+w at the boundaries
@cocotb.test()
async def test_simultaneous_rw(dut):
    call = FifoCalls(dut)
    await call.start()
    await call.step(wr=1, rd=1, data=0x31)   # at empty: only the write happens
    for i in range(1, 5):
        await call.step(wr=1, data=0x31 + i)
    for i in range(12):                     # mid-occupancy: count unchanged
        await call.step(wr=1, rd=1, data=0x60 + i)
    while call.score.model.count < DEPTH:
        await call.step(wr=1, data=0x80 + call.score.model.count)
    await call.step(wr=1, rd=1, data=0xF0)   # at full: write dropped, read happens
    await call.step(wr=1, rd=1, data=0xF1)
    await call.drain()

#from spec: pointer wrap-around
@cocotb.test()
async def test_wrap_around(dut):
    call = FifoCalls(dut)
    await call.start()
    n = 0
    for offset in range(DEPTH + 1):         # shift the pointers to every offset
        for _ in range(offset):
            await call.step(wr=1, data=n); n += 1
        for _ in range(offset):
            await call.step(rd=1)
        for _ in range(DEPTH):              # then fill across the boundary
            await call.step(wr=1, data=n); n += 1
        await call.drain()

#from spec: ordering guarantee under random interleaving
@cocotb.test()
async def test_random_interleaving(dut):
    call = FifoCalls(dut)
    await call.start()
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
