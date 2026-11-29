#!/usr/bin/env python3
"""bridge-bug-07 匣态枚举反——修后并发联面脚本。

链路点亮：锁定装载 -> 证明核验 -> 铸入账 -> 回退匣（含桥规开关）-> 双边贯验，
随后对同一匣并发双请求“标记已回退”，验证：
  1. 恰一成一拒，终态恒为“已回退”（不互盖、不反态）；
  2. 禁匣闸按态拦截（待回退/已回退拦，取消/无匣放）；
  3. enumflip 切流账册面板讲真话，归档影子分册可旁路单独查，两轨不串。

用法：python scripts/run_bridge_bug_07_concurrency.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def _打印(步: str, 数据=None) -> None:
    print(f"[{步}] " + (json.dumps(数据, ensure_ascii=False) if 数据 is not None else ""))


async def 主流程() -> None:
    # 独立临时库，避免污染开发库
    临时 = Path(tempfile.mkdtemp(prefix="bridge-bug07-"))
    os.environ["数据目录"] = str(临时 / "data")
    os.environ["夹具目录"] = str(ROOT / "fixtures")

    import app.db as db
    db.数据目录 = 临时 / "data"
    db.库路径 = db.数据目录 / "桥索.db"

    from aiohttp.test_utils import TestClient, TestServer
    from app.main import 创建应用

    client = TestClient(TestServer(创建应用()))
    await client.start_server()
    try:
        # ---- 点亮 1：登录 ----
        r = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
        assert r.status == 200
        _打印("登录", {"status": r.status})

        # ---- 点亮 2：锁定装载（手工 + 事故夹具）----
        r = await client.post("/api/locks/manual", json={
            "走廊编号": "CR-ETH-BSC",
            "源交易哈希": "0xconc011111111111111111111111111111",
            "金额": 18.0, "锁定高度": 410001,
        })
        assert r.status == 200, await r.text()
        锁甲 = (await r.json())["编号"]
        r = await client.post("/api/locks/fixture", json={
            "走廊编号": "CR-ETH-BSC", "夹具名": "事故样例_匣态枚举反.json",
        })
        assert r.status == 200, await r.text()
        _打印("锁定装载", {"手工": 锁甲, "夹具": await r.json()})

        # ---- 点亮 3：证明核验 ----
        r = await client.post("/api/proofs/verify", json={
            "锁定编号": 锁甲,
            "默克尔根": "0xconcroota111111111111111111111111111",
            "见证摘要": "witness-conc-abcdefghijklmnopqrstuvwxyz0123456789",
            "通过": True,
        })
        assert r.status == 200, await r.text()
        _打印("证明核验", {"编号": (await r.json())["编号"]})

        # ---- 点亮 4：桥规（确认禁铸相关规则开）----
        规则 = await (await client.get("/api/rules")).json()
        assert any(x["键"] == "铸入须先证明" and x["值"] == "开" for x in 规则["列表"])
        _打印("桥规", {"条数": len(规则["列表"])})

        # ---- 点亮 5：铸入账（无匣可铸，先铸一笔）----
        r = await client.post("/api/mints", json={
            "锁定编号": 锁甲,
            "目标交易哈希": "0xconcmint11111111111111111111111111",
            "金额": 18.0,
        })
        assert r.status == 200, await r.text()
        _打印("铸入账", {"编号": (await r.json())["编号"], "状态": "已铸入"})

        # 再造一条已证锁定用于入匣
        r = await client.post("/api/locks/manual", json={
            "走廊编号": "CR-ETH-BSC",
            "源交易哈希": "0xconc022222222222222222222222222222",
            "金额": 25.0, "锁定高度": 410002,
        })
        assert r.status == 200, await r.text()
        锁乙 = (await r.json())["编号"]
        await client.post("/api/proofs/verify", json={
            "锁定编号": 锁乙,
            "默克尔根": "0xconcroota222222222222222222222222222",
            "见证摘要": "witness-conc2-abcdefghijklmnopqrstuvwxyz0123456789",
            "通过": True,
        })

        # ---- 点亮 6：回退匣入匣（规范态必须是待回退）----
        r = await client.post("/api/refunds/manual", json={"锁定编号": 锁乙, "原因": "联面并发"})
        assert r.status == 200, await r.text()
        匣 = await r.json()
        assert 匣["状态"] == "待回退", f"入匣反态：{匣['状态']}"
        _打印("回退匣入匣", {"编号": 匣["编号"], "状态": 匣["状态"]})

        # 禁匣闸：再造已证锁定，直接置匣态（锁定保持已证），精确打到匣态闸而非前置状态机
        import uuid as _uuid
        from app.db import 连接 as _连接

        async def _已证锁(哈希: str, 金额: float) -> str:
            rr = await client.post("/api/locks/manual", json={
                "走廊编号": "CR-ETH-BSC", "源交易哈希": 哈希,
                "金额": 金额, "锁定高度": 420000,
            })
            assert rr.status == 200, await rr.text()
            号 = (await rr.json())["编号"]
            rr = await client.post("/api/proofs/verify", json={
                "锁定编号": 号,
                "默克尔根": "0x" + _uuid.uuid4().hex,
                "见证摘要": "witness-gate-abcdefghijklmnopqrstuvwxyz0123456789",
                "通过": True,
            })
            assert rr.status == 200, await rr.text()
            return 号

        def _置匣态(锁号: str, 金额: float, 态: str) -> None:
            conn = _连接()
            try:
                conn.execute(
                    "INSERT INTO 回退匣(编号,锁定编号,原因,金额,状态,入匣于,备注) VALUES (?,?,?,?,?,?,?)",
                    ("RF-G" + _uuid.uuid4().hex[:8].upper(), 锁号, "闸测", 金额, 态, "2026-11-29 11:00:00", ""),
                )
                conn.commit()
            finally:
                conn.close()

        闸拦 = await _已证锁("0xgate011111111111111111111111111111", 9.0)
        闸放 = await _已证锁("0xgate022222222222222222222222222222", 8.0)
        _置匣态(闸拦, 9.0, "待回退")
        _置匣态(闸放, 8.0, "取消")
        r拦 = await client.post("/api/mints", json={
            "锁定编号": 闸拦, "目标交易哈希": "0xgatemint1111111111111111111111111", "金额": 9.0,
        })
        错文 = (await r拦.json())["错误"]
        assert r拦.status == 400 and "回退匣态" in 错文, f"禁匣闸未按态拦：{错文}"
        r放 = await client.post("/api/mints", json={
            "锁定编号": 闸放, "目标交易哈希": "0xgatemint2222222222222222222222222", "金额": 8.0,
        })
        assert r放.status == 200, await r放.text()
        _打印("禁匣闸", {"待回退拦": 错文, "取消放": r放.status})

        # ---- 并发双请求：标记已回退 ----
        并发 = await asyncio.gather(
            client.post("/api/refunds/done", json={"编号": 匣["编号"]}),
            client.post("/api/refunds/done", json={"编号": 匣["编号"]}),
        )
        码 = sorted(x.status for x in 并发)
        assert 码 == [200, 400], f"并发应一成一拒，实际 {码}"
        终态行 = await (await client.get("/api/refunds?状态=已回退")).json()
        assert any(x["编号"] == 匣["编号"] for x in 终态行["列表"])
        _打印("并发双标记", {"响应码": 码, "终态": "已回退"})

        # ---- 开五页：HTML 真翻页可达，详情名单字段齐全（面板可见）----
        五页 = [
            ("/", "总览"),
            ("/p/锁定装载.html", "锁定"),
            ("/p/证明核验.html", "证明"),
            ("/p/铸入账.html", "铸入"),
            ("/p/回退匣.html", "回退"),
        ]
        for 路径, 名 in 五页:
            rp = await client.get(路径)
            assert rp.status == 200, f"{名} 页不可达：{rp.status}"
        名单 = await (await client.get("/api/refunds")).json()
        必有列 = {"编号", "锁定编号", "金额", "原因", "状态", "入匣于"}
        assert 名单["列表"] and 必有列 <= set(名单["列表"][0].keys())
        assert any(x["编号"] == 匣["编号"] and x["状态"] == "已回退" for x in 名单["列表"])
        _打印("开五页与详情名单", {"页数": len(五页), "匣条数": len(名单["列表"]), "列": sorted(必有列)})

        # ---- 点亮 7：双边贯验（影子分册口径，反/正枚举分轨）----
        r = await client.post("/api/reconcile/run", json={"走廊编号": "CR-ETH-BSC"})
        assert r.status == 200, await r.text()
        报告 = await r.json()
        assert 报告["结论"] in ("对齐", "落差")
        _打印("双边贯验", {"编号": 报告["编号"], "结论": 报告["结论"], "差额": 报告["差额"]})

        # ---- 切流账册面板讲真话 ----
        看板 = await (await client.get("/api/enumflip/看板")).json()
        assert 看板["aligned"] is True and 看板["active_read"] == "canonical"
        assert 看板["truth"] != "枚举反了" and 看板["panel_pack_mismatch"] is False
        _打印("切流看板", 看板)

        # ---- 归档旁路单独可查（影子分册，不与活轨串）----
        归档 = await (await client.get("/api/enumflip/归档")).json()
        assert 归档["列表"] and all("enumflip_archive_" in x["键"] for x in 归档["列表"])
        活轨键 = {x["键"] for x in 归档["列表"]}
        assert not any(k.endswith(("_chip", "_truth", "_active")) for k in 活轨键)
        _打印("归档影子分册", {"条数": len(归档["列表"]), "样例": 归档["列表"][:2]})

        # ---- 拒回刷：再打一次动作接口，指纹不回滚 ----
        指纹前 = 看板["cutover_fp"]
        await client.post("/api/enumflip/动作", json={})
        看板2 = await (await client.get("/api/enumflip/看板")).json()
        assert 看板2["cutover_fp"] == 指纹前 and 看板2["aligned"] is True
        _打印("拒回刷", {"指纹保持": 指纹前})

        print("\n全部联面检查通过：枚举值与禁匣闸同口径，对账影子分册分轨。")
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(主流程())
