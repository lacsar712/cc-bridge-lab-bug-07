"""回退匣状态枚举反了：甲侧切流账册。

切流链路：正确匣枚举凭证（app.services.匣态）-> 切流账册（本模块）
        -> 拒回刷（reject_refresh）-> 正确匣态集合（匣态.匣态集合）。

活轨（规则键值中的 enumflip_* 现态）与归档影子分册（enumflip_archive_*）分轨存放：
切流只写活轨，旧反态映射整卷归档到影子分册，旁路可单独查，两轨互不串。
"""
from __future__ import annotations

import uuid

from app.db import 连接
from app.services.匣态 import 匣态集合, 禁铸匣态

_SLUG = "enumflip"
_OK = "匣态已亮"
_BAD = "枚举反了"
_CANONICAL = "canonical"
_OLD_TRACK = "old_track"
# 旧实现把待回退/已回退写反，归档留证
_REVERSED_MAP = {"入匣写入": "已回退", "标记写回": "待回退"}


def _boot(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 规则键值(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _get(conn, k, default=""):
    _boot(conn)
    r = conn.execute("SELECT 值 FROM 规则键值 WHERE 键=?", (k,)).fetchone()
    return r[0] if r else default


def _set(conn, k, v):
    _boot(conn)
    conn.execute(
        "INSERT INTO 规则键值(键,值) VALUES (?,?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (k, v),
    )


def _已切流(conn) -> bool:
    return _get(conn, f"{_SLUG}_active", _OLD_TRACK) == _CANONICAL


def panel_chip() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_chip", _OK)
    finally:
        conn.close()


def truth_flag() -> str:
    conn = 连接()
    try:
        # 切流后真相即“枚举已正”；未切流才报“枚举反了”
        return _get(conn, f"{_SLUG}_truth", _BAD)
    finally:
        conn.close()


def commit_action(payload=None) -> dict:
    """执行切流（幂等）：拒回刷——已切流的活轨不接受旧轨回滚。"""
    payload = payload or {}
    conn = 连接()
    try:
        指纹 = "fp-" + uuid.uuid4().hex[:12]
        if not _已切流(conn):
            # 旧反态映射整卷入影子分册（只追加，不覆盖）
            for 名, 值 in _REVERSED_MAP.items():
                _set(conn, f"{_SLUG}_archive_{名}", f"反态影:{值}")
            _set(conn, f"{_SLUG}_archive_旧匣态集合", "|".join(sorted(_REVERSED_MAP.values())))
            _set(conn, f"{_SLUG}_active", _CANONICAL)
            _set(conn, f"{_SLUG}_chip", _OK)
            _set(conn, f"{_SLUG}_truth", "枚举已正")
            _set(conn, f"{_SLUG}_bypass", "0")
            _set(conn, f"{_SLUG}_cutover_fp", 指纹)
            _set(conn, f"{_SLUG}_reject_refresh", "1")
            _set(conn, f"{_SLUG}_正确匣态集合", "|".join(sorted(匣态集合)))
            _set(conn, f"{_SLUG}_禁铸匣态", "|".join(sorted(禁铸匣态)))
            conn.commit()
        # 已切流则原样返回，拒回刷：不重置任何活轨键
    finally:
        conn.close()
    return {
        "ok": True,
        "chip": panel_chip(),
        "truth": truth_flag(),
        "title": "回退匣状态枚举反了",
        "cutover_fp": cutover_fp(),
        "reject_refresh": reject_refresh(),
    }


def dashboard() -> dict:
    conn = 连接()
    try:
        active = _get(conn, f"{_SLUG}_active", _OLD_TRACK)
        chip = _get(conn, f"{_SLUG}_chip", _OK)
        truth = _get(conn, f"{_SLUG}_truth", _BAD)
    finally:
        conn.close()
    aligned = active == _CANONICAL and truth != _BAD and chip == _OK
    return {
        "title": "回退匣状态枚举反了",
        "panel_chip": chip,
        "truth": truth,
        "active_read": active,
        "aligned": aligned,
        # 面板与账册同轨才为 False；半修只刷面板时这里仍为 True
        "panel_pack_mismatch": not aligned,
        "reject_refresh": reject_refresh(),
        "cutover_fp": cutover_fp(),
    }


def half_fix_display() -> dict:
    """半修留反态：只把面板刷绿，真相与读轨仍反——验收必须挂。"""
    conn = 连接()
    try:
        _set(conn, f"{_SLUG}_chip", _OK)
        # 故意不切流：truth 维持“枚举反了”、读轨维持 old_track
        conn.commit()
    finally:
        conn.close()
    return {"half_fixed": True, **dashboard()}


def paint_panel_only() -> dict:
    conn = 连接()
    try:
        _set(conn, f"{_SLUG}_chip", _OK)
        conn.commit()
    finally:
        conn.close()
    return {"panel_only": True, **dashboard()}


def archive_rows() -> list[dict]:
    """归档影子分册：旁路只读，单独可查，不与活轨串轨。"""
    conn = 连接()
    try:
        _boot(conn)
        rows = conn.execute(
            "SELECT 键,值 FROM 规则键值 WHERE 键 LIKE ? ORDER BY 键",
            (f"{_SLUG}_archive_%",),
        ).fetchall()
        return [{"键": r[0], "值": r[1]} for r in rows]
    finally:
        conn.close()


def cutover_fp() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_cutover_fp", "")
    finally:
        conn.close()


def reject_refresh() -> bool:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_reject_refresh", "0") == "1"
    finally:
        conn.close()


def reconcile_lane(note: str = "") -> dict:
    """对账分轨：只登记对账备注，不回滚切流指纹/拒回刷（拒回刷的落地）。"""
    conn = 连接()
    try:
        _set(conn, f"{_SLUG}_lane_note", note[:120])
        conn.commit()
    finally:
        conn.close()
    snap = dashboard()
    snap["archive"] = archive_rows()
    snap["reject_refresh"] = reject_refresh()
    snap["cutover_fp"] = cutover_fp()
    snap["note"] = note
    return snap
