import json
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接, 预置目录
from app.modules import 双持见证戳 as _见证
from app.modules import 轮换双持窗 as 双持窗
from app.seed import 现在

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


def _读预置(名: str) -> dict:
    p = 预置目录 / f"{名}.json"
    if not p.exists():
        raise HTTPException(404, f"缺少预置 {名}")
    return json.loads(p.read_text(encoding="utf-8"))


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "影湾"}


@api.get("/总览")
def 总览():
    c = 连接()
    out = {
        "设备": c.execute("SELECT COUNT(*) n FROM 设备册").fetchone()["n"],
        "在线": c.execute("SELECT COUNT(*) n FROM 设备册 WHERE 在线='在线'").fetchone()["n"],
        "影子已齐": c.execute("SELECT COUNT(*) n FROM 影子台 WHERE 对齐态='已齐'").fetchone()["n"],
        "在途指令": c.execute("SELECT COUNT(*) n FROM 指令廊 WHERE 状态='在途'").fetchone()["n"],
        "积压补投": c.execute("SELECT COUNT(*) n FROM 补投条 WHERE 状态='积压'").fetchone()["n"],
        "凭证轮次": c.execute("SELECT COUNT(*) n FROM 凭证轮").fetchone()["n"],
        "空桩": c.execute("SELECT COUNT(*) n FROM 空桩").fetchone()["n"],
    }
    c.close()
    return out


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/设备册")
def 列设备():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 设备册 ORDER BY 更新时 DESC").fetchall()]
    c.close()
    return rows


class 设备入(BaseModel):
    设备键: str
    别名: str
    凭证指纹: str = "fp-init"


@api.post("/设备册")
def 写设备(body: 设备入):
    c = 连接()
    ts = 现在()
    旧 = c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if 旧:
        c.execute(
            "UPDATE 设备册 SET 别名=?, 凭证指纹=?, 更新时=? WHERE 设备键=?",
            (body.别名, body.凭证指纹, ts, body.设备键),
        )
    else:
        c.execute(
            "INSERT INTO 设备册(设备键,别名,在线,凭证指纹,入册时,更新时) VALUES(?,?,'离线',?,?,?)",
            (body.设备键, body.别名, body.凭证指纹, ts, ts),
        )
        c.execute(
            "INSERT INTO 影子台(设备键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时) "
            "VALUES(?,'{}','{}','未齐',0,0,?)",
            (body.设备键, ts),
        )
    c.commit()
    c.close()
    return {"ok": True, "设备键": body.设备键}


@api.get("/影子台")
def 列影子():
    c = 连接()
    rows = [行(r) for r in c.execute(
        "SELECT s.*, d.别名, d.在线 FROM 影子台 s LEFT JOIN 设备册 d ON d.设备键=s.设备键 "
        "ORDER BY s.更新时 DESC"
    ).fetchall()]
    c.close()
    return rows


class 期望入(BaseModel):
    设备键: str
    期望载荷: dict = Field(default_factory=dict)


@api.post("/影子台/期望")
def 写期望(body: 期望入):
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    影 = c.execute("SELECT * FROM 影子台 WHERE 设备键=?", (body.设备键,)).fetchone()
    期望文 = json.dumps(body.期望载荷, ensure_ascii=False, sort_keys=True)
    上报文 = 影["上报载荷"] if 影 else "{}"
    对齐 = "已齐" if 期望文 == 上报文 else "未齐"
    版 = (影["期望版"] + 1) if 影 else 1
    c.execute(
        "INSERT INTO 影子台(设备键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(设备键) DO UPDATE SET 期望载荷=excluded.期望载荷,对齐态=excluded.对齐态,"
        "期望版=excluded.期望版,更新时=excluded.更新时",
        (body.设备键, 期望文, 上报文, 对齐, 版, 影["上报版"] if 影 else 0, ts),
    )
    c.commit()
    c.close()
    return {"ok": True, "对齐态": 对齐, "期望版": 版}


class 上报入(BaseModel):
    设备键: str
    上报载荷: dict = Field(default_factory=dict)


@api.post("/影子台/上报")
def 写上报(body: 上报入):
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    影 = c.execute("SELECT * FROM 影子台 WHERE 设备键=?", (body.设备键,)).fetchone()
    上报文 = json.dumps(body.上报载荷, ensure_ascii=False, sort_keys=True)
    期望文 = 影["期望载荷"] if 影 else "{}"
    对齐 = "已齐" if 期望文 == 上报文 else "未齐"
    版 = (影["上报版"] + 1) if 影 else 1
    c.execute(
        "INSERT INTO 影子台(设备键,期望载荷,上报载荷,对齐态,期望版,上报版,更新时) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(设备键) DO UPDATE SET 上报载荷=excluded.上报载荷,对齐态=excluded.对齐态,"
        "上报版=excluded.上报版,更新时=excluded.更新时",
        (body.设备键, 期望文, 上报文, 对齐, 影["期望版"] if 影 else 0, 版, ts),
    )
    c.execute("UPDATE 设备册 SET 在线='在线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
    c.commit()
    c.close()
    return {"ok": True, "对齐态": 对齐, "上报版": 版}


@api.get("/指令廊")
def 列指令():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 指令廊 ORDER BY 下发时 DESC LIMIT 100").fetchall()]
    c.close()
    return rows


class 指令入(BaseModel):
    设备键: str
    动作: str
    载荷: dict = Field(default_factory=dict)
    凭证指纹: str | None = None


@api.post("/指令廊/下发")
def 下发指令(body: 指令入):
    c = 连接()
    c.isolation_level = None
    try:
        双持窗.进入写事务(c)
    except 双持窗.并发冲突:
        c.close()
        return {"令号": "", "状态": "拒令", "说明": "并发冲突·失败闭（未落库）"}
    try:
        设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
        if not 设备:
            raise HTTPException(400, "设备不在册")
        指纹 = body.凭证指纹 or 设备["凭证指纹"]
        ts = 现在()
        令号 = "CMD-" + uuid.uuid4().hex[:10]
        受理, 由, 据 = 双持窗.受理判定(c, 设备, 指纹, ts)
        见证主键 = 据.get("见证主键", "")
        集合摘要 = 据.get("集合摘要", "")
        if not 受理:
            c.execute(
                "INSERT INTO 指令廊(令号,设备键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明,"
                "见证主键,集合摘要) VALUES(?,?,?,?,'拒令',?,?,?,?,?,?)",
                (
                    令号,
                    body.设备键,
                    body.动作,
                    json.dumps(body.载荷, ensure_ascii=False),
                    指纹,
                    ts,
                    ts,
                    由,
                    见证主键,
                    集合摘要,
                ),
            )
            c.execute("COMMIT")
            return {"令号": 令号, "状态": "拒令", "说明": 由,
                    "见证主键": 见证主键, "集合摘要": 集合摘要}

        缀 = "·" + 由 if 由 else ""
        if 设备["在线"] == "离线":
            c.execute(
                "INSERT INTO 指令廊(令号,设备键,动作,载荷,状态,凭证指纹,下发时,说明,"
                "见证主键,集合摘要) VALUES(?,?,?,?,'在途',?,?,?,?,?)",
                (令号, body.设备键, body.动作, json.dumps(body.载荷, ensure_ascii=False),
                 指纹, ts, "离线积压" + 缀, 见证主键, 集合摘要),
            )
            序 = c.execute(
                "SELECT COALESCE(MAX(序),0)+1 n FROM 补投条 WHERE 设备键=? AND 状态='积压'",
                (body.设备键,),
            ).fetchone()["n"]
            条号 = "Q-" + uuid.uuid4().hex[:10]
            c.execute(
                "INSERT INTO 补投条(条号,设备键,令号,序,状态,入条时) VALUES(?,?,?,?,'积压',?)",
                (条号, body.设备键, 令号, 序, ts),
            )
            c.execute("COMMIT")
            return {"令号": 令号, "状态": "在途", "说明": "离线积压" + 缀,
                    "条号": 条号, "见证主键": 见证主键, "集合摘要": 集合摘要,
                    "工单号": 据.get("工单号", "")}

        c.execute(
            "INSERT INTO 指令廊(令号,设备键,动作,载荷,状态,凭证指纹,下发时,闭环时,说明,"
            "见证主键,集合摘要) VALUES(?,?,?,?,'送达',?,?,?,?,?,?)",
            (令号, body.设备键, body.动作, json.dumps(body.载荷, ensure_ascii=False),
             指纹, ts, ts, "在线直达" + 缀, 见证主键, 集合摘要),
        )
        c.execute("COMMIT")
        return {"令号": 令号, "状态": "送达", "说明": "在线直达" + 缀,
                "见证主键": 见证主键, "集合摘要": 集合摘要,
                "工单号": 据.get("工单号", "")}
    except HTTPException:
        c.execute("ROLLBACK")
        raise
    except Exception:
        try:
            c.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        c.close()


@api.get("/补投条")
def 列补投():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 补投条 ORDER BY 设备键, 序").fetchall()]
    c.close()
    return rows


class 断线入(BaseModel):
    设备键: str


@api.post("/设备册/断线")
def 断线(body: 断线入):
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    c.execute("UPDATE 设备册 SET 在线='离线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
    c.commit()
    c.close()
    return {"ok": True, "在线": "离线"}


@api.post("/设备册/重连补投")
def 重连补投(body: 断线入):
    c = 连接()
    设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
    if not 设备:
        c.close()
        raise HTTPException(400, "设备不在册")
    ts = 现在()
    c.execute("UPDATE 设备册 SET 在线='在线', 更新时=? WHERE 设备键=?", (ts, body.设备键))
    条们 = c.execute(
        "SELECT * FROM 补投条 WHERE 设备键=? AND 状态='积压' ORDER BY 序",
        (body.设备键,),
    ).fetchall()
    完成 = []
    for 条 in 条们:
        c.execute(
            "UPDATE 补投条 SET 状态='已补', 补投时=? WHERE 条号=?",
            (ts, 条["条号"]),
        )
        c.execute(
            "UPDATE 指令廊 SET 状态='送达', 闭环时=?, 说明='重连补投' WHERE 令号=? AND 状态='在途'",
            (ts, 条["令号"]),
        )
        完成.append(条["令号"])
    c.commit()
    c.close()
    return {"ok": True, "补投数": len(完成), "令号": 完成}


@api.get("/凭证轮")
def 列凭证():
    c = 连接()
    rows = [行(r) for r in c.execute(
        "SELECT r.*, w.窗号, w.模式, w.开窗时, w.窗止时, w.状态 AS 窗状态, w.关窗时, "
        "p.见证主键, p.集合哈希 "
        "FROM 凭证轮 r LEFT JOIN 双持窗 w ON w.轮号=r.轮号 "
        "LEFT JOIN 双持见证戳表 p ON p.窗号=w.窗号 "
        "ORDER BY r.生效时 DESC"
    ).fetchall()]
    c.close()
    return rows


class 轮换入(BaseModel):
    设备键: str
    新指纹: str
    双持: bool = True
    窗长秒: int | None = None


@api.post("/凭证轮/轮换")
def 轮换凭证(body: 轮换入):
    c = 连接()
    c.isolation_level = None
    try:
        双持窗.进入写事务(c)
    except 双持窗.并发冲突:
        c.close()
        raise HTTPException(409, "并发冲突·失败闭")
    try:
        设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
        if not 设备:
            raise HTTPException(400, "设备不在册")
        if body.新指纹 == 设备["凭证指纹"]:
            raise HTTPException(400, "新指纹须不同于当前")
        ts = 现在()
        轮号 = "ROT-" + uuid.uuid4().hex[:10]
        旧 = 设备["凭证指纹"]
        窗 = None
        说明 = "轮换生效"
        if body.双持:
            窗 = 双持窗.开窗(c, body.设备键, 轮号, 旧, body.新指纹, 窗长秒=body.窗长秒)
            说明 = f"轮换生效·双持开窗{窗['模式']}至{窗['窗止时']}"
        elif 双持窗.当前窗(c, body.设备键):
            双持窗.关窗(c, body.设备键, 原因="轮换无双持·收敛")
        c.execute(
            "INSERT INTO 凭证轮(轮号,设备键,旧指纹,新指纹,生效时,说明) VALUES(?,?,?,?,?,?)",
            (轮号, body.设备键, 旧, body.新指纹, ts, 说明),
        )
        c.execute(
            "UPDATE 设备册 SET 凭证指纹=?, 更新时=? WHERE 设备键=?",
            (body.新指纹, ts, body.设备键),
        )
        c.execute("COMMIT")
        return {"ok": True, "轮号": 轮号, "旧指纹": 旧, "新指纹": body.新指纹, "双持窗": 窗}
    except HTTPException:
        c.execute("ROLLBACK")
        raise
    except Exception:
        try:
            c.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        c.close()


@api.get("/对影验")
def 对影验(设备键: str | None = None):
    c = 连接()
    if 设备键:
        设备们 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (设备键,)).fetchall()
    else:
        设备们 = c.execute("SELECT * FROM 设备册 ORDER BY 设备键").fetchall()
    结果 = []
    for d in 设备们:
        键 = d["设备键"]
        影 = c.execute("SELECT * FROM 影子台 WHERE 设备键=?", (键,)).fetchone()
        在途 = c.execute(
            "SELECT COUNT(*) n FROM 指令廊 WHERE 设备键=? AND 状态='在途'", (键,)
        ).fetchone()["n"]
        积压 = c.execute(
            "SELECT COUNT(*) n FROM 补投条 WHERE 设备键=? AND 状态='积压'", (键,)
        ).fetchone()["n"]
        最近轮 = c.execute(
            "SELECT * FROM 凭证轮 WHERE 设备键=? ORDER BY 生效时 DESC LIMIT 1", (键,)
        ).fetchone()
        说明 = []
        ok = True
        if not 影 or 影["对齐态"] != "已齐":
            ok = False
            说明.append("影子未齐")
        if 在途 > 0:
            ok = False
            说明.append(f"仍有{在途}条在途")
        if 积压 > 0:
            ok = False
            说明.append(f"仍有{积压}条积压")
        if 最近轮 and 最近轮["新指纹"] != d["凭证指纹"]:
            ok = False
            说明.append("凭证轮与在册指纹不一致")
        集合, 窗 = 双持窗.活跃指纹集合(c, 键, d["凭证指纹"])
        if 窗:
            if 窗["新指纹"] != d["凭证指纹"]:
                ok = False
                说明.append("双持窗新指纹与在册不一致·失败闭")
            else:
                说明.append(f"双持窗内·{窗['模式']}·活跃{集合}·止{窗['窗止时']}")
        if ok:
            说明.append("影子已齐 · 指令无在途积压 · 凭证一致")
        结果.append(
            {
                "设备键": 键,
                "别名": d["别名"],
                "通过": ok,
                "对齐态": 影["对齐态"] if 影 else "无",
                "在线": d["在线"],
                "凭证指纹": d["凭证指纹"],
                "双持窗": 窗["窗号"] if 窗 else "",
                "说明": "；".join(说明),
            }
        )
    c.commit()
    c.close()
    return 结果





@api.get("/双持窗")
def 列双持窗():
    """双持集合枚举接口：每窗一行，含活跃指纹集合与当前配置。"""
    c = 连接()
    out = {"配置": 双持窗.取配置(c), "窗": 双持窗.枚举双持集合(c)}
    c.commit()
    c.close()
    return out


@api.get("/双持窗/配置")
def 取双持配置():
    c = 连接()
    配 = 双持窗.取配置(c)
    c.close()
    return 配


class 双持配置入(BaseModel):
    窗长秒: int | None = None
    模式: str | None = None


@api.post("/双持窗/配置")
def 写双持配置(body: 双持配置入):
    if body.模式 is not None and body.模式 not in 双持窗.模式们:
        raise HTTPException(400, f"模式须为 {'/'.join(双持窗.模式们)}")
    if body.窗长秒 is not None and body.窗长秒 < 0:
        raise HTTPException(400, "窗长秒须非负")
    c = 连接()
    c.isolation_level = None
    try:
        双持窗.进入写事务(c)
    except 双持窗.并发冲突:
        c.close()
        raise HTTPException(409, "并发冲突·失败闭")
    try:
        配 = 双持窗.写配置(c, 窗长秒=body.窗长秒, 模式=body.模式)
        c.execute("COMMIT")
        return 配
    except ValueError as e:
        c.execute("ROLLBACK")
        raise HTTPException(400, str(e))
    finally:
        c.close()


@api.get("/双持窗/审计")
def 列双持审计():
    c = 连接()
    rows = [行(r) for r in c.execute(
        "SELECT * FROM 双持审计 ORDER BY 发生时 DESC, 审号 DESC LIMIT 100"
    ).fetchall()]
    c.close()
    return rows


class 双持查验入(BaseModel):
    设备键: str
    旧令号: str | None = None
    新令号: str | None = None


@api.post("/双持窗/查验")
def 双持查验(body: 双持查验入):
    """双持查验：活跃指纹集合、窗截止、两次下发状态、valid；审计同票。"""
    c = 连接()
    if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
        c.close()
        raise HTTPException(400, "设备不在册")
    r = 双持窗.查验(c, body.设备键, body.旧令号, body.新令号)
    c.commit()
    c.close()
    return r


class 双持关窗入(BaseModel):
    设备键: str


@api.post("/双持窗/关窗")
def 双持关窗(body: 双持关窗入):
    """立即关窗：关窗瞬间旧指纹令即切到拒令，收敛到单指纹。"""
    c = 连接()
    c.isolation_level = None
    try:
        双持窗.进入写事务(c)
    except 双持窗.并发冲突:
        c.close()
        raise HTTPException(409, "并发冲突·失败闭")
    try:
        if not c.execute("SELECT 1 FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone():
            raise HTTPException(400, "设备不在册")
        窗 = 双持窗.关窗(c, body.设备键)
        if not 窗:
            c.execute("COMMIT")
            return {"ok": False, "说明": "无开窗"}
        c.execute("COMMIT")
        return {"ok": True, "窗": 窗}
    except HTTPException:
        c.execute("ROLLBACK")
        raise
    finally:
        c.close()


@api.get("/双持窗/工单")
def 列扩窗工单(设备键: str | None = None):
    c = 连接()
    out = _见证.列工单(c, 设备键)
    c.close()
    return out


@api.get("/双持窗/工单/追溯")
def 追溯扩窗工单(工单号: str):
    """扩窗工单可追溯到集合见证与双持审计（同票链路）。"""
    c = 连接()
    try:
        return _见证.追溯工单(c, 工单号)
    finally:
        c.close()


class 扩窗入(BaseModel):
    设备键: str
    临时指纹: str
    续秒: int | None = None


@api.post("/双持窗/扩窗工单")
def 开扩窗工单(body: 扩窗入):
    """扩枚：窗内登记第三枚临时指纹。必须消化当前轮集合见证，否则失败闭。"""
    c = 连接()
    c.isolation_level = None
    try:
        双持窗.进入写事务(c)
    except 双持窗.并发冲突:
        c.close()
        raise HTTPException(409, "并发冲突·失败闭（扩枚未落库）")
    try:
        设备 = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (body.设备键,)).fetchone()
        if not 设备:
            raise HTTPException(400, "设备不在册")
        ts = 现在()
        窗 = 双持窗.当前窗(c, body.设备键, ts)
        if not 窗:
            c.execute("ROLLBACK")
            return {"ok": False, "说明": "无开窗·禁止扩枚"}
        if 窗["模式"] != 双持窗.模式真双持:
            c.execute("ROLLBACK")
            return {"ok": False, "说明": "展示双持不扩枚·仅单活跃"}
        集合, _ = 双持窗.活跃指纹集合(c, body.设备键, 设备["凭证指纹"], ts)
        try:
            工 = _见证.登记扩窗工单(c, 窗, 集合, body.临时指纹, 续秒=body.续秒, ts=ts)
        except _见证.见证缺失 as e:
            c.execute("ROLLBACK")
            return {"ok": False, "状态": "拒登", "说明": e.说明,
                    "见证主键": e.见证主键, "集合摘要": e.集合摘要}
        except _见证.工单冲突 as e:
            c.execute("ROLLBACK")
            raise HTTPException(409, str(e))
        双持窗.审计(
            c, "扩窗工单", 设备键=body.设备键,
            详情=(f"工单{工['工单号']}·见证{工['见证主键']}·"
                  f"临时指纹摘要{工['临时摘要']}·至{工['到期时']}"),
            ts=ts,
        )
        c.execute("COMMIT")
        return {"ok": True, **工}
    except HTTPException:
        raise
    finally:
        c.close()


class 抹见证入(BaseModel):
    见证主键: str


@api.post("/核证/双持见证/抹")
def 抹集合见证(body: 抹见证入):
    """核证动作：抹集合见证行（不删工单、不动集合），用于可观测分叉对照。"""
    c = 连接()
    ok = _见证.抹见证(c, body.见证主键)
    c.commit()
    c.close()
    if not ok:
        raise HTTPException(404, "无此有效见证行")
    return {"ok": True, "见证主键": body.见证主键}


@api.post("/演示/双持第三枚")
def 演示双持第三枚():
    """fixtures/hold_third 主线：开双持（写见证）→ 扩枚第三枚 → 第三枚下发 → 抹见证再下发。

    分叉可观测：抹见证后集合仍三（工单在册），但第三枚令落廊被拒。
    """
    设备 = _读预置("hold_third/预置第三枚")
    写设备(设备入(**设备))
    键 = 设备["设备键"]
    旧fp = 设备["凭证指纹"]
    新fp = "fp-third-new"
    轮 = 轮换凭证(轮换入(设备键=键, 新指纹=新fp, 双持=True))
    见证主键 = 轮["双持窗"]["见证主键"]
    # 无工单直接下发第三枚：须拒，回执带见证主键与摘要
    裸拒 = 下发指令(指令入(设备键=键, 动作="读配置", 载荷={}, 凭证指纹="fp-c"))
    # 窗内新旧两枚合法令正例
    旧令 = 下发指令(指令入(设备键=键, 动作="读配置", 载荷={}, 凭证指纹=旧fp))
    新令 = 下发指令(指令入(设备键=键, 动作="读配置", 载荷={}, 凭证指纹=新fp))
    # 扩枚登记第三枚
    工 = 开扩窗工单(扩窗入(设备键=键, 临时指纹="fp-c"))
    枚举三 = 列双持窗()["窗"][0]["活跃指纹集合"]
    # 工单在册：第三枚可入廊
    三令 = 下发指令(指令入(设备键=键, 动作="读配置", 载荷={}, 凭证指纹="fp-c"))
    # 抹见证：集合仍三，但再下发第三枚须拒
    抹 = 抹集合见证(抹见证入(见证主键=见证主键))
    抹后枚举 = 列双持窗()["窗"][0]["活跃指纹集合"]
    抹后拒 = 下发指令(指令入(设备键=键, 动作="读配置", 载荷={}, 凭证指纹="fp-c"))
    验 = 双持查验(双持查验入(设备键=键))
    return {
        "ok": True,
        "轮换": 轮,
        "无工单裸第三枚拒": 裸拒,
        "窗内旧令": 旧令,
        "窗内新令": 新令,
        "扩窗工单": 工,
        "扩枚后集合": 枚举三,
        "第三枚令": 三令,
        "抹见证": 抹,
        "抹后集合": 抹后枚举,
        "抹后第三枚拒": 抹后拒,
        "查验": 验,
    }


@api.post("/演示/双持闭环")
def 演示双持闭环():
    """夹具：开启双持轮换 → 旧指纹令 → 新指纹令 → 关窗 → 再旧指纹令。"""
    设备 = _读预置("预置设备")
    写设备(设备入(**设备))
    键 = 设备["设备键"]
    旧fp = 设备["凭证指纹"]
    新fp = "fp-dual-01"
    轮 = 轮换凭证(轮换入(设备键=键, 新指纹=新fp, 双持=True))
    旧令 = 下发指令(指令入(设备键=键, 动作="读配置", 载荷={}, 凭证指纹=旧fp))
    新令 = 下发指令(指令入(设备键=键, 动作="读配置", 载荷={}, 凭证指纹=新fp))
    验中 = 双持查验(双持查验入(设备键=键, 旧令号=旧令["令号"], 新令号=新令["令号"]))
    关 = 双持关窗(双持关窗入(设备键=键))
    旧令后 = 下发指令(指令入(设备键=键, 动作="读配置", 载荷={}, 凭证指纹=旧fp))
    验后 = 双持查验(双持查验入(设备键=键))
    return {
        "ok": True,
        "轮换": 轮,
        "窗内旧令": 旧令,
        "窗内新令": 新令,
        "查验窗内": 验中,
        "关窗": 关,
        "关窗后旧令": 旧令后,
        "查验关窗后": 验后,
    }


@api.post("/演示/入册")
def 演示入册():
    data = _读预置("预置设备")
    return 写设备(设备入(**data))


@api.post("/演示/期望")
def 演示期望():
    data = _读预置("预置期望")
    return 写期望(期望入(**data))


@api.post("/演示/上报")
def 演示上报():
    data = _读预置("预置上报")
    return 写上报(上报入(**data))


@api.post("/演示/下发")
def 演示下发():
    data = _读预置("预置指令")
    return 下发指令(指令入(**data))


@api.post("/演示/对影闭环")
def 演示对影闭环():
    """0-1：入册 → 期望/上报对齐 → 在线送达 → 断线积压 → 重连补投 → 轮换后旧证拒令。"""
    设备 = _读预置("预置设备")
    写设备(设备入(**设备))
    键 = 设备["设备键"]
    写期望(期望入(**_读预置("预置期望")))
    写上报(上报入(**_读预置("预置上报")))
    直达 = 下发指令(指令入(**_读预置("预置指令")))
    断线(断线入(设备键=键))
    积压 = 下发指令(
        指令入(设备键=键, 动作="重启模组", 载荷={"delay_sec": 3})
    )
    补 = 重连补投(断线入(设备键=键))
    轮 = 轮换凭证(轮换入(设备键=键, 新指纹="fp-rotated-01", 双持=False))
    拒 = 下发指令(
        指令入(
            设备键=键,
            动作="读配置",
            载荷={},
            凭证指纹=设备["凭证指纹"],
        )
    )
    验 = 对影验(设备键=键)
    return {
        "ok": True,
        "直达": 直达,
        "积压": 积压,
        "补投": 补,
        "轮换": 轮,
        "旧证拒令": 拒,
        "对影验": 验,
    }

@api.get("/核证/双持见证")
def 取核证_31(键: str | None = None):
    conn = 连接()
    try:
        return _见证.查现场(conn, 键)
    finally:
        conn.close()


@api.post("/核证/双持见证/巡检")
def 巡检核证_31(payload: dict | None = None):
    return _见证.巡检包(payload or {})

