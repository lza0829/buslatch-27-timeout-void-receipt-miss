"""租约超时作废 —— 同票超时臂测试。

分册：
  · 超时同票匣：正例（超时后作废）、续租正例、半截作废拉起。
  · 超时缺口匣：负例（撕证后再读按已拍超时架构收口；缺口伪装不得维持假有效）。
"""
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modules import 总线外设闩, 租约超时作废 as 超时

匣目录 = Path(__file__).resolve().parent / "fixtures"


def 读匣(匣: str, 文件名: str) -> dict:
    return json.loads((匣目录 / 匣 / 文件名).read_text(encoding="utf-8"))


@pytest.fixture()
def 客户端():
    with TestClient(app) as c:
        c.post("/演示/复位")
        yield c


def 开一条(client) -> dict:
    r = client.post("/会话廊/开", json={"外设号": "外设闪存"})
    assert r.status_code == 200, r.text
    return r.json()


def 往后(秒: int = 31) -> str:
    return 超时.格式化(超时.解析时刻(总线外设闩.现在()) + super_delta(秒))


def super_delta(秒: int):
    from datetime import timedelta
    return timedelta(seconds=秒)




def test_匣_正例_超时后作废(客户端):
    匣 = 读匣("超时同票匣", "正例_超时后作废.json")
    assert 匣["架构"] == "同票超时臂"
    开 = 开一条(客户端)
    租约号, 会话号 = 开["租约号"], 开["会话号"]

    
    from app.db import 连接
    c = 连接()
    try:
        结 = 超时.扫描超时(c, 往后(31))
    finally:
        c.close()
    assert 结["作废数"] == 1
    assert 结["错码"] == "租约超时"

    
    buses = 客户端.get("/总线台").json()
    b = next(x for x in buses if x["总线键"] == "板甲:SPI0")
    assert b["占用态"] == "空闲"
    assert b["持有租约"] == ""

    会话 = 客户端.get("/会话廊").json()
    s = next(x for x in 会话 if x["会话号"] == 会话号)
    assert s["态"] == "关"

    租 = 客户端.get("/租约簿").json()
    t = next(x for x in 租 if x["租约号"] == 租约号)
    assert t["态"] == "作废"

    回 = 客户端.get(f"/作废账/{租约号}")
    assert 回.status_code == 200
    e = 回.json()
    assert e["租约号"] == 租约号
    assert e["根"] == "超时扫描"
    assert e["原占用态"] == "占用"
    assert e["原持有租约"] == 租约号
    assert e["原会话态"] == "开"

    核 = 客户端.get("/超时/核证").json()
    assert 核["核对位"] is True, 核["问题"]
    assert 核["超时态"] == "有超时作废"
    assert 核["超时错码"] == "租约超时"


def test_匣_续租正例_抬世代(客户端):
    匣 = 读匣("超时同票匣", "正例_超时后作废.json")
    assert 匣["续租"]["名"] == "续租正例"
    开 = 开一条(客户端)
    租约号 = 开["租约号"]

    r = 客户端.post("/租约/续租", json={"租约号": 租约号})
    assert r.status_code == 200, r.text
    就 = r.json()
    assert 就["世代"] == 2
    assert 就["旧世代"] == 1
    assert 就["世代"] > 就["旧世代"]
    核 = 客户端.get("/超时/核证").json()
    assert 核["核对位"] is True, 核["问题"]
    assert 核["有效租约数"] >= 1


def test_匣_续租正例_续租推后到期窗(客户端):
    """续租把起点推后：原 30 秒窗口下 40 秒时本应过期，续租后仍在有效窗口内。"""
    开 = 开一条(客户端)
    租约号 = 开["租约号"]
    from app.db import 连接

    
    c = 连接()
    try:
        结 = 超时.续租(c, 租约号, 此刻=往后(20))
    finally:
        c.close()
    assert 结["世代"] == 2

    c = 连接()
    try:
        结 = 超时.扫描超时(c, 往后(40))
    finally:
        c.close()
    assert 结["作废数"] == 0  
    核 = 客户端.get("/超时/核证").json()
    assert 核["核对位"] is True, 核["问题"]

    
    c = 连接()
    try:
        结 = 超时.扫描超时(c, 往后(51))
        ev = 超时.按租约回翻(c, 租约号)
    finally:
        c.close()
    assert 结["作废数"] == 1
    assert ev and ev["世代"] == 2  
    核 = 客户端.get("/超时/核证").json()
    assert 核["核对位"] is True, 核["问题"]




def test_匣_负例_撕证后再读整拒(客户端):
    """撕证后再读：占用不得假有效，作废账断则核证不通过、占用读整拒。"""
    开 = 开一条(客户端)
    租约号 = 开["租约号"]
    from app.db import 连接
    c = 连接()
    try:
        超时.扫描超时(c, 往后(31))
    finally:
        c.close()

    
    c = 连接()
    try:
        c.execute("DELETE FROM 作废账 WHERE 租约号=?", (租约号,))
        c.execute("UPDATE 租约簿 SET 态='有效' WHERE 租约号=?", (租约号,))
        c.execute(
            "UPDATE 租约簿 SET 开时=? WHERE 租约号=?",
            (超时.格式化(超时.解析时刻(总线外设闩.现在()) - super_delta(120)), 租约号),
        )
        c.execute(
            "UPDATE 总线台 SET 占用态='占用', 持有租约=? WHERE 总线键=?",
            (租约号, "板甲:SPI0"),
        )
        c.commit()
    finally:
        c.close()

    读 = 客户端.get("/超时/占用读").json()
    assert 读["整拒"] is True
    核 = 客户端.get("/超时/核证").json()
    assert 核["核对位"] is False

    
    c = 连接()
    try:
        结 = 超时.扫描超时(c, 往后(120))
    finally:
        c.close()
    assert 结["作废数"] == 1
    读2 = 客户端.get("/超时/占用读").json()
    assert 读2["整拒"] is False and 读2["占线绿"] == []
    bus = next(x for x in 客户端.get("/总线台").json() if x["总线键"] == "板甲:SPI0")
    assert bus["占用态"] == "空闲"
    assert 客户端.get(f"/作废账/{租约号}").status_code == 200


def test_匣_负例_缺口伪装不维持假有效(客户端):
    """缺口臂伪装：过期仍占线、不落作废账 → 核证不通过（无证不得维持占用绿）。"""
    开 = 开一条(客户端)
    租约号 = 开["租约号"]
    from app.db import 连接
    c = 连接()
    try:
        
        c.execute(
            "UPDATE 租约簿 SET 开时=? WHERE 租约号=?",
            (超时.格式化(超时.解析时刻(总线外设闩.现在()) - super_delta(120)), 租约号),
        )
        c.commit()
    finally:
        c.close()

    
    台 = 客户端.get("/超时湾").json()
    t = next(x for x in 台["租约"] if x["租约号"] == 租约号)
    assert t["超时灯"] == "将到期"
    assert t["占用态"] == "占用"
    assert t["作废有无"] is False

    
    from app.db import 连接
    c = 连接()
    try:
        结 = 超时.扫描超时(c)
    finally:
        c.close()
    assert 结["作废数"] == 1
    assert 客户端.get("/超时/占用读").json()["占线绿"] == []
    bus = next(x for x in 客户端.get("/总线台").json() if x["总线键"] == "板甲:SPI0")
    assert bus["占用态"] == "空闲"




def test_超时与续租同窗失败闭(客户端):
    开 = 开一条(客户端)
    租约号 = 开["租约号"]
    
    from app.db import 连接
    c = 连接()
    try:
        c.execute(
            "UPDATE 租约簿 SET 开时=? WHERE 租约号=?",
            (超时.格式化(超时.解析时刻(总线外设闩.现在()) - super_delta(120)), 租约号),
        )
        c.commit()
    finally:
        c.close()

    r = 客户端.post("/租约/续租", json={"租约号": 租约号})
    assert r.status_code == 409
    assert "租约超时" in r.text
    
    assert 客户端.get(f"/作废账/{租约号}").status_code == 200
    bus = next(x for x in 客户端.get("/总线台").json() if x["总线键"] == "板甲:SPI0")
    assert bus["占用态"] == "空闲"
    核 = 客户端.get("/超时/核证").json()
    assert 核["核对位"] is True, 核["问题"]


def test_半截作废拉起禁假有效(客户端):
    匣 = 读匣("超时同票匣", "正例_超时后作废.json")
    assert 匣["半截"]["名"] == "半截作废拉起"
    开 = 开一条(客户端)
    租约号, 会话号 = 开["租约号"], 开["会话号"]

    from app.db import 连接
    
    c = 连接()
    try:
        超时.初始化(c)
        c.execute(
            "INSERT INTO 作废账(作废号,租约号,总线键,持有会话,世代,根,开时,到期时,记废时,原占用态,原持有租约,原会话态)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            ("作废-半截", 租约号, "板甲:SPI0", 会话号, 1, "半截", "2026-01-01T00:00:00Z", "2026-01-01T00:00:30Z", 总线外设闩.现在(), "占用", 租约号, "开"),
        )
        c.execute("UPDATE 总线台 SET 占用态='空闲', 持有租约='' WHERE 总线键='板甲:SPI0'")
        c.commit()
    finally:
        c.close()

    修 = None
    c = 连接()
    try:
        修 = 超时.拉起修复(c)
    finally:
        c.close()
    assert 修["核对位"] is True, 修["问题"]
    
    租 = 客户端.get("/租约簿").json()
    t = next(x for x in 租 if x["租约号"] == 租约号)
    assert t["态"] == "作废"
    会话 = 客户端.get("/会话廊").json()
    s = next(x for x in 会话 if x["会话号"] == 会话号)
    assert s["态"] == "关"
    bus = next(x for x in 客户端.get("/总线台").json() if x["总线键"] == "板甲:SPI0")
    assert bus["占用态"] == "空闲"


def test_作废缺证不伪造证据(客户端):
    开 = 一条 = 开一条(客户端)
    租约号 = 开["租约号"]
    from app.db import 连接
    
    c = 连接()
    try:
        c.execute("UPDATE 租约簿 SET 态='作废' WHERE 租约号=?", (租约号,))
        c.commit()
    finally:
        c.close()
    修 = None
    c = 连接()
    try:
        修 = 超时.拉起修复(c)
        账 = 超时.按租约回翻(c, 租约号)
    finally:
        c.close()
    assert 账 is None  
    assert 修["核对位"] is False
    assert any("无作废证据" in p for p in 修["问题"])




def test_毫秒禁止入库冒充作废证():
    for 坏 in (-1, True, False, 1.5, "12", None):
        with pytest.raises(总线外设闩.闩异常):
            超时.口校验(坏)
    assert 超时.口校验(0) == 0
    assert 超时.口校验(2592000000) == 2592000000
    
    assert not hasattr(超时, "毫秒入库")


def test_倒计时毫秒不入作废账(客户端):
    开 = 开一条(客户端)
    租约号 = 开["租约号"]
    台 = 客户端.get("/超时湾").json()
    t = next(x for x in 台["租约"] if x["租约号"] == 租约号)
    assert isinstance(t["剩余毫秒"], int)
    assert t["作废有无"] is False
    
    from app.db import 连接
    c = 连接()
    列 = [r[1] for r in c.execute("PRAGMA table_info(作废账)").fetchall()]
    c.close()
    assert "剩余毫秒" not in 列 and "毫秒" not in 列
    assert 客户端.get(f"/作废账/{租约号}").status_code == 404
