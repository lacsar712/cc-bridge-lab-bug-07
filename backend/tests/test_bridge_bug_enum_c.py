"""bridge-bug-07 测丙：争用——双标记互盖反枚举。

事故骨签：bridge-bug-07-匣态枚举反
红因：
  标记已回退 用非条件 UPDATE 且把态反写为“待回退”，并发双标记会互相覆盖，
  终态可能回到待回退（反态），或两笔都报“只有待回退可标记”。
正确口径：条件更新 WHERE 状态='待回退'，恰一笔成功、另一笔拒，终态恒为已回退。
"""
import threading
import uuid

import pytest

from app.db import 连接


async def _login(client):
    res = await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
    assert res.status == 200


def _seed_待回退匣(金额: float = 10.0) -> tuple[str, str]:
    """直接造一条规范态“待回退”匣行（绕过当前入匣反写，专测标记竞态）。"""
    锁号 = "LK-C" + uuid.uuid4().hex[:8].upper()
    匣号 = "RF-C" + uuid.uuid4().hex[:8].upper()
    conn = 连接()
    try:
        conn.execute(
            "INSERT INTO 走廊(编号,名称,源链,目标链,资产符号,超时小时,状态,备注) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(编号) DO NOTHING",
            ("CR-CUT", "竞态走廊", "S", "T", "USDC", 24, "启用", ""),
        )
        conn.execute(
            "INSERT INTO 锁定收据(编号,走廊编号,批次号,源交易哈希,金额,资产符号,锁定高度,状态,装载于,备注) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (锁号, "CR-CUT", "BAT-C", "0x" + uuid.uuid4().hex * 2, 金额, "USDC", 330001,
             "超时回退", "2026-11-28 10:00:00", "测丙"),
        )
        conn.execute(
            "INSERT INTO 回退匣(编号,锁定编号,原因,金额,状态,入匣于,备注) VALUES (?,?,?,?,?,?,?)",
            (匣号, 锁号, "测丙竞态", 金额, "待回退", "2026-11-29 09:00:00", ""),
        )
        conn.commit()
    finally:
        conn.close()
    return 锁号, 匣号


@pytest.mark.asyncio
async def test_并发双标记恰一成一拒且终态已回退(app_client):
    # 调用 fixture 以落实 monkeypatch 的临时库路径（不启动 HTTP 服务）
    await app_client()

    from app.services import 回退 as 回退服
    结果: list[dict] = []
    for _ in range(5):  # 多轮压竞态
        _, 匣号 = _seed_待回退匣()
        barrier = threading.Barrier(2)

        def worker():
            try:
                barrier.wait(timeout=10)
                out = 回退服.标记已回退(匣号, "并发标记")
                结果.append({"ok": True, "状态": out["状态"]})
            except ValueError as exc:
                结果.append({"ok": False, "错": str(exc)})

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start(); t2.start()
        t1.join(timeout=15); t2.join(timeout=15)

        conn = 连接()
        try:
            终态 = conn.execute("SELECT 状态 FROM 回退匣 WHERE 编号=?", (匣号,)).fetchone()[0]
        finally:
            conn.close()
        成功 = [r for r in 结果[-2:] if r["ok"]]
        失败 = [r for r in 结果[-2:] if not r["ok"]]
        assert len(成功) == 1, f"应恰一笔标记成功，实际成功={成功}"
        assert len(失败) == 1, f"应恰一笔被拒，实际={失败}"
        assert 终态 == "已回退", f"双标记互盖导致反态，终态={终态}"
        assert 成功[0]["状态"] == "已回退"


@pytest.mark.asyncio
async def test_HTTP并发双请求不串反态(app_client):
    client = await app_client()
    try:
        await _login(client)
        r = await client.post("/api/locks/manual", json={
            "走廊编号": "CR-ETH-BSC",
            "源交易哈希": "0xtestc" + uuid.uuid4().hex,
            "金额": 12.0,
            "锁定高度": 340001,
        })
        assert r.status == 200, await r.text()
        锁定编号 = (await r.json())["编号"]
        r = await client.post("/api/refunds/manual", json={"锁定编号": 锁定编号, "原因": "测丙并发"})
        assert r.status == 200, await r.text()
        匣号 = (await r.json())["编号"]
        # 入匣规范态
        assert (await r.json())["状态"] == "待回退"

        import asyncio
        响应 = await asyncio.gather(
            client.post("/api/refunds/done", json={"编号": 匣号}),
            client.post("/api/refunds/done", json={"编号": 匣号}),
        )
        码 = sorted(x.status for x in 响应)
        assert 码 == [200, 400], f"并发双请求应一成一拒，实际={码}"

        详情 = await (await client.get("/api/refunds?状态=已回退")).json()
        assert any(x["编号"] == 匣号 and x["状态"] == "已回退" for x in 详情["列表"])
        待办 = await (await client.get("/api/refunds?状态=待回退")).json()
        assert all(x["编号"] != 匣号 for x in 待办["列表"])
        # 待办计数不得再含本匣（不依赖种子基数，只看本匣落位）
        全量 = await (await client.get("/api/refunds")).json()
        本匣 = next(x for x in 全量["列表"] if x["编号"] == 匣号)
        assert 本匣["状态"] == "已回退"
    finally:
        await client.close()
