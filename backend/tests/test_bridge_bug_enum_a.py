"""bridge-bug-07 测甲：回退匣状态枚举反了——标记已回退后仍显示待回退。

事故骨签：bridge-bug-07-匣态枚举反
红因：
  1. 入匣 _写入 把枚举反写成“已回退”，正确应为“待回退”；
  2. 标记已回退 UPDATE 又反写成“待回退”，正确应为“已回退”；
  3. 待办计数/筛选随反态读错。
只修回退匣枚举，不碰匣列表排序。
"""
import pytest

from app.db import 连接


async def _login(client):
    res = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert res.status == 200


async def _手工锁定(client, 哈希, 金额=10.0):
    r = await client.post("/api/locks/manual", json={
        "走廊编号": "CR-ETH-BSC",
        "源交易哈希": 哈希,
        "金额": 金额,
        "锁定高度": 310001,
    })
    assert r.status == 200, await r.text()
    return (await r.json())["编号"]


@pytest.mark.asyncio
async def test_入匣即待回退而不是已回退(app_client):
    client = await app_client()
    try:
        await _login(client)
        锁定编号 = await _手工锁定(client, "0xtesta111111111111111111111111111111")
        r = await client.post("/api/refunds/manual", json={"锁定编号": 锁定编号, "原因": "事故入匣"})
        assert r.status == 200, await r.text()
        条目 = await r.json()
        # 正确匣枚举凭证：新入匣必须是待回退
        assert 条目["状态"] == "待回退", f"入匣枚举反了，实际={条目['状态']}"

        待办 = await (await client.get("/api/refunds?状态=待回退")).json()
        assert any(x["编号"] == 条目["编号"] for x in 待办["列表"])
        概览 = await (await client.get("/api/overview")).json()
        assert 概览["概览"]["回退待办"] >= 1
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_标记已回退后列表不再是待办(app_client):
    client = await app_client()
    try:
        await _login(client)
        锁定编号 = await _手工锁定(client, "0xtesta222222222222222222222222222222")
        r = await client.post("/api/refunds/manual", json={"锁定编号": 锁定编号, "原因": "事故入匣"})
        assert r.status == 200, await r.text()
        条目 = await r.json()
        assert 条目["状态"] == "待回退"

        r = await client.post("/api/refunds/done", json={"编号": 条目["编号"], "备注": "链上回退完成"})
        assert r.status == 200, await r.text()
        更新后 = await r.json()
        # 正确匣态集合：标记动作 待回退 -> 已回退，不得回到待回退
        assert 更新后["状态"] == "已回退", f"标记后枚举仍反，实际={更新后['状态']}"

        待办 = await (await client.get("/api/refunds?状态=待回退")).json()
        assert all(x["编号"] != 条目["编号"] for x in 待办["列表"])
        已办 = await (await client.get("/api/refunds?状态=已回退")).json()
        assert any(x["编号"] == 条目["编号"] for x in 已办["列表"])

        # 已回退不可重复标记
        r2 = await client.post("/api/refunds/done", json={"编号": 条目["编号"]})
        assert r2.status == 400
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_事故夹具四态枚举凭证可读(app_client):
    client = await app_client()
    try:
        await _login(client)
        r = await client.post("/api/locks/fixture", json={
            "走廊编号": "CR-ETH-BSC",
            "夹具名": "事故样例_匣态枚举反.json",
        })
        assert r.status == 200, await r.text()
        数据 = await r.json()
        assert 数据["成功"] == 4  # 夹具四态全量装载

        import json as _json
        from pathlib import Path
        from app.db import 夹具目录
        夹具 = _json.loads((Path(夹具目录) / "事故样例_匣态枚举反.json").read_text(encoding="utf-8"))
        断言集合 = set(夹具["事故"]["正确匣态集合"])
        assert 断言集合 == {"待回退", "已回退", "取消"}
        # 校验层枚举口径与禁匣闸同口径
        from app.services.校验 import 允许回退状态
        assert 允许回退状态 == 断言集合

        # 夹具事故键“标记已回退”：用夹具装载的锁定走真实入匣，必须落待回退
        from app.services import 回退 as 回退服
        from app.services import 锁定 as 锁定服
        锁 = 锁定服.列表("CR-ETH-BSC")[0]
        条目 = 回退服.手工入匣(锁["编号"], "事故夹具键标记已回退")
        assert 条目["状态"] == "待回退", f"夹具事故键仍读反态：{条目['状态']}"
    finally:
        await client.close()
