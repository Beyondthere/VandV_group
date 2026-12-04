"""Functional coverage model (vplan section 3).

sample(obs) is subscribed to the Monitor. Coverpoints return "x" for samples
that should not count (e.g. reset cycles in C1); "x" is not a bin, so no hit.
"""
from cocotb_coverage.coverage import CoverPoint, CoverCross, coverage_db
from tb.env import DEPTH, MASK, WIDTH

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
