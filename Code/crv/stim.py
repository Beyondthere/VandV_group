"""crv: constrained-random stimulus, functional coverage, seeded regression.

  Section 1  pyvsc transaction + FifoGen (mode-switched, seeded)
  Section 2  coverage model (vplan C1-C10, X1/X2/X4/X5) + summary()
  Section 3  seeded regression runs used by test_fifo.py
Reproduce: SEEDS="1 2 3" N_CYC=400 make   (seed list + trace hash are logged)
"""
import hashlib
import random
import time

import vsc
from cocotb_coverage.coverage import CoverPoint, CoverCross, coverage_db
from tb.env import DEPTH, MASK, WIDTH


# =============================== 1. stimulus ===============================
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


# =============================== 2. coverage ===============================
OCC_BINS = ["0", "1", "mid", "D-1", "D"]
REQ_BINS = ["00", "01", "10", "11"]
ACT_BINS = ["idle", "write_only", "read_only", "both", "wr_dropped",
            "rd_ignored", "wr_dropped_rd_done", "wr_done_rd_ignored"]
WRAP_BINS = ["wr_wrap", "rd_wrap", "both_wrap"]
DATA_BINS = ["zero", "ones", "alt55", "altAA", "onehot", "other"]
TRANS_BINS = ["up", "down", "hold"]
RST_BINS = ["rst_idle", "rst_wr", "rst_rd", "rst_both"]
RUN_BINS = ["1", "2-3", "4-7", "8+"]
PTR_BINS = [str(i) for i in range(DEPTH)]

ALT55 = int("01" * WIDTH, 2) & MASK
ALTAA = int("10" * WIDTH, 2) & MASK

_run = {"wr": 0, "rd": 0}


def occ_label(n):
    if n == 0:
        return "0"
    if n == 1:
        return "1"
    if n == DEPTH:
        return "D"
    if n == DEPTH - 1:
        return "D-1"
    return "mid"


def _run_label(n):
    if n <= 0:
        return "x"
    return "1" if n == 1 else "2-3" if n <= 3 else "4-7" if n <= 7 else "8+"


def _action(o):
    if o["rst"]:
        return "x"
    w, r, pre = o["wr"], o["rd"], o["occ_pre"]
    full, empty = pre == DEPTH, pre == 0
    if w and r:
        return "wr_dropped_rd_done" if full else "wr_done_rd_ignored" if empty else "both"
    if w:
        return "wr_dropped" if full else "write_only"
    if r:
        return "rd_ignored" if empty else "read_only"
    return "idle"


def _wrap(o):
    ww = o["do_wr"] and o["wr_idx"] == DEPTH - 1
    rw = o["do_rd"] and o["rd_idx"] == DEPTH - 1
    return "both_wrap" if ww and rw else "wr_wrap" if ww else "rd_wrap" if rw else "x"


def _data(o):
    if not o["do_wr"]:
        return "x"
    v = o["data"]
    if v == 0:
        return "zero"
    if v == MASK:
        return "ones"
    if v == ALT55:
        return "alt55"
    if v == ALTAA:
        return "altAA"
    if v & (v - 1) == 0:
        return "onehot"
    return "other"


def _trans(o):
    if o["rst"]:
        return "x"
    d = o["count"] - o["occ_pre"]
    return "up" if d > 0 else "down" if d < 0 else "hold"


def _rst_ctx(o):
    if not o["rst"]:
        return "x"
    return {(0, 0): "rst_idle", (1, 0): "rst_wr", (0, 1): "rst_rd", (1, 1): "rst_both"}[(o["wr"], o["rd"])]


# ---- coverpoints -----------------------------------------------------------
# cocotb-coverage: crosses go LAST in the stack (closest to the def).
@CoverPoint("top.C1_occ", xf=lambda o: "x" if o["rst"] else occ_label(o["occ_pre"]), bins=OCC_BINS)
@CoverPoint("top.C2_req", xf=lambda o: "x" if o["rst"] else f"{o['wr']}{o['rd']}", bins=REQ_BINS)
@CoverPoint("top.C3_action", xf=_action, bins=ACT_BINS)
@CoverPoint("top.C4_wrptr", xf=lambda o: "x" if o["rst"] else str(o["wr_idx"]), bins=PTR_BINS)
@CoverPoint("top.C5_rdptr", xf=lambda o: "x" if o["rst"] else str(o["rd_idx"]), bins=PTR_BINS)
@CoverPoint("top.C6_wrap", xf=_wrap, bins=WRAP_BINS)
@CoverPoint("top.C7_data", xf=_data, bins=DATA_BINS)
@CoverPoint("top.C8_trans", xf=_trans, bins=TRANS_BINS)
@CoverPoint("top.C9_rstctx", xf=_rst_ctx, bins=RST_BINS)
@CoverPoint("top.C9_occ_at_rst", xf=lambda o: occ_label(o["occ_pre"]) if o["rst"] else "x", bins=OCC_BINS)
@CoverPoint("top.C10_wrrun", xf=lambda o: _run_label(_run["wr"]), bins=RUN_BINS)
@CoverPoint("top.C10_rdrun", xf=lambda o: _run_label(_run["rd"]), bins=RUN_BINS)
@CoverCross("top.X1_occ_x_req", items=["top.C1_occ", "top.C2_req"])
@CoverCross("top.X2_occ_x_trans", items=["top.C1_occ", "top.C8_trans"],
            ign_bins=[("0", "down"), ("D", "up")])
@CoverCross("top.X4_rst_x_occ", items=["top.C9_rstctx", "top.C9_occ_at_rst"])
@CoverCross("top.X5_wrptr_x_rdptr", items=["top.C4_wrptr", "top.C5_rdptr"])
def _sample(o):
    pass


def sample(o):
    # run-length state must be updated before sampling
    _run["wr"] = _run["wr"] + 1 if (o["wr"] and not o["rst"]) else 0
    _run["rd"] = _run["rd"] + 1 if (o["rd"] and not o["rst"]) else 0
    _sample(o)


# ---- reporting -------------------------------------------------------------
NAMES = ["top.C1_occ", "top.C2_req", "top.C3_action", "top.C4_wrptr", "top.C5_rdptr",
         "top.C6_wrap", "top.C7_data", "top.C8_trans", "top.C9_rstctx", "top.C9_occ_at_rst",
         "top.C10_wrrun", "top.C10_rdrun",
         "top.X1_occ_x_req", "top.X2_occ_x_trans", "top.X4_rst_x_occ", "top.X5_wrptr_x_rdptr"]


def holes(name):
    return [b for b, h in coverage_db[name].detailed_coverage.items() if h == 0]


def summary(log=print, yaml_path="coverage.yml"):
    """Print per-item coverage, list the holes, return overall percent."""
    hit = tot = 0
    for n in NAMES:
        it = coverage_db[n]
        hit += it.coverage
        tot += it.size
        log(f"{n:24s} {it.coverage:4d}/{it.size:<4d} {it.cover_percentage:6.1f}%")
        h = holes(n)
        if h:
            log(f"    holes: {h}")
    pct = 100.0 * hit / tot if tot else 0.0
    log(f"TOTAL {hit}/{tot} bins = {pct:.1f}%")
    try:
        coverage_db.export_to_yaml(filename=yaml_path)
    except Exception as e:  # reporting must never fail the run
        log(f"(yaml export skipped: {e})")
    return pct


# =============================== 3. regression =============================
async def run_seeds(env, seeds, n_cyc, log):
    for seed in seeds:
        gen = FifoGen(seed)
        t0 = time.time()
        await env.step(rst=1)                    # clean start per seed
        for _ in range(n_cyc):
            wr, rd, data, rst = gen.next(env.occ)
            await env.step(wr=wr, rd=rd, data=data, rst=rst)
        await env.drain()
        log(f"seed={seed} cycles={n_cyc} trace_hash={gen.trace_hash()} "
            f"wall={time.time() - t0:.1f}s")


async def run_corner_modes(env, seed, n_each, log):
    gen = FifoGen(seed)
    for target in ("full", "empty"):
        gen.force("edge", target)
        for _ in range(n_each):
            wr, rd, data, rst = gen.next(env.occ)
            await env.step(wr=wr, rd=rd, data=data, rst=rst)
    gen.force(None)
    hits = coverage_db["top.X1_occ_x_req"].detailed_coverage
    for b in (("D", "11"), ("0", "11"), ("D", "10"), ("0", "01")):
        assert hits.get(b, 0) > 0, f"corner {b} not hit in {2 * n_each} edge-mode draws"
    log(f"corner modes ok, trace_hash={gen.trace_hash()}")
