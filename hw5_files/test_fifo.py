"""HW5 -- constrained-random (pyvsc) testbench for the FWFT FIFO.

The HW4 layered testbench, with the directed sequences replaced by ONE
constrained-random transaction and a seeded regression:

   random.seed(SEED)                       (once -- pyvsc draws from `random`)
        |
        v
   FifoTxn.randomize()  <-- count, mode    (non-random inputs, fed each cycle)
        |  @vsc.constraint: legality + occupancy-biased shaping
        v
   FifoDriver --pins--> fifo DUT --pins--> FifoMonitor --> FifoScoreboard
   (HW4, unchanged)                        (HW4)            (HW4 + occupancy
                                                             histogram + reach
                                                             self-checks)

Constraint design (see FINDINGS.md for the measurements behind it):
  * Every wr_en/rd_en combination is legal: the RTL drops a write while full
    and ignores a read while empty. So the constraints never forbid a
    combination; they only SHAPE how often each one appears.
  * In the pinned pyvsc (0.9.5.27214109393), `vsc.dist` placed inside
    `vsc.if_then` / `vsc.implies` is applied UNCONDITIONALLY -- the guard is
    ignored (measured: a dist guarded on count==0 still gives P(wr)=0.91 at
    count==5). So the shaping is built the way that is gated correctly:
    an UNCONDITIONAL `vsc.dist` makes two 0..99 "rolls" uniform, then
    `if_then / else_if / else_then` on (mode, occupancy band) turns each roll
    into an enable with a hard relation (roll < P  ->  enable == 1).
  * `mode` adds hysteresis so occupancy PARKS at the boundaries:
       FILL   -- write-heavy all the way up, and keeps writing AT full
                 (write-while-full, r+w at full)
       DRAIN  -- read-heavy all the way down, and keeps reading AT empty
                 (read-while-empty, r+w at empty)
       STREAM -- both enables mid-range (frequent simultaneous r+w); writes
                 pushed near-empty, reads pushed near-full
    Pure occupancy feedback without a mode is a restoring force toward the
    middle: the FIFO would rarely sit at full or empty.
  * Mid-stream resets (with random enables held) are part of the legal input
    space too, so the walk also resets at random occupancies.

Run:        just test fifo_crv icarus
Score:      just mutate fifo_crv
Reproduce:  CRV_SEED=<n> just test fifo_crv icarus     (same seed -> same trace
            digest -> same failing cycle)
Longer:     CRV_NCYC=<n>
"""
import hashlib
import os
import random
from dataclasses import dataclass
from typing import Optional

import cocotb
import vsc
from cocotb.clock import Clock
from cocotb.triggers import Event, FallingEdge, RisingEdge, Timer
from models.fifo_model import FifoModel

WIDTH = 8
DEPTH = 8
MASK = (1 << WIDTH) - 1
CLK_NS = 10

SEED = int(os.environ.get("CRV_SEED", "20261101"))
NCYC = int(os.environ.get("CRV_NCYC", "2500"))

# --- stimulus shaping table ---------------------------------------------------
FILL, DRAIN, STREAM = 0, 1, 2
MODE_NAMES = {FILL: "FILL", DRAIN: "DRAIN", STREAM: "STREAM"}

# Occupancy bands, tested in order by an if_then / else_if / else_then chain.
#   EMPTY: count == 0 | LOW: 1..2 | MID: 3..5 | HIGH: 6..7 | FULL: count == 8
BAND_NAMES = ("EMPTY", "LOW", "MID", "HIGH", "FULL")

# (P(wr_en) %, P(rd_en) %) for each mode x band.
# FILL keeps writing AT full (write-while-full) and DRAIN keeps reading AT
# empty (read-while-empty), so occupancy parks at the boundaries.
SHAPE = {
    #         EMPTY     LOW       MID       HIGH      FULL
    FILL:   ((90, 20), (90, 10), (90, 10), (90, 10), (80, 15)),
    DRAIN:  ((15, 80), (10, 90), (10, 90), (10, 90), (20, 90)),
    STREAM: ((60, 60), (85, 60), (80, 80), (60, 85), (60, 60)),
}


# =============================================================================
# The constrained-random transaction
# =============================================================================
@vsc.randobj
class FifoTxn:
    def __init__(self, width=WIDTH, depth=DEPTH):
        # random stimulus
        self.wr_en = vsc.rand_bit_t(1)
        self.rd_en = vsc.rand_bit_t(1)
        self.wr_data = vsc.rand_bit_t(width)
        # helper draws: one uniform 0..99 "roll" per enable, and the
        # percentage thresholds the shaping table selects for this state
        self.roll_wr = vsc.rand_uint8_t()
        self.roll_rd = vsc.rand_uint8_t()
        self.p_wr = vsc.rand_uint8_t()
        self.p_rd = vsc.rand_uint8_t()
        # NON-random inputs, fed by the sequence before every randomize()
        self.count = vsc.uint32_t(0)          # current FIFO occupancy
        self.mode = vsc.uint8_t(FILL)         # FILL / DRAIN / STREAM
        self.depth = depth

    @vsc.constraint
    def c_legal(self):
        # The inputs we were fed must describe a real FIFO state. These are
        # non-random, so a violation is a SolveFailure -- an environment bug
        # caught loudly instead of silently generating from a bogus state.
        self.count <= self.depth
        self.mode <= STREAM
        # (No constraint on wr_en/rd_en: all four combinations are legal.)

    @vsc.constraint
    def c_rolls(self):
        # Unconditional dist -- this pyvsc honors dist only at top level.
        vsc.dist(self.roll_wr, [vsc.weight(vsc.rng(0, 99), 1)])
        vsc.dist(self.roll_rd, [vsc.weight(vsc.rng(0, 99), 1)])
        vsc.solve_order([self.roll_wr, self.roll_rd, self.p_wr, self.p_rd],
                        [self.wr_en, self.rd_en])

    @vsc.constraint
    def c_data(self):
        # Bias data toward bit-pattern corners; most values still uniform.
        vsc.dist(self.wr_data, [
            vsc.weight(0x00, 4), vsc.weight(0xFF, 4),
            vsc.weight(0x55, 3), vsc.weight(0xAA, 3),
            vsc.weight(0x01, 2), vsc.weight(0x80, 2),
            vsc.weight(vsc.rng(0, MASK), 82)])

    @vsc.constraint
    def c_shape(self):
        # Occupancy-biased thresholds: if_then on mode, then an
        # if_then / else_if / else_then chain over the occupancy bands.
        for mode, row in SHAPE.items():
            with vsc.if_then(self.mode == mode):
                # Conditions are built lazily: pyvsc keeps expressions on a
                # stack, so each one must be created right where it is used.
                conds = (lambda: self.count == 0,
                         lambda: self.count <= 2,
                         lambda: self.count <= 5,
                         lambda: self.count < self.depth)
                for band, (p_wr, p_rd) in enumerate(row):
                    if band == 0:
                        ctx = vsc.if_then(conds[0]())
                    elif band < len(conds):
                        ctx = vsc.else_if(conds[band]())
                    else:
                        ctx = vsc.else_then
                    with ctx:
                        self.p_wr == p_wr
                        self.p_rd == p_rd

    @vsc.constraint
    def c_enables(self):
        # roll < P  ->  enable. With roll uniform on 0..99, P(enable) = P/100.
        with vsc.if_then(self.roll_wr < self.p_wr):
            self.wr_en == 1
        with vsc.else_then:
            self.wr_en == 0
        with vsc.if_then(self.roll_rd < self.p_rd):
            self.rd_en == 1
        with vsc.else_then:
            self.rd_en == 0


# =============================================================================
# Driver / monitor / scoreboard -- carried over from HW4
# =============================================================================
@dataclass
class PinTxn:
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


class FifoDriver:
    """Transactions -> pins. No checking, no model. Unchanged from HW4."""

    def __init__(self, dut):
        self.dut = dut
        dut.wr_en.value = 0
        dut.rd_en.value = 0
        dut.wr_data.value = 0
        dut.rst_n.value = 0

    async def cycle(self, wr_en=0, rd_en=0, wr_data=0):
        await FallingEdge(self.dut.clk)
        self.dut.wr_en.value = int(bool(wr_en))
        self.dut.rd_en.value = int(bool(rd_en))
        self.dut.wr_data.value = wr_data & MASK
        await RisingEdge(self.dut.clk)

    async def reset(self, cycles=2, wr_en=0, rd_en=0, wr_data=0):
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


class FifoMonitor:
    """Pins -> transactions. Passive; samples every rising edge. From HW4."""

    def __init__(self, dut, callback):
        self.dut = dut
        self.callback = callback

    def start(self):
        return cocotb.start_soon(self._run())

    async def _run(self):
        while True:
            await RisingEdge(self.dut.clk)
            txn = PinTxn(wr_en=int(self.dut.wr_en.value),
                         rd_en=int(self.dut.rd_en.value),
                         wr_data=int(self.dut.wr_data.value),
                         rst_n=int(self.dut.rst_n.value))
            await Timer(1, units="ns")
            rd = self.dut.rd_data.value
            obs = FifoObs(count=int(self.dut.count.value),
                          full=int(self.dut.full.value),
                          empty=int(self.dut.empty.value),
                          rd_data=int(rd) if rd.is_resolvable else None)
            self.callback(txn, obs)


class FifoScoreboard:
    """FifoModel is the oracle; judges every cycle. HW4 scoreboard plus an
    occupancy histogram, boundary-episode counts and a trace digest."""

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
        self.occupancy = [0] * (depth + 1)   # cycles spent at each count
        self.fills = 0                       # episodes that reached full
        self.drains = 0                      # episodes that reached empty
        self._writes = 0
        self._reads = 0
        self._digest = hashlib.sha1()
        self.judged = Event("judged")

    def on_cycle(self, txn: PinTxn, obs: FifoObs):
        m = self.model
        was_full, was_empty = m.full, m.empty
        self._digest.update(bytes((txn.wr_en, txn.rd_en, txn.wr_data, txn.rst_n)))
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
            self.fills += not was_full
        if m.empty:
            self.hits["empty"] += 1
            self.drains += not was_empty
        self.occupancy[m.count] += 1

        self.cycles += 1
        want = {"count": m.count, "full": int(m.full), "empty": int(m.empty)}
        got = {"count": obs.count, "full": obs.full, "empty": obs.empty}
        if not m.empty:
            want["rd_data"] = m.head
            got["rd_data"] = obs.rd_data
            self.head_checks += 1
        bad = [k for k in want if got[k] != want[k]]
        if bad:
            msg = (f"seed {SEED} cycle {self.cycles} "
                   f"@{cocotb.utils.get_sim_time('ns'):.0f}ns {txn}: mismatch on "
                   f"{bad}: got {got}, want {want}")
            self.errors.append(msg)
            self.log.error(msg)
        self.judged.set()

    def _cover(self, txn):
        m = self.model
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

    @property
    def digest(self):
        return self._digest.hexdigest()[:16]

    def histogram(self):
        total = max(1, sum(self.occupancy))
        lines = []
        for c, n in enumerate(self.occupancy):
            lines.append(f"  count={c}: {n:5d} ({100 * n / total:5.1f}%) "
                         + "#" * round(60 * n / total))
        return "\n".join(lines)

    def report(self):
        return (f"{self.cycles} cycles checked, {self.head_checks} head checks, "
                f"{self.fills} fills to full, {self.drains} drains to empty; "
                "corners hit: " + ", ".join(f"{k}={v}" for k, v in self.hits.items()))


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
        return self.sb.model

    async def cycle(self, wr_en=0, rd_en=0, wr_data=0):
        await self.drv.cycle(wr_en, rd_en, wr_data)
        self.sb.judged.clear()               # see HW4: clear AFTER the edge
        await self.sb.judged.wait()


# =============================================================================
# The seeded regression
# =============================================================================
class ModeSchedule:
    """Picks FILL / DRAIN / STREAM phases. Phase ends are random (seeded):
    usually FILL runs to full and DRAIN to empty, then dwells there for a few
    cycles; sometimes they turn around at a random occupancy instead, so
    every level is a turning point. All draws come from the seeded `random`."""

    def __init__(self, depth=DEPTH):
        self.depth = depth
        self.mode = STREAM
        self._next(STREAM)

    def _next(self, prev):
        if prev == FILL:
            self.mode = DRAIN if random.random() < 0.75 else STREAM
        elif prev == DRAIN:
            self.mode = STREAM if random.random() < 0.5 else FILL
        else:
            self.mode = FILL if random.random() < 0.5 else DRAIN
        boundary = random.random() < 0.85
        if self.mode == FILL:
            self.target = self.depth if boundary else random.randint(1, self.depth - 1)
        elif self.mode == DRAIN:
            self.target = 0 if boundary else random.randint(1, self.depth - 1)
        self.dwell = random.randint(6, 16)   # cycles to park at the target
        self.left = random.randint(10, 24)   # STREAM length; also a timeout
        self.at_target = 0

    def advance(self, count):
        """Called once per cycle with the post-edge occupancy. Returns True if
        the phase just ended (a reset may be inserted at phase boundaries)."""
        self.left -= 1
        if self.mode == FILL:
            self.at_target += count >= self.target
        elif self.mode == DRAIN:
            self.at_target += count <= self.target
        done = (self.left <= 0 and self.mode == STREAM) or \
               (self.mode != STREAM and (self.at_target >= self.dwell or self.left < -60))
        if done:
            self._next(self.mode)
        return done


@cocotb.test()
async def test_crv(dut):
    """Seeded constrained-random regression: NCYC cycles, scoreboard every
    cycle, then stimulus self-checks that the walk reached every corner."""
    random.seed(SEED)                        # ONCE -- pyvsc draws from `random`
    dut._log.info(f"test_crv: seed={SEED} cycles={NCYC} "
                  f"(reproduce: CRV_SEED={SEED} CRV_NCYC={NCYC})")

    env = FifoEnv(dut)
    await env.start()
    txn = FifoTxn()
    sched = ModeSchedule()
    mode_cycles = dict.fromkeys(MODE_NAMES.values(), 0)

    for _ in range(NCYC):
        txn.count = env.model.count          # feed occupancy BEFORE randomize()
        txn.mode = sched.mode
        txn.randomize()
        mode_cycles[MODE_NAMES[sched.mode]] += 1
        await env.cycle(int(txn.wr_en), int(txn.rd_en), int(txn.wr_data))
        if sched.advance(env.model.count) and random.random() < 0.08:
            # Reset is legal stimulus too: hold random enables through it.
            await env.drv.reset(cycles=1, wr_en=random.getrandbits(1),
                                rd_en=random.getrandbits(1),
                                wr_data=random.getrandbits(WIDTH))
    await env.drv.idle(2)

    sb = env.sb
    dut._log.info(sb.report())
    dut._log.info(f"cycles per mode: {mode_cycles}")
    dut._log.info("occupancy histogram (post-edge count):\n" + sb.histogram())
    dut._log.info(f"trace digest (seed {SEED}, {NCYC} cycles): {sb.digest}")

    # 1. correctness -- the scoreboard's verdict
    assert not sb.errors, (f"{len(sb.errors)} scoreboard mismatch(es) "
                           f"[reproduce: CRV_SEED={SEED}]; first: {sb.errors[0]}")

    # 2. stimulus self-checks -- did the random walk actually GET there?
    missing = [c for c in ("full", "empty", "write_while_full", "read_while_empty",
                           "simul_rw", "simul_rw_at_full", "simul_rw_at_empty",
                           "wr_ptr_wrap", "rd_ptr_wrap")
               if not sb.hits[c]]
    assert not missing, f"seed {SEED}: stimulus never reached {missing}"
    unvisited = [c for c, n in enumerate(sb.occupancy) if n == 0]
    assert not unvisited, f"seed {SEED}: occupancy never visited: {unvisited}"
    assert sb.fills >= 20 and sb.drains >= 20, \
        f"seed {SEED}: only {sb.fills} fills / {sb.drains} drains -- shaping too weak"
