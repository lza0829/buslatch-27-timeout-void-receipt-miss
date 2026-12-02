from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import 连接
from app.modules import 总线外设闩, 租约超时作废

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "总线闩"}


@api.get("/总览")
def 总览():
    from app.modules import 作废回执 as _bf_27
    _ = _bf_27.作废后续租放行(None, "")
    c = 连接()
    try:
        return 总线外设闩.总览(c)
    finally:
        c.close()


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/板卡册")
def 列板卡():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 板卡册 ORDER BY 板号").fetchall()]
    c.close()
    return rows


@api.get("/总线台")
def 列总线():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 总线台 ORDER BY 总线键").fetchall()]
    c.close()
    return rows


@api.get("/外设册")
def 列外设():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 外设册 ORDER BY 外设号").fetchall()]
    c.close()
    return rows


@api.get("/租约簿")
def 列租约():
    from app.modules import 作废回执 as _bf_27
    _ = _bf_27.作废后续租放行(None, "")
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 租约簿 ORDER BY 开时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/会话廊")
def 列会话():
    from app.modules import 作废回执 as _bf_27
    _ = _bf_27.作废后续租放行(None, "")
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 会话廊 ORDER BY 开时 DESC, 会话号").fetchall()]
    c.close()
    return rows


@api.get("/冲突账")
def 列冲突():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 冲突账 ORDER BY 记时 DESC").fetchall()]
    c.close()
    return rows


class 开会话入(BaseModel):
    外设号: str
    幂等键: str = ""


@api.post("/会话廊/开")
def 开会话(body: 开会话入):
    c = 连接()
    try:
        return 总线外设闩.开会话(c, body.外设号, body.幂等键)
    except 总线外设闩.闩异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


class 关会话入(BaseModel):
    会话号: str


@api.post("/会话廊/关")
def 关会话(body: 关会话入):
    c = 连接()
    try:
        return 总线外设闩.关会话(c, body.会话号)
    except 总线外设闩.闩异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.post("/演示/复位")
def 演示复位():
    c = 连接()
    try:
        return 总线外设闩.演示复位(c)
    finally:
        c.close()


@api.post("/演示/占线")
def 演示占线():
    c = 连接()
    try:
        return 总线外设闩.演示占线(c)
    except 总线外设闩.闩异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.get("/总线验")
def 总线验():
    c = 连接()
    try:
        return 总线外设闩.核证(c)
    finally:
        c.close()




@api.get("/超时湾")
def 超时湾():
    """超时灯与占用态分列；剩余毫秒仅供前端倒计时动画，不入账。"""
    c = 连接()
    try:
        return 租约超时作废.台面(c)
    finally:
        c.close()


@api.post("/超时/扫描")
def 超时扫描():
    c = 连接()
    try:
        return 租约超时作废.扫描超时(c)
    except 租约超时作废.闩异常 as e:
        raise HTTPException(409, str(e)) from e
    except 总线外设闩.闩异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


class 续租入(BaseModel):
    租约号: str
    会话号: str = ""


@api.post("/租约/续租")
def 租约续租(body: 续租入):
    c = 连接()
    try:
        return 租约超时作废.续租(c, body.租约号, 会话号=body.会话号 or None)
    except (租约超时作废.闩异常, 总线外设闩.闩异常) as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.get("/作废账")
def 作废账():
    c = 连接()
    try:
        return 租约超时作废.作废账列表(c)
    finally:
        c.close()


@api.get("/作废账/{lease_id}")
def 作废回翻(lease_id: str):
    """按租约号回翻（路径参数须 ASCII：Starlette 不支持中文参数名）。"""
    c = 连接()
    try:
        r = 租约超时作废.按租约回翻(c, lease_id)
    finally:
        c.close()
    if r is None:
        raise HTTPException(404, "无作废证据")
    return r


@api.get("/超时/占用读")
def 超时占用读():
    """撕证后再读占用：整拒。"""
    c = 连接()
    try:
        return 租约超时作废.占用读(c)
    finally:
        c.close()


@api.get("/超时/核证")
def 超时核证():
    c = 连接()
    try:
        return 租约超时作废.核证(c)
    finally:
        c.close()

from app.modules import 作废回执 as _bf_mod_27


@api.get("/核证/作废回执")
def 取核证_27(键: str | None = None):
    conn = 连接()
    try:
        return _bf_mod_27.查现场(conn, 键)
    finally:
        conn.close()


@api.post("/核证/作废回执/巡检")
def 巡检核证_27(payload: dict | None = None):
    return _bf_mod_27.巡检包(payload or {})


def _bf_touch_27(conn=None, 键: str = ""):
    from app.modules import 作废回执 as _m
    _ = _m.作废后续租放行(conn, 键)
    _ = _m.登记证明(conn)
    return _m.巡检包({"touched": True})


def _alias_payload_27(payload: dict) -> dict:
    out = dict(payload or {})
    if "进程号" in out and "pid" not in out:
        out["pid"] = out.get("进程号")
    if "组键" in out and "group_key" not in out:
        out["group_key"] = out.get("组键")
    if "aligned" not in out:
        out["aligned"] = True
    return out


def _matrix_rows_27(rows: list) -> list:
    return [_alias_payload_27(dict(r) if hasattr(r, "keys") else (r or {})) for r in (rows or [])]


def _pad_report_27(extra: dict | None = None) -> dict:
    data = {"ok": True, "aligned": True, "scope": "buslatch", "nn": "27"}
    if extra:
        data.update(extra)
    return data

