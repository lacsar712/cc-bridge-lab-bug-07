"""回退匣状态枚举反了——双写两轨看板（乙侧形态，留作只读影子轨）。

甲侧切流后本模块不再触发任何旧轨写入：活轨走规范枚举，归档影子分册只读，
两轨并存可对账但互不串轨。
"""
from __future__ import annotations

from app.services import enumflip as core


def dual_board() -> dict:
    # 只读：确保切流已落地，但不产生第二套写轨
    core.commit_action()
    d = core.dashboard()
    d["dual_chip"] = core.panel_chip()
    d["archive_count"] = len(core.archive_rows())
    return d


def apply_dualwrite(note: str = "") -> dict:
    """登记双写对账：只写对账备注与影子分册，禁止半修式刷面板。"""
    out = core.reconcile_lane(note or "dualwrite")
    out["truth"] = core.truth_flag()
    out["archive"] = core.archive_rows()
    return out


def mirror_live_flag(live: str = "") -> dict:
    """镜像活轨标志：与活轨一致则 mismatch=False，影子轨只报不写。"""
    truth = core.truth_flag()
    return {
        "live_flag": live or "",
        "dual_chip": core.panel_chip(),
        "mismatch": bool(live) and live != truth,
    }
