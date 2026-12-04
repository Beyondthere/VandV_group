"""Layered FIFO testbench in one file: config, Driver, Monitor, Scoreboard, FifoEnv.

Driver     pin wiggling only.
Monitor    reads pins (inputs and outputs) 1 ns after the rising edge and
           publishes one observation dict per clock. Knows nothing about the model.
Scoreboard FifoModel is the reference queue, plus model-independent invariants.
FifoEnv    glues them; coverage subscribes to the monitor.
"""
import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, Timer
from models.fifo_model import FifoModel

# ---- config (must match the DUT build; defaults 8/8) -----------------------
WIDTH = int(os.environ.get("WIDTH", 8))
DEPTH = int(os.environ.get("DEPTH", 8))
MASK = (1 << WIDTH) - 1


# ---- Driver ----------------------------------------------------------------
class Driver:
    def __init__(self, dut):
        self.dut = dut

    async def reset(self, cycles=3):
        d = self.dut
        d.wr_en.value = 0
        d.rd_en.value = 0
        d.wr_data.value = 0
        d.rst_n.value = 0
        for _ in range(cycles):
            await RisingEdge(d.clk)
            await Timer(1, units="ns")
        d.rst_n.value = 1

    async def cycle(self, wr, rd, data, rst=0):
        """One clock. rst=1 pulses rst_n low for this edge (wr/rd still driven)."""
        d = self.dut
        await FallingEdge(d.clk)
        d.rst_n.value = 0 if rst else 1
        d.wr_en.value = wr
        d.rd_en.value = rd
        d.wr_data.value = data
        await RisingEdge(d.clk)


# ---- Monitor ---------------------------------------------------------------
class Monitor:
    def __init__(self, dut):
        self.dut = dut
        self.prev_count = 0          # last observed count = pre-edge occupancy
        self.wr_idx = 0              # derived write pointer (performed writes mod DEPTH)
        self.rd_idx = 0
        self.subs = []

    def subscribe(self, fn):
        self.subs.append(fn)

    def publish(self, obs):
        for fn in self.subs:
            fn(obs)

    async def sample(self):
        await Timer(1, units="ns")
        d = self.dut
        empty = int(d.empty.value)
        obs = {
            "count": int(d.count.value),
            "full": int(d.full.value),
            "empty": empty,
            "rd_data": int(d.rd_data.value) if not empty else None,
            "wr": int(d.wr_en.value),
            "rd": int(d.rd_en.value),
            "data": int(d.wr_data.value),
            "rst": int(not int(d.rst_n.value)),
        }
        pre = self.prev_count
        rst = obs["rst"]
        do_wr = (not rst) and obs["wr"] and pre < DEPTH
        do_rd = (not rst) and obs["rd"] and pre > 0
        obs.update(occ_pre=pre, do_wr=int(bool(do_wr)), do_rd=int(bool(do_rd)),
                   wr_idx=self.wr_idx, rd_idx=self.rd_idx)
        if rst:
            self.wr_idx = self.rd_idx = 0
        else:
            if do_wr:
                self.wr_idx = (self.wr_idx + 1) % DEPTH
            if do_rd:
                self.rd_idx = (self.rd_idx + 1) % DEPTH
        self.prev_count = obs["count"]
        return obs


# ---- Scoreboard ------------------------------------------------------------
class Scoreboard:
    def __init__(self):
        self.model = FifoModel(WIDTH, DEPTH)
        self.model.reset()
        self.n_checks = 0

    def check(self, obs, cyc):
        m = self.model
        ctx = f"cycle {cyc} (wr={obs['wr']} rd={obs['rd']} data={obs['data']:#x} rst={obs['rst']})"

        # model-independent invariants (spec behavior 5)
        assert 0 <= obs["count"] <= DEPTH, f"{ctx}: count {obs['count']} out of range"
        assert obs["full"] == int(obs["count"] == DEPTH), f"{ctx}: full flag vs count"
        assert obs["empty"] == int(obs["count"] == 0), f"{ctx}: empty flag vs count"
        assert not (obs["full"] and obs["empty"]), f"{ctx}: full and empty together"

        # reference model
        if obs["rst"]:
            m.reset()                       # reset wins over wr/rd (vplan risk 3)
        else:
            m.step(obs["wr"], obs["data"], obs["rd"])
        assert obs["count"] == m.count, f"{ctx}: count DUT={obs['count']} MODEL={m.count}"
        assert obs["full"] == int(m.full), f"{ctx}: full DUT={obs['full']} MODEL={int(m.full)}"
        assert obs["empty"] == int(m.empty), f"{ctx}: empty DUT={obs['empty']} MODEL={int(m.empty)}"
        if not m.empty:                     # rd_data only defined when !empty
            assert obs["rd_data"] == m.head, f"{ctx}: head DUT={obs['rd_data']} MODEL={m.head}"
        self.n_checks += 1


# ---- Env -------------------------------------------------------------------
class FifoEnv:
    def __init__(self, dut, coverage=True):
        self.dut = dut
        self.driver = Driver(dut)
        self.drive = self.driver            # your original attribute name
        self.monitor = Monitor(dut)
        self.score = Scoreboard()
        self.cyc = 0
        if coverage:
            from crv.stim import sample as cov_sample
            self.monitor.subscribe(cov_sample)

    @property
    def occ(self):
        """Model occupancy (pre-edge); steers the random generator."""
        return self.score.model.count

    async def start(self):
        cocotb.start_soon(Clock(self.dut.clk, 10, units="ns").start())
        await self.driver.reset()

    async def step(self, wr=0, rd=0, data=0, rst=0):
        data &= MASK
        await self.driver.cycle(wr, rd, data, rst)
        obs = await self.monitor.sample()
        self.score.check(obs, self.cyc)     # check first: no coverage from a failing DUT
        self.monitor.publish(obs)
        self.cyc += 1
        return obs

    async def drain(self):
        while self.score.model.count > 0:
            await self.step(rd=1)


FifoCalls = FifoEnv                         # your original class name
