"""HW4 -- layered (driver / monitor / scoreboard) testbench for the FWFT FIFO.

Block diagram -- the three parts talk only in transactions:

                 FifoTxn(wr_en, rd_en, wr_data)
   test seq. --------------------------------> FifoDriver --pins--> +------+
                                               (falling edge)       | fifo |
                                                                    | DUT  |
   FifoScoreboard <--(FifoTxn, FifoObs)-- FifoMonitor <--pins------ +------+
   (FifoModel oracle)                     (rising edge: inputs;
                                           +1 ns: outputs)

  * FifoDriver   turns transactions into pin wiggles. It knows nothing about
                 the model or the checks, so Project 1 can reuse it unchanged.
  * FifoMonitor  is passive. On EVERY rising edge it records the inputs the
                 DUT just saw (FifoTxn, incl. rst_n), waits 1 ns for the
                 outputs to settle, and records them (FifoObs).
  * FifoScoreboard steps FifoModel(8, 8) with the observed transaction (the
                 model's gating uses the PRE-edge state) and asserts count,
                 full, empty, and -- when !empty -- the FWFT head rd_data.
                 It also counts which corners were hit (reachability evidence).

Because the monitor watches every edge, idle cycles and reset cycles are
checked too -- not just the cycles a test happens to drive.

Run:    just test fifo            (Verilator)   |   just test fifo icarus
Score:  just mutate fifo
Random: FIFO_SEED=<n> FIFO_NCYC=<n> just test fifo
"""
import os
import random
from dataclasses import dataclass
from typing import Optional

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Event, FallingEdge, RisingEdge, Timer
from models.fifo_model import FifoModel

WIDTH = 8
DEPTH = 8
MASK = (1 << WIDTH) - 1
CLK_NS = 10


# =============================================================================
# Transactions
# =============================================================================
@dataclass
class FifoTxn:
    """What the DUT's inputs were at one rising edge."""
    wr_en: int = 0
    rd_en: int = 0
    wr_data: int = 0
    rst_n: int = 1


@dataclass
class FifoObs:
    """What the DUT's outputs were just after that edge."""
    count: int
    full: int
    empty: int
    rd_data: Optional[int]          # None if the bus is X/Z


# =============================================================================
# Driver -- transactions -> pins. No checking, no model. Reusable as-is.
# =============================================================================
class FifoDriver:
    def __init__(self, dut):
        self.dut = dut
        dut.wr_en.value = 0
        dut.rd_en.value = 0
        dut.wr_data.value = 0
        dut.rst_n.value = 0

    async def cycle(self, wr_en=0, rd_en=0, wr_data=0):
        """Drive one transaction: set pins on the falling edge, return after
        the rising edge that consumes them."""
        await FallingEdge(self.dut.clk)
        self.dut.wr_en.value = int(bool(wr_en))
        self.dut.rd_en.value = int(bool(rd_en))
        self.dut.wr_data.value = wr_data & MASK
        await RisingEdge(self.dut.clk)

    async def send(self, txn: FifoTxn):
        await self.cycle(txn.wr_en, txn.rd_en, txn.wr_data)

    async def reset(self, cycles=2, wr_en=0, rd_en=0, wr_data=0):
        """Hold rst_n low for `cycles` edges (enables may be held high to
        prove reset dominates), then release."""
        await FallingEdge(self.dut.clk)
        self.dut.rst_n.value = 0
        self.dut.wr_en.value = int(bool(wr_en))
        self.dut.rd_en.value = int(bool(rd_en))
        self.dut.wr_data.value = wr_data & MASK
        for _ in range(cycles):
            await RisingEdge(self.dut.clk)
        await FallingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        self.dut.wr_en.value = 0
        self.dut.rd_en.value = 0

    async def idle(self, n=1):
        for _ in range(n):
            await self.cycle(0, 0, 0)


# =============================================================================
# Monitor -- pins -> transactions. Passive; samples every rising edge.
# =============================================================================
class FifoMonitor:
    def __init__(self, dut, callback):
        self.dut = dut
        self.callback = callback          # called with (FifoTxn, FifoObs)

    def start(self):
        return cocotb.start_soon(self._run())

    async def _run(self):
        while True:
            await RisingEdge(self.dut.clk)
            # inputs as the DUT saw them at this edge (driven last falling edge)
            txn = FifoTxn(wr_en=int(self.dut.wr_en.value),
                          rd_en=int(self.dut.rd_en.value),
                          wr_data=int(self.dut.wr_data.value),
                          rst_n=int(self.dut.rst_n.value))
            # outputs after they settle
            await Timer(1, units="ns")
            rd = self.dut.rd_data.value
            obs = FifoObs(count=int(self.dut.count.value),
                          full=int(self.dut.full.value),
                          empty=int(self.dut.empty.value),
                          rd_data=int(rd) if rd.is_resolvable else None)
            self.callback(txn, obs)


# =============================================================================
# Scoreboard -- FifoModel is the oracle. Judges every cycle.
# =============================================================================
class FifoScoreboard:
    CORNERS = ("full", "empty", "write_while_full", "read_while_empty",
               "simul_rw", "simul_rw_at_full", "simul_rw_at_empty",
               "wr_ptr_wrap", "rd_ptr_wrap", "reset")

    def __init__(self, log, width=WIDTH, depth=DEPTH):
        self.log = log
        self.model = FifoModel(width, depth)
        self.depth = depth
        self.cycles = 0
        self.head_checks = 0
        self.errors = []
        self.hits = dict.fromkeys(self.CORNERS, 0)
        self._writes = 0                 # accepted writes since reset
        self._reads = 0                  # accepted reads since reset
        self.judged = Event("judged")    # set after every judged edge

    def on_cycle(self, txn: FifoTxn, obs: FifoObs):
        m = self.model
        # --- predict: step the model with the PRE-edge state -----------------
        if not txn.rst_n:
            m.reset()
            self._writes = self._reads = 0
            self.hits["reset"] += 1
        else:
            self._cover(txn)
            do_wr, do_rd = m.step(txn.wr_en, txn.wr_data, txn.rd_en)
            self._writes += do_wr
            self._reads += do_rd
            if do_wr and self._writes % self.depth == 0:
                self.hits["wr_ptr_wrap"] += 1
            if do_rd and self._reads % self.depth == 0:
                self.hits["rd_ptr_wrap"] += 1
        if m.full:
            self.hits["full"] += 1
        if m.empty:
            self.hits["empty"] += 1

        # --- compare all four outputs -----------------------------------------
        self.cycles += 1
        want = {"count": m.count, "full": int(m.full), "empty": int(m.empty)}
        got = {"count": obs.count, "full": obs.full, "empty": obs.empty}
        if not m.empty:
            want["rd_data"] = m.head
            got["rd_data"] = obs.rd_data
            self.head_checks += 1
        bad = [k for k in want if got[k] != want[k]]
        if bad:
            msg = (f"cycle {self.cycles} @{cocotb.utils.get_sim_time('ns'):.0f}ns "
                   f"{txn}: mismatch on {bad}: got {got}, want {want}")
            self.errors.append(msg)
            self.log.error(msg)
        self.judged.set()

    def _cover(self, txn):
        m = self.model                   # pre-edge state
        if txn.wr_en and m.full:
            self.hits["write_while_full"] += 1
        if txn.rd_en and m.empty:
            self.hits["read_while_empty"] += 1
        if txn.wr_en and txn.rd_en:
            if m.full:
                self.hits["simul_rw_at_full"] += 1
            elif m.empty:
                self.hits["simul_rw_at_empty"] += 1
            else:
                self.hits["simul_rw"] += 1

    def report(self):
        return (f"{self.cycles} cycles checked, {self.head_checks} head checks; "
                "corners hit: " + ", ".join(f"{k}={v}" for k, v in self.hits.items()))


# =============================================================================
# Env -- wires the three parts together for one test
# =============================================================================
class FifoEnv:
    def __init__(self, dut):
        self.dut = dut
        self.drv = FifoDriver(dut)
        self.sb = FifoScoreboard(dut._log)
        self.mon = FifoMonitor(dut, self.sb.on_cycle)

    async def start(self):
        cocotb.start_soon(Clock(self.dut.clk, CLK_NS, units="ns").start())
        self.mon.start()
        await self.drv.reset(cycles=3)

    @property
    def model(self):
        """The scoreboard's model -- tests read it to steer stimulus."""
        return self.sb.model

    async def cycle(self, wr_en=0, rd_en=0, wr_data=0):
        """Drive one transaction, then wait until the scoreboard has judged
        that edge, so a test that looks at `model` sees the post-edge state."""
        await self.drv.cycle(wr_en, rd_en, wr_data)
        # We are AT the rising edge that consumed this transaction; the monitor
        # judges it 1 ns from now. Clear here (not earlier) so an idle edge that
        # was judged while the driver waited cannot satisfy the wait.
        self.sb.judged.clear()
        await self.sb.judged.wait()

    def require(self, *corners):
        """Assert this test's stimulus actually REACHED the named corners."""
        missing = [c for c in corners if not self.sb.hits[c]]
        assert not missing, f"stimulus never reached corner(s) {missing}"

    async def finish(self, *corners):
        await self.drv.idle(2)                  # let the last edges be judged
        self.dut._log.info(self.sb.report())
        assert not self.sb.errors, \
            f"{len(self.sb.errors)} scoreboard mismatch(es); first: {self.sb.errors[0]}"
        assert self.sb.cycles > 0, "scoreboard never ran"
        self.require(*corners)


def data(i):
    """Distinct, non-trivial data per index so ordering/duplication bugs show."""
    return (0x5A + 37 * i) & MASK


# =============================================================================
# Tests
# =============================================================================
@cocotb.test()
async def test_reset_state(dut):
    """After reset: count 0, empty, not full; idle cycles change nothing."""
    env = FifoEnv(dut)
    await env.start()
    await env.drv.idle(4)
    await env.finish("reset", "empty")


@cocotb.test()
async def test_fill_then_overwrite(dut):
    """Fill to DEPTH (full asserted exactly there), attempt over-writes that
    must be DROPPED, then drain and prove the original data is intact."""
    env = FifoEnv(dut)
    await env.start()
    for i in range(DEPTH):
        assert env.model.count == i
        await env.cycle(wr_en=1, wr_data=data(i))
    assert env.model.full and env.model.count == DEPTH
    for i in range(4):                                  # over-writes
        await env.cycle(wr_en=1, wr_data=0xEE - i)
    for _ in range(DEPTH):                              # drain, checking order
        await env.cycle(rd_en=1)
    assert env.model.empty
    await env.finish("full", "write_while_full", "empty")


@cocotb.test()
async def test_drain_then_overread(dut):
    """Drain to empty (empty asserted exactly at 0), attempt over-reads that
    must be IGNORED, then refill and prove pointers and count are intact."""
    env = FifoEnv(dut)
    await env.start()
    for _ in range(3):                                  # over-read right after reset
        await env.cycle(rd_en=1)
    for i in range(5):
        await env.cycle(wr_en=1, wr_data=data(i))
    for _ in range(5):
        await env.cycle(rd_en=1)
    assert env.model.empty
    for _ in range(4):                                  # over-reads
        await env.cycle(rd_en=1)
    for i in range(3):                                  # refill: head must be data(10)
        await env.cycle(wr_en=1, wr_data=data(10 + i))
    for _ in range(3):
        await env.cycle(rd_en=1)
    await env.finish("empty", "read_while_empty")


@cocotb.test()
async def test_simultaneous_rw(dut):
    """Simultaneous read+write at every occupancy 0..DEPTH, including the
    boundaries: at empty only the write happens, at full only the read."""
    env = FifoEnv(dut)
    await env.start()
    n = 0
    for level in range(DEPTH + 1):
        while env.model.count < level:                  # bring to `level`
            await env.cycle(wr_en=1, wr_data=data(n)); n += 1
        while env.model.count > level:
            await env.cycle(rd_en=1)
        for _ in range(3):                              # 3 back-to-back r+w
            before = env.model.count
            await env.cycle(wr_en=1, rd_en=1, wr_data=data(n)); n += 1
            if 0 < before < DEPTH:
                assert env.model.count == before, "r+w must leave count unchanged"
    while not env.model.empty:
        await env.cycle(rd_en=1)
    await env.finish("simul_rw", "simul_rw_at_full", "simul_rw_at_empty")


@cocotb.test()
async def test_pointer_wrap(dut):
    """Push ~5*DEPTH entries through at several occupancy offsets so wr_ptr
    and rd_ptr wrap many times, at different distances apart."""
    env = FifoEnv(dut)
    await env.start()
    n = 0
    for offset in (1, DEPTH // 2, DEPTH - 1):
        for _ in range(offset):                         # set the gap
            await env.cycle(wr_en=1, wr_data=data(n)); n += 1
        for _ in range(DEPTH + 3):                      # stream past DEPTH
            await env.cycle(wr_en=1, rd_en=1, wr_data=data(n)); n += 1
        while not env.model.empty:
            await env.cycle(rd_en=1)
    for i in range(DEPTH):                              # fill after many wraps
        await env.cycle(wr_en=1, wr_data=data(100 + i))
    while not env.model.empty:
        await env.cycle(rd_en=1)
    await env.finish("wr_ptr_wrap", "rd_ptr_wrap", "full", "empty")


@cocotb.test()
async def test_reset_midstream(dut):
    """Reset with data inside and both enables held high: reset must dominate,
    and the FIFO must work normally afterwards (pointers really cleared)."""
    env = FifoEnv(dut)
    await env.start()
    for i in range(5):
        await env.cycle(wr_en=1, wr_data=data(i))
    for _ in range(2):
        await env.cycle(rd_en=1)                    # rd_ptr != 0 now
    await env.drv.reset(cycles=2, wr_en=1, rd_en=1, wr_data=0xC3)
    for i in range(DEPTH + 2):                          # refill past full
        await env.cycle(wr_en=1, wr_data=data(50 + i))
    while not env.model.empty:
        await env.cycle(rd_en=1)
    await env.finish("reset", "full", "empty", "write_while_full")


@cocotb.test()
async def test_random(dut):
    """Seeded random interleave of wr_en, rd_en, wr_data. Phases bias the mix
    (fill-heavy, drain-heavy, balanced) so the FIFO keeps crossing full and
    empty instead of hovering mid-depth. Reproduce: FIFO_SEED=<n>."""
    seed = int(os.environ.get("FIFO_SEED", "20261011"))
    ncyc = int(os.environ.get("FIFO_NCYC", "800"))
    rng = random.Random(seed)
    dut._log.info(f"test_random: seed={seed} cycles={ncyc}")

    env = FifoEnv(dut)
    await env.start()
    phases = [(0.8, 0.3), (0.3, 0.8), (0.6, 0.6), (0.9, 0.9), (0.5, 0.5)]
    p_wr, p_rd = phases[0]
    for i in range(ncyc):
        if i % 40 == 0:
            p_wr, p_rd = rng.choice(phases)
        await env.cycle(wr_en=rng.random() < p_wr,
                            rd_en=rng.random() < p_rd,
                            wr_data=rng.randrange(1 << WIDTH))
    await env.finish("full", "empty", "write_while_full", "read_while_empty",
                     "simul_rw", "simul_rw_at_full", "simul_rw_at_empty",
                     "wr_ptr_wrap", "rd_ptr_wrap")
