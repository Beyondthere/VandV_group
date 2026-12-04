"""pyvsc stimulus.

Legality: every (wr, rd, rst) combination is legal for this FIFO. The spec
defines write-while-full (dropped) and read-while-empty (ignored), so the
class does NOT constrain them away; they are corners to stress. The class
only shapes the payload and keeps reset rare. The occupancy- and mode-aware
bias is applied per draw with randomize_with() in FifoGen.next().
"""
import hashlib
import random

import vsc
from tb.env import DEPTH, MASK, WIDTH


@vsc.randobj
class FifoTxn:
    def __init__(self):
        self.wr = vsc.rand_bit_t(1)
        self.rd = vsc.rand_bit_t(1)
        self.rst = vsc.rand_bit_t(1)
        self.data = vsc.rand_bit_t(WIDTH)

    @vsc.constraint
    def rst_rare_c(self):
        vsc.dist(self.rst, [vsc.weight(1, 1), vsc.weight(0, 199)])      # ~0.5%

    @vsc.constraint
    def data_c(self):
        # a few hand-picked corner values, rest uniform. Keeps stuck-bit faults visible.
        vsc.dist(self.data, [vsc.weight(0, 3),
                             vsc.weight(MASK, 3),
                             vsc.weight(vsc.rng(1, MASK - 1), 94)])


MODES = ["balanced", "fill", "drain", "both", "edge"]
BASE = {"balanced": (50, 50), "fill": (90, 15), "drain": (15, 90), "both": (90, 90)}


def _clamp(p):
    return max(5, min(95, p))


class FifoGen:
    """Draws FifoTxn objects. Switches burst mode every few cycles."""

    def __init__(self, seed, phase_len=(8, 40)):
        self.seed = seed
        random.seed(seed)                      # pyvsc draws from python's RNG
        self.rng = random.Random(seed ^ 0x5EED)  # our own mode choices
        self.txn = FifoTxn()
        try:                                   # newer pyvsc: explicit rand state
            self.txn.set_randstate(vsc.RandState.mk_srandom(seed))
        except Exception:
            pass
        self.phase_len = phase_len
        self.mode = "balanced"
        self.target = "full"
        self.left = 0
        self.forced = None
        self.trace = hashlib.sha1()

    def force(self, mode, target="full"):
        """Pin the mode (for corner tests). force(None) returns to random phases."""
        self.forced, self.mode, self.target, self.left = mode, mode, target, 0

    def _probs(self, occ):
        if self.mode != "edge":
            return BASE[self.mode]
        at_edge = occ >= DEPTH - 1 if self.target == "full" else occ <= 1
        if at_edge:
            return (85, 85)          # sit on the boundary and poke it with r+w
        return (85, 35) if self.target == "full" else (35, 85)   # climb / descend to it

    def next(self, occ):
        """occ = scoreboard model occupancy before this draw."""
        if self.forced is None and self.left <= 0:
            self.mode = self.rng.choice(MODES)
            self.target = self.rng.choice(["full", "empty"])
            self.left = self.rng.randint(*self.phase_len)
        self.left -= 1
        p_wr, p_rd = (_clamp(p) for p in self._probs(occ))
        with self.txn.randomize_with() as it:
            vsc.dist(it.wr, [vsc.weight(1, p_wr), vsc.weight(0, 100 - p_wr)])
            vsc.dist(it.rd, [vsc.weight(1, p_rd), vsc.weight(0, 100 - p_rd)])
        out = (int(self.txn.wr), int(self.txn.rd), int(self.txn.data), int(self.txn.rst))
        self.trace.update(repr(out).encode())
        return out

    def trace_hash(self):
        return self.trace.hexdigest()[:12]
