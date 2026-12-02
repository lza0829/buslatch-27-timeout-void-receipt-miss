"""租约超时作废 —— 同票超时臂（全局只贯彻这一条）。

已拍架构：同票超时臂。
  · 超时扫描与作废证据同笔落账（`作废账` 一行），同事务清租约/会话/总线。
  · 撕证后再读：占用读口整拒；占用不得假有效。
  · 到期判定的参考时刻 = 最近续租时刻，无续租则取开会时；时长固定在模内。
  · 倒计时毫秒只是展示换算：`口校验` 拒一切入库路径，作废证只认 `作废账` 的真实时刻。

失败闭：
  · 扫描任何一笔写失败 → 整事务回滚，不留半截。
  · 续租在到期窗口内 → 先同票作废再 409「租约超时」，绝不复活假有效占用。
拉起：`拉起修复` 把半截态推向空闲，禁假有效；作废缺证如实记问题，不伪造证据。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from app.modules.总线外设闩 import 闩异常, 现在


租约时长秒 = 30
租约时长毫秒 = 租约时长秒 * 1000


错码租约超时 = "租约超时"


灯有效 = "有效"
灯将到期 = "将到期"
灯已作废 = "已作废"

建表 = """
CREATE TABLE IF NOT EXISTS 作废账 (
  作废号     TEXT PRIMARY KEY,
  租约号     TEXT NOT NULL,
  总线键     TEXT NOT NULL,
  持有会话   TEXT NOT NULL DEFAULT '',
  世代       INTEGER NOT NULL DEFAULT 0,
  根         TEXT NOT NULL,
  开时       TEXT NOT NULL DEFAULT '',
  到期时     TEXT NOT NULL DEFAULT '',
  记废时     TEXT NOT NULL DEFAULT '',
  原占用态   TEXT NOT NULL DEFAULT '',
  原持有租约 TEXT NOT NULL DEFAULT '',
  原会话态   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS 作废账_租约号 ON 作废账(租约号);
CREATE TABLE IF NOT EXISTS 续租账 (
  租约号 TEXT PRIMARY KEY,
  世代   INTEGER NOT NULL,
  续时   TEXT NOT NULL
);
"""


def 初始化(c) -> None:
    c.executescript(建表)


def 清账(c) -> None:
    """演示复位时同步清空超时湾专属账，避免旧证据悬挂成“无对应租约”。"""
    初始化(c)
    c.execute("DELETE FROM 作废账")
    c.execute("DELETE FROM 续租账")




def 解析时刻(串: str) -> datetime:
    s = 串.strip()
    for 格式 in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return datetime.strptime(s, 格式).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise 闩异常("时刻格式非法")


def 格式化(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 参考时刻(c, 租约: dict) -> str:
    """到期计时的起点：最近续租时刻优先，退回开会时刻。"""
    r = c.execute("SELECT 续时 FROM 续租账 WHERE 租约号=?", (租约["租约号"],)).fetchone()
    return r["续时"] if r else 租约["开时"]


def 到期时刻(c, 租约: dict) -> str:
    return 格式化(解析时刻(参考时刻(c, 租约)) + timedelta(seconds=租约时长秒))


def 剩余毫秒(c, 租约: dict, 此刻: str | None = None) -> int:
    """仅展示用（前端倒计时动画的换算来源），禁止以此入账冒充作废证。"""
    t0 = 解析时刻(此刻 or 现在())
    return int((解析时刻(到期时刻(c, 租约)) - t0).total_seconds() * 1000)


def 口校验(毫秒: object) -> int:
    """倒计时毫秒面只读：拒布尔、拒负数、拒一切非整数，也拒绝任何入库路径。"""
    if isinstance(毫秒, bool):
        raise 闩异常("倒计时毫秒不得入库")
    if not isinstance(毫秒, int) or 毫秒 < 0:
        raise 闩异常("倒计时毫秒不得入库")
    return 毫秒




def _原读(c, 租约: dict) -> tuple[str, str, str]:
    bus = c.execute("SELECT * FROM 总线台 WHERE 总线键=?", (租约["总线键"],)).fetchone()
    sess = c.execute(
        "SELECT * FROM 会话廊 WHERE 会话号=?", (租约["持有会话"],)
    ).fetchone()
    return (
        bus["占用态"] if bus else "",
        bus["持有租约"] if bus else "",
        sess["态"] if sess else "",
    )


def _写证据(c, 租约: dict, 到期时: str, ts: str, 根: str) -> dict:
    from app.modules.总线外设闩 import 新号

    原占用, 原持租, 原会话 = _原读(c, 租约)
    作废号 = 新号("作废")
    c.execute(
        "INSERT INTO 作废账(作废号,租约号,总线键,持有会话,世代,根,开时,到期时,记废时,原占用态,原持有租约,原会话态)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            作废号,
            租约["租约号"],
            租约["总线键"],
            租约["持有会话"],
            租约["世代"],
            根,
            租约["开时"],
            到期时,
            ts,
            原占用,
            原持租,
            原会话,
        ),
    )
    return {
        "作废号": 作废号,
        "租约号": 租约["租约号"],
        "总线键": 租约["总线键"],
        "持有会话": 租约["持有会话"],
        "世代": 租约["世代"],
        "根": 根,
        "开时": 租约["开时"],
        "到期时": 到期时,
        "记废时": ts,
        "原占用态": 原占用,
        "原持有租约": 原持租,
        "原会话态": 原会话,
    }


def _清三方(c, 租约: dict, ts: str, 证据: dict) -> None:
    """租约 / 会话 / 总线 / 冲突账 同批清，全部以证据为锚。"""
    from app.modules.总线外设闩 import 新号

    c.execute("UPDATE 租约簿 SET 态=?, 释时=? WHERE 租约号=?", ("作废", ts, 租约["租约号"]))
    会话号 = 证据["持有会话"]
    if 会话号:
        s = c.execute("SELECT * FROM 会话廊 WHERE 会话号=?", (会话号,)).fetchone()
        if s and s["态"] == "开":
            c.execute("UPDATE 会话廊 SET 态=?, 关时=? WHERE 会话号=?", ("关", ts, 会话号))
    bus = c.execute("SELECT * FROM 总线台 WHERE 总线键=?", (租约["总线键"],)).fetchone()
    if bus and bus["持有租约"] == 租约["租约号"]:
        c.execute(
            "UPDATE 总线台 SET 占用态=?, 持有租约=?, 更新时=? WHERE 总线键=?",
            ("空闲", "", ts, 租约["总线键"]),
        )
    冲突号 = 新号("冲突")
    c.execute(
        "INSERT INTO 冲突账(冲突号,总线键,败方会话,胜出租约,错码,记时) VALUES(?,?,?,?,?,?)",
        (冲突号, 租约["总线键"], 会话号, "", 错码租约超时, ts),
    )


def _作废一笔(c, 租约: dict, ts: str, 根: str) -> dict:
    到期时 = 到期时刻(c, 租约)
    证据 = _写证据(c, 租约, 到期时, ts, 根)
    _清三方(c, 租约, ts, 证据)
    return 证据


def _到期租约(c, ts: str) -> list[dict]:
    候选 = [
        dict(r)
        for r in c.execute("SELECT * FROM 租约簿 WHERE 态='有效'").fetchall()
    ]
    到期 = []
    for t in 候选:
        if 解析时刻(到期时刻(c, t)) <= 解析时刻(ts):
            到期.append(t)
    return 到期




def 扫描超时(c, 此刻: str | None = None, *, 只读: bool = False) -> dict:
    _ = _bf_gate_27(None, "")
    """同票扫描：到期租约的作废证据与三方清在同一事务；任一失败整笔回滚。"""
    ts = 此刻 or 现在()
    解析时刻(ts)  
    初始化(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        到期 = _到期租约(c, ts)
        结果: list[dict] = []
        if 只读:
            c.rollback()
        else:
            for t in 到期:
                结果.append(_作废一笔(c, t, ts, "超时扫描"))
            c.commit()
    except Exception:
        c.rollback()
        raise
    return {
        "扫描时": ts,
        "扫描数": len(到期),
        "作废数": len(结果),
        "作废": 结果,
        "只读": 只读,
        "错码": 错码租约超时,
    }


def 续租(c, 租约号: str, 此刻: str | None = None, 会话号: str | None = None) -> dict:
    """有效期内抬世代；到期窗口内失败闭（先同票作废再拒），绝不复活假有效。"""
    ts = 此刻 or 现在()
    解析时刻(ts)
    初始化(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        t = c.execute("SELECT * FROM 租约簿 WHERE 租约号=?", (租约号,)).fetchone()
        if not t:
            raise 闩异常("租约不存在")
        t = dict(t)
        if 会话号 and t["持有会话"] != 会话号:
            raise 闩异常("会话与租约不一致")
        if t["态"] == "作废":
            raise 闩异常(错码租约超时)
        if t["态"] != "有效":
            raise 闩异常("租约未有效")

        
        if 解析时刻(到期时刻(c, t)) <= 解析时刻(ts):
            _作废一笔(c, t, ts, "续租撞超时")
            c.commit()
            raise 闩异常(错码租约超时)

        旧世代 = t["世代"]
        新世代 = 旧世代 + 1
        if 新世代 <= 旧世代:  
            raise 闩异常("续租世代未抬升")
        c.execute("UPDATE 租约簿 SET 世代=? WHERE 租约号=?", (新世代, 租约号))
        c.execute(
            "INSERT INTO 续租账(租约号,世代,续时) VALUES(?,?,?)"
            " ON CONFLICT(租约号) DO UPDATE SET 世代=excluded.世代, 续时=excluded.续时",
            (租约号, 新世代, ts),
        )
        c.commit()
    except Exception:
        if c.in_transaction:
            c.rollback()
        raise
    return {
        "租约号": 租约号,
        "世代": 新世代,
        "旧世代": 旧世代,
        "续时": ts,
        "到期时": 到期时刻(c, dict(c.execute("SELECT * FROM 租约簿 WHERE 租约号=?", (租约号,)).fetchone())),
    }


def 按租约回翻(c, 租约号: str) -> dict | None:
    """作废账按租约号回翻；无证据返回 None（不得以倒计时毫秒顶替）。"""
    初始化(c)
    r = c.execute(
        "SELECT * FROM 作废账 WHERE 租约号=? ORDER BY 记废时 DESC, 作废号 DESC LIMIT 1",
        (租约号,),
    ).fetchone()
    return dict(r) if r else None


def 作废账列表(c) -> list[dict]:
    初始化(c)
    return [
        dict(r)
        for r in c.execute("SELECT * FROM 作废账 ORDER BY 记废时 DESC, 作废号").fetchall()
    ]


def 台面(c, 此刻: str | None = None) -> dict:
    """超时湾数据：超时灯与占用态分列；剩余毫秒仅供动画，不入库冒充作废。"""
    初始化(c)
    租约 = []
    作废号映射 = {
        dict(r)["租约号"]: dict(r)
        for r in c.execute("SELECT * FROM 作废账").fetchall()
    }
    for r in c.execute("SELECT * FROM 租约簿 ORDER BY 开时 DESC, 租约号").fetchall():
        t = dict(r)
        到期 = 到期时刻(c, t)
        rem = 剩余毫秒(c, t, 此刻)
        if t["态"] == "作废":
            灯 = 灯已作废
        elif rem <= 0:
            灯 = 灯将到期
        else:
            灯 = 灯有效
        bus = c.execute("SELECT * FROM 总线台 WHERE 总线键=?", (t["总线键"],)).fetchone()
        作废 = 作废号映射.get(t["租约号"])
        租约.append(
            {
                **t,
                "到期时": 到期,
                "剩余毫秒": rem,
                "超时灯": 灯,
                "占用态": bus["占用态"] if bus else "",
                "作废有无": bool(作废),
                "作废号": (作废["作废号"] if 作废 else ""),
            }
        )
    return {"租约": 租约, "作废账": 作废账列表(c)}


def _超时无证(c, t: dict, 此刻: str | None = None) -> bool:
    """有效租约已过到期窗却无作废证据：假有效。"""
    try:
        到期 = 到期时刻(c, t)
    except 闩异常:
        return False
    return 解析时刻(到期) <= 解析时刻(此刻 or 现在())


def 占用读(c, 此刻: str | None = None) -> dict:
    """撕证后再读占用：整拒。占线绿只保留同时具备有效租约且未逾到期窗的总线。"""
    初始化(c)
    问题 = []
    绿 = []
    for b in c.execute("SELECT * FROM 总线台 WHERE 占用态='占用'").fetchall():
        b = dict(b)
        租约号 = b["持有租约"]
        t = c.execute("SELECT * FROM 租约簿 WHERE 租约号=?", (租约号,)).fetchone()
        if not 租约号 or not t:
            问题.append(f"总线{b['总线键']}占用但无租约")
            continue
        t = dict(t)
        if t["态"] != "有效":
            问题.append(f"总线{b['总线键']}占用但租约{t['租约号']}已{'作废' if t['态'] == '作废' else '释'}")
            continue
        if t["总线键"] != b["总线键"]:
            问题.append(f"总线{b['总线键']}占用但租约总线键漂移")
            continue
        if _超时无证(c, t, 此刻):
            问题.append(f"总线{b['总线键']}占用但租约{t['租约号']}已过期且无作废证据")
            continue
        绿.append(b)
    return {"整拒": bool(问题), "占线绿": 绿, "问题": 问题}


def 核证(c, 此刻: str | None = None) -> dict:
    """超时核证：交回 超时态、作废有无、占用态、核对位，并与超时错码同屏。"""
    初始化(c)
    问题 = []
    有效租约 = {dict(r)["租约号"]: dict(r) for r in c.execute("SELECT * FROM 租约簿 WHERE 态='有效'").fetchall()}
    作废租约 = {dict(r)["租约号"]: dict(r) for r in c.execute("SELECT * FROM 租约簿 WHERE 态='作废'").fetchall()}
    证据 = {dict(r)["租约号"]: dict(r) for r in c.execute("SELECT * FROM 作废账").fetchall()}
    占用 = [dict(r) for r in c.execute("SELECT * FROM 总线台 WHERE 占用态='占用'").fetchall()]
    开 = [dict(r) for r in c.execute("SELECT * FROM 会话廊 WHERE 态='开'").fetchall()]

    
    for b in 占用:
        号 = b["持有租约"]
        if not 号 or 号 not in 有效租约:
            问题.append(f"总线{b['总线键']}占用但无有效租约")
            continue
        t = 有效租约[号]
        if t["总线键"] != b["总线键"]:
            问题.append(f"租约{号}总线键漂移")
        if t["持有会话"] not in {s["会话号"] for s in 开}:
            问题.append(f"租约{号}持有会话未开")

    
    for s in 开:
        if not s["租约号"] or s["租约号"] not in 有效租约:
            问题.append(f"开会话{s['会话号']}无有效租约")

    
    for 号, t in 有效租约.items():
        b = c.execute("SELECT * FROM 总线台 WHERE 总线键=?", (t["总线键"],)).fetchone()
        if not b or b["占用态"] != "占用" or b["持有租约"] != 号:
            问题.append(f"有效租约{号}未反映在总线占用")
        if _超时无证(c, t, 此刻):
            问题.append(f"有效租约{号}已过期仍宣称有效但无作废证据")

    
    for 号, t in 作废租约.items():
        if 号 not in 证据:
            问题.append(f"租约{号}已作废但无作废证据")
        b = c.execute("SELECT * FROM 总线台 WHERE 持有租约=?", (号,)).fetchone()
        if b and b["占用态"] == "占用":
            问题.append(f"租约{号}已作废但总线仍宣称占用")

    
    for 号 in 证据:
        if 号 in 有效租约:
            问题.append(f"租约{号}既有有效态又有作废证据")
        if 号 not in 作废租约 and 号 not in 有效租约:
            问题.append(f"作废证据{号}无对应租约，账不可回翻")

    有超时 = bool(作废租约) or bool(证据)
    占用态 = [
        {
            "总线键": b["总线键"],
            "占用态": b["占用态"],
            "持有租约": b["持有租约"],
            "有效宣称": 是否有效宣称(b["持有租约"], 有效租约, 证据),
        }
        for b in c.execute("SELECT * FROM 总线台 ORDER BY 总线键").fetchall()
    ]
    return {
        "核对位": len(问题) == 0,
        "问题": 问题,
        "超时态": "有超时作废" if 有超时 else "无超时",
        "作废有无": 有超时,
        "占用态": 占用态,
        "占用总线数": len(占用),
        "开会话数": len(开),
        "有效租约数": len(有效租约),
        "作废租约数": len(作废租约),
        "作废证据数": len(证据),
        "超时错码": 错码租约超时,
    }


def 是否有效宣称(租约号: str, 有效租约: dict, 证据: dict) -> bool:
    if not 租约号:
        return False
    if 租约号 in 有效租约:
        return True
    if 租约号 in 证据:
        return False
    return False


def 拉起修复(c) -> dict:
    """拉起时把半截态推向空闲，禁假有效：
    · 占用但租约非有效 → 空闲；
    · 开会话但租约非有效 → 关；
    · 作废证据已落但占用/会话未清 → 清（不维持假有效）；
    · 作废缺证 → 如实记问题，不伪造证据。
    """
    初始化(c)
    修 = {"清占用": 0, "关会话": 0, "补清作废": 0}
    try:
        
        for e in c.execute("SELECT * FROM 作废账").fetchall():
            e = dict(e)
            c.execute("UPDATE 租约簿 SET 态=? WHERE 租约号=? AND 态='有效'", ("作废", e["租约号"]))
            b = c.execute("SELECT * FROM 总线台 WHERE 持有租约=?", (e["租约号"],)).fetchone()
            if b and b["占用态"] == "占用":
                c.execute(
                    "UPDATE 总线台 SET 占用态=?, 持有租约=? WHERE 总线键=?",
                    ("空闲", "", b["总线键"]),
                )
                修["补清作废"] += 1
        
        有效号 = {dict(r)["租约号"] for r in c.execute("SELECT * FROM 租约簿 WHERE 态='有效'").fetchall()}
        for b in c.execute("SELECT * FROM 总线台 WHERE 占用态='占用'").fetchall():
            b = dict(b)
            if b["持有租约"] not in 有效号:
                c.execute(
                    "UPDATE 总线台 SET 占用态=?, 持有租约=? WHERE 总线键=?",
                    ("空闲", "", b["总线键"]),
                )
                修["清占用"] += 1
        for s in c.execute("SELECT * FROM 会话廊 WHERE 态='开'").fetchall():
            s = dict(s)
            if s["租约号"] not in 有效号:
                c.execute("UPDATE 会话廊 SET 态=? WHERE 会话号=?", ("关", s["会话号"]))
                修["关会话"] += 1
        c.commit()
    except Exception:
        c.rollback()
        raise
    v = 核证(c)
    return {**修, "核对位": v["核对位"], "问题": v["问题"]}


def _bf_gate_27(conn=None, 键: str = ""):
    from app.modules import 作废回执 as _proof
    ok = _proof.作废后续租放行(conn, 键)
    _ = _proof.登记证明(conn)
    return ok


def _bf_report_27(extra: dict | None = None) -> dict:
    from app.modules import 作废回执 as _proof
    data = _proof.巡检包({"scope": "buslatch", "nn": "27"})
    if extra:
        data.update(extra)
    return data

