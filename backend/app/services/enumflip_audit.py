"""回退匣状态枚举反了审计汇总。"""
from __future__ import annotations

from app.services import enumflip as core
from app.services import enumflip_cutover as cut
from app.services import enumflip_dualwrite as dual


def audit_summary() -> dict:
    # 半修快照只用于演示“半修留反态验收挂”，做完即还原切流态，不污染活轨
    core.commit_action()
    half = core.half_fix_display()
    core.commit_action()
    return {
        "core": core.dashboard(),
        "cutover": cut.board(),
        "dual": dual.dual_board(),
        "half": half,
    }
