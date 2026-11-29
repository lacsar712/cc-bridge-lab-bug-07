"""bridge-bug-07 测乙：铸入把反态影误标可铸绿——禁匣闸读错态、反态灯粉饰。

事故骨签：bridge-bug-07-匣态枚举反
红因：
  1. 铸入.记账 只查“回退匣有无此行”，不读态：取消态本应放行却被一刀切；
  2. 匣态粉饰 恒返回 可铸灯=绿/误标=可铸绿，待回退/已回退反态影被粉饰；
  3. enumflip 面板写死“匣态已亮”而 truth 写死“枚举反了”，假绿。
禁匣闸与匣枚举同口径：待回退/已回退拦，取消/无匣放。
"""
import uuid

import pytest

from app.db import 连接


async def _login(client):
    res = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert res.status == 200


async def _已证锁定(client, 序号: int, 金额: float = 10.0) -> str:
    哈希 = f"0xtestb{序号:024d}"
    r = await client.post("/api/locks/manual", json={
        "走廊编号": "CR-ETH-BSC",
        "源交易哈希": 哈希,
        "金额": 金额,
        "锁定高度": 320000 + 序号,
    })
    assert r.status == 200, await r.text()
    锁定编号 = (await r.json())["编号"]
    r = await client.post("/api/proofs/verify", json={
        "锁定编号": 锁定编号,
        "默克尔根": f"0xroot{序号:024d}",
        "见证摘要": f"witness-bug07-{序号}-abcdefghijklmnopqrstuvwxyz",
        "通过": True,
    })
    assert r.status == 200, await r.text()
    return 锁定编号


def _置匣态(锁定编号: str, 金额: float, 状态: str) -> str:
    编号 = "RF-T" + uuid.uuid4().hex[:8].upper()
    conn = 连接()
    try:
        conn.execute(
            "INSERT INTO 回退匣(编号, 锁定编号, 原因, 金额, 状态, 入匣于, 备注) "
            "VALUES (?,?,?,?,?,?,?)",
            (编号, 锁定编号, "测乙置态", 金额, 状态, "2026-11-29 10:00:00", ""),
        )
        conn.commit()
    finally:
        conn.close()
    return 编号


async def _铸(client, 锁定编号: str, 序号: int):
    return await client.post("/api/mints", json={
        "锁定编号": 锁定编号,
        "目标交易哈希": f"0xmint{序号:024d}",
        "金额": 10.0,
    })


@pytest.mark.asyncio
async def test_禁匣闸按匣态拦截而非按行存在(app_client):
    client = await app_client()
    try:
        await _login(client)
        待回退锁 = await _已证锁定(client, 1)
        已回退锁 = await _已证锁定(client, 2)
        取消锁 = await _已证锁定(client, 3)
        无匣锁 = await _已证锁定(client, 4)
        _置匣态(待回退锁, 10.0, "待回退")
        _置匣态(已回退锁, 10.0, "已回退")
        _置匣态(取消锁, 10.0, "取消")

        r1 = await _铸(client, 待回退锁, 1)
        assert r1.status == 400, "待回退匣态必须禁铸"
        r2 = await _铸(client, 已回退锁, 2)
        assert r2.status == 400, "已回退匣态必须禁铸"

        r3 = await _铸(client, 取消锁, 3)
        assert r3.status == 200, await r3.text()
        r4 = await _铸(client, 无匣锁, 4)
        assert r4.status == 200, await r4.text()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_反态灯不得把待回退影粉饰成可铸绿(app_client):
    client = await app_client()
    try:
        await _login(client)
        待回退锁 = await _已证锁定(client, 5)
        取消锁 = await _已证锁定(client, 6)
        无匣锁 = await _已证锁定(client, 7)
        _置匣态(待回退锁, 10.0, "待回退")
        _置匣态(取消锁, 10.0, "取消")

        from app.services import 铸入 as 铸入服
        红 = 铸入服.匣态粉饰(待回退锁)
        assert 红["可铸灯"] == "红", f"反态影被粉饰：{红}"
        assert 红["可铸"] is False
        assert 红.get("误标") != "可铸绿", "不得保留误标可铸绿"

        绿取消 = 铸入服.匣态粉饰(取消锁)
        assert 绿取消["可铸灯"] == "绿" and 绿取消["可铸"] is True
        绿无匣 = 铸入服.匣态粉饰(无匣锁)
        assert 绿无匣["可铸灯"] == "绿" and 绿无匣["匣态"] is None
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_面板讲真话且归档影子分册可单独查(app_client):
    client = await app_client()
    try:
        await _login(client)
        r = await client.get("/api/enumflip/看板")
        assert r.status == 200, await r.text()
        看板 = await r.json()
        # 修口钉死后：面板与真相同轨，不得再写死假绿/反态
        assert 看板["aligned"] is True, f"面板仍与真相错位：{看板}"
        assert 看板["truth"] != "枚举反了"
        assert 看板["panel_pack_mismatch"] is False
        assert 看板["active_read"] == "canonical"

        # 归档影子分册：旁路可单独查询，与活轨互不串轨
        r2 = await client.get("/api/enumflip/归档")
        assert r2.status == 200, await r2.text()
        归档 = await r2.json()
        assert isinstance(归档["列表"], list)
        assert all("enumflip_archive_" in row["键"] for row in 归档["列表"])
    finally:
        await client.close()
