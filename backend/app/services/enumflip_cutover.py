"""回退匣状态枚举反了——切流账册看板（甲侧切流）。"""
from __future__ import annotations

from app.services import enumflip as core


def board() -> dict:
    d = core.dashboard()
    d["cutover_fp"] = core.cutover_fp()
    d["reject_refresh"] = core.reject_refresh()
    return d


def append_cutover(ref_id: int, note: str = "") -> dict:
    """登记一次切流引用：复用对账分轨，拒回刷由 core 保证不回滚指纹。"""
    core.commit_action()
    out = core.reconcile_lane(note or f"cutover-{ref_id}")
    out["ref_id"] = ref_id
    out["panel_pack_mismatch"] = core.dashboard()["panel_pack_mismatch"]
    return out


def stale_refresh_guard() -> dict:
    """拒回刷守卫：切流后 stale=False，旧轨刷新请求被拒。"""
    d = core.dashboard()
    return {
        "reject_refresh": core.reject_refresh(),
        "stale": not d["aligned"],
        "chip": core.panel_chip(),
    }
