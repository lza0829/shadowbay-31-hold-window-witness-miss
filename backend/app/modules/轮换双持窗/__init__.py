"""轮换双持窗：凭证轮换后的双持窗。

选定「真双持」为默认：窗内双持窗旁表同时接受新旧两枚指纹；
「展示双持」为对照模式：轮换记录展示旧新，鉴权仍只认当前单枚。

硬约束：
- 双持集合可枚举（枚举双持集合 / GET /双持窗）；
- 窗结束须收敛到单指纹（到点懒收敛 + 手动关窗，均写审计）；
- 与下发并发须失败闭（进入写事务 BEGIN IMMEDIATE，抢不到锁即拒）；
- 进入双持成功即写集合见证行（轮号、活跃集合哈希、窗截止、见证时），
  双持成功不得见证空；窗内扩枚/集合外指纹下发必须消化见证，
  无见证禁止第三枚入集合或入廊，邻轮见证禁止串用（见 双持见证戳 模块）。
"""

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from app.modules import 双持见证戳 as 见证

模式真双持 = "真双持"
模式展示双持 = "展示双持"
模式们 = (模式真双持, 模式展示双持)

默认窗长秒 = 600

开 = "开窗中"
关 = "已关窗"


class 并发冲突(Exception):
    """与下发/关窗并发抢不到写锁：失败闭。"""


def 现在dt() -> datetime:
    return datetime.now(timezone.utc)


def 格式ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def 解析ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def 进入写事务(c) -> None:
    """BEGIN IMMEDIATE：与关窗/下发互斥；抢不到锁即失败闭，绝不读旧窗态。"""
    try:
        c.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as e:
        raise 并发冲突(str(e)) from e


def 取配置(c) -> dict:
    rows = {r["键"]: r["值"] for r in c.execute("SELECT 键, 值 FROM 双持配置").fetchall()}
    return {
        "窗长秒": int(rows.get("窗长秒", 默认窗长秒)),
        "模式": rows.get("模式", 模式真双持),
    }


def 审计(c, 动作: str, 设备键: str = "", 详情: str = "", ts: str | None = None) -> dict:
    审号 = "AUD-" + uuid.uuid4().hex[:10]
    c.execute(
        "INSERT INTO 双持审计(审号,动作,设备键,详情,发生时) VALUES(?,?,?,?,?)",
        (审号, 动作, 设备键, 详情, ts or 格式ts(现在dt())),
    )
    return {"审号": 审号, "动作": 动作, "设备键": 设备键, "详情": 详情}


def 写配置(c, 窗长秒: int | None = None, 模式: str | None = None) -> dict:
    """窗长/模式变更；窗长变更必写审计行，且审计行只挂当前开窗的见证行（同票）。"""
    旧 = 取配置(c)
    ts = 格式ts(现在dt())
    if 窗长秒 is not None and int(窗长秒) != 旧["窗长秒"]:
        if int(窗长秒) < 0:
            raise ValueError("窗长秒须非负")
        c.execute(
            "INSERT INTO 双持配置(键,值,更新时) VALUES('窗长秒',?,?) "
            "ON CONFLICT(键) DO UPDATE SET 值=excluded.值,更新时=excluded.更新时",
            (str(int(窗长秒)), ts),
        )
        开窗们 = [dict(r) for r in c.execute(
            "SELECT * FROM 双持窗 WHERE 状态=? ORDER BY 开窗时", (开,)
        ).fetchall()]
        if 开窗们:
            # 窗长变更审计与见证同票：每张开窗各一条，详情挂见证主键
            for w in 开窗们:
                证 = 见证.活跃见证(c, w)
                挂 = f"·见证{证['见证主键']}" if 证 else "·无见证失败闭"
                审计(c, "窗长变更", 设备键=w["设备键"],
                     详情=f"窗长秒 {旧['窗长秒']}→{int(窗长秒)}{挂}", ts=ts)
        else:
            审计(c, "窗长变更", 详情=f"窗长秒 {旧['窗长秒']}→{int(窗长秒)}（无开窗）", ts=ts)
    if 模式 is not None and 模式 != 旧["模式"]:
        if 模式 not in 模式们:
            raise ValueError(f"模式须为 {'/'.join(模式们)}")
        c.execute(
            "INSERT INTO 双持配置(键,值,更新时) VALUES('模式',?,?) "
            "ON CONFLICT(键) DO UPDATE SET 值=excluded.值,更新时=excluded.更新时",
            (模式, ts),
        )
        审计(c, "模式变更", 详情=f"模式 {旧['模式']}→{模式}", ts=ts)
    return 取配置(c)


def _关窗行(c, 窗: dict, 关窗时: str, 动作: str, 详情: str) -> dict:
    # 关窗即收回窗内扩窗工单：第三枚临时指纹随窗失效，集合收敛回原枚
    工们 = 见证.收回窗内工单(c, 窗)
    if 工们:
        详情 += "·收回扩窗工单" + ",".join(g["工单号"] for g in 工们)
    c.execute("UPDATE 双持窗 SET 状态=?, 关窗时=? WHERE 窗号=?", (关, 关窗时, 窗["窗号"]))
    审计(c, 动作, 设备键=窗["设备键"], 详情=详情, ts=关窗时)
    窗 = dict(窗)
    窗["状态"] = 关
    窗["关窗时"] = 关窗时
    return 窗


def 当前窗(c, 设备键: str, ts: str | None = None) -> dict | None:
    """取开窗中的窗；到点即懒收敛（关窗写审计），保证窗结束收敛到单指纹。"""
    ts = ts or 格式ts(现在dt())
    r = c.execute(
        "SELECT * FROM 双持窗 WHERE 设备键=? AND 状态=? ORDER BY 开窗时 DESC LIMIT 1",
        (设备键, 开),
    ).fetchone()
    if r and ts >= r["窗止时"]:
        _关窗行(c, dict(r), r["窗止时"], "到点关窗", f"窗止 {r['窗止时']} 收敛单指纹 {r['新指纹']}")
        return None
    return dict(r) if r else None


def 开窗(c, 设备键: str, 轮号: str, 旧指纹: str, 新指纹: str,
        窗长秒: int | None = None, 模式: str | None = None) -> dict:
    """轮换生效即开窗；再轮换先把旧窗收敛到单指纹。"""
    配 = 取配置(c)
    长 = 配["窗长秒"] if 窗长秒 is None else int(窗长秒)
    式 = 配["模式"] if 模式 is None else 模式
    if 式 not in 模式们:
        raise ValueError(f"模式须为 {'/'.join(模式们)}")
    if 长 < 0:
        raise ValueError("窗长秒须非负")
    旧窗 = 当前窗(c, 设备键)
    if 旧窗:
        _关窗行(c, 旧窗, 格式ts(现在dt()), "再轮换收敛", f"新轮换 {轮号} 开窗，旧窗 {旧窗['窗号']} 收敛")
    开窗ts = 格式ts(现在dt())
    窗止ts = 格式ts(解析ts(开窗ts) + timedelta(seconds=长))
    窗号 = "WIN-" + uuid.uuid4().hex[:10]
    c.execute(
        "INSERT INTO 双持窗(窗号,设备键,轮号,旧指纹,新指纹,模式,开窗时,窗止时,状态) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (窗号, 设备键, 轮号, 旧指纹, 新指纹, 式, 开窗ts, 窗止ts, 开),
    )
    审计(c, "开窗", 设备键, f"轮号{轮号} {式} 旧{旧指纹} 新{新指纹} 窗长{长}s 止{窗止ts}", ts=开窗ts)
    # 进入双持成功即写集合见证行（同票同事务）：双持成功不得见证空
    入窗集合 = [旧指纹, 新指纹] if 式 == 模式真双持 else [新指纹]
    见证主键 = 见证.登记证明(
        c, 设备键=设备键, 窗号=窗号, 轮号=轮号, 活跃集合=入窗集合,
        窗截止=窗止ts, 见证时=开窗ts,
    )
    return {
        "窗号": 窗号, "设备键": 设备键, "轮号": 轮号, "旧指纹": 旧指纹, "新指纹": 新指纹,
        "模式": 式, "开窗时": 开窗ts, "窗止时": 窗止ts, "状态": 开, "关窗时": "",
        "见证主键": 见证主键,
        "集合哈希": 见证.集合哈希(入窗集合),
    }


def 关窗(c, 设备键: str, 原因: str = "手动关窗", ts: str | None = None) -> dict | None:
    """立即关窗：关窗瞬间旧指纹令即切到拒令。"""
    ts = ts or 格式ts(现在dt())
    窗 = 当前窗(c, 设备键, ts)
    if not 窗:
        return None
    return _关窗行(c, 窗, ts, "关窗", 原因)


def 活跃指纹集合(c, 设备键: str, 在册指纹: str, ts: str | None = None) -> tuple[list, dict | None]:
    """物化的双持集合：真双持=[旧,新(,临时第三枚)]；展示双持=[新]；无窗=[在册]。

    扩窗工单在册且未到期时，第三枚临时指纹进入枚举集合（自动断言长度可核）；
    到期工单懒收回，集合回到双枚。
    """
    窗 = 当前窗(c, 设备键, ts)
    if not 窗:
        return [在册指纹], None
    if 窗["模式"] == 模式真双持:
        集合 = [窗["旧指纹"], 窗["新指纹"]]
    else:
        集合 = [窗["新指纹"]]
    见证.懒收工单(c, 窗, ts)
    工 = c.execute(
        "SELECT 临时指纹 FROM 扩窗工单 WHERE 窗号=? AND 状态=? ORDER BY 登记时 DESC LIMIT 1",
        (窗["窗号"], 见证.工单在册),
    ).fetchone()
    if 工 and 工["临时指纹"] not in 集合:
        集合.append(工["临时指纹"])
    return 集合, 窗


def 受理判定(c, 设备行, 指纹: str, ts: str | None = None) -> tuple[bool, str, dict]:
    """下发鉴权：指纹须在活跃集合；窗数据与在册不一致时失败闭。

    枚举集合（含在册工单的临时第三枚）与鉴权路径分开：
    窗内旧/新基枚可直接受理；仅靠扩窗工单进入集合的第三枚必须过集合见证闸口——
    无有效见证/邻轮串用/无在册工单即拒，回执携带见证主键与集合摘要前八位。
    故抹见证后枚举仍三，但第三枚令不落廊（落廊与集合变三可分开观测）。
    返回 (受理, 说明, 见证据)；见证据含 见证主键/集合摘要/工单号。
    """
    在册 = 设备行["凭证指纹"]
    集合, 窗 = 活跃指纹集合(c, 设备行["设备键"], 在册, ts)
    if 窗 and 窗["新指纹"] != 在册:
        return False, f"双持窗{窗['窗号']}与在册指纹不一致·失败闭", {}
    # 鉴权基枚：不含工单临时枚的窗内旧/新（展示双持仅新枚）
    基枚 = [窗["旧指纹"], 窗["新指纹"]] if 窗 and 窗["模式"] == 模式真双持 else (
        [窗["新指纹"]] if 窗 else [在册]
    )
    if not 窗:
        if 指纹 == 在册:
            return True, "", {}
        return False, f"凭证指纹不在活跃集合{集合}·无开窗", {}
    if 指纹 in 基枚:
        证 = 见证.活跃见证(c, 窗)
        据 = {"见证主键": 证["见证主键"] if 证 else "",
              "集合摘要": 见证.摘要前八位(证["集合哈希"]) if 证 else ""}
        if 窗["模式"] == 模式真双持 and 指纹 == 窗["旧指纹"]:
            return True, f"双持窗内旧指纹受理（至{窗['窗止时']}）", 据
        return True, "", 据
    # 非基枚（含集合外/工单临时枚）：第三枚闸口消化集合见证
    try:
        闸 = 见证.第三枚闸口(c, 窗, 集合, 指纹, ts)
    except 见证.见证缺失 as e:
        return False, e.说明, {"见证主键": e.见证主键, "集合摘要": e.集合摘要}
    return True, 闸["说明"], {"见证主键": 闸["见证主键"],
                          "集合摘要": 闸["集合摘要"], "工单号": 闸["工单号"]}


def 枚举双持集合(c, ts: str | None = None) -> list[dict]:
    """双持集合枚举接口的物化视图：每窗一行，含活跃指纹集合；过期窗懒收敛。"""
    rows = [dict(r) for r in c.execute("SELECT * FROM 双持窗 ORDER BY 开窗时 DESC").fetchall()]
    for r in rows:
        d = c.execute("SELECT 凭证指纹 FROM 设备册 WHERE 设备键=?", (r["设备键"],)).fetchone()
        在册 = d["凭证指纹"] if d else ""
        if r["状态"] == 开:
            窗 = 当前窗(c, r["设备键"], ts)
            if 窗 and 窗["窗号"] == r["窗号"]:
                基础 = [r["旧指纹"], r["新指纹"]] if r["模式"] == 模式真双持 else [r["新指纹"]]
                见证.懒收工单(c, 窗, ts)
                工 = c.execute(
                    "SELECT 临时指纹 FROM 扩窗工单 WHERE 窗号=? AND 状态=? "
                    "ORDER BY 登记时 DESC LIMIT 1",
                    (r["窗号"], 见证.工单在册),
                ).fetchone()
                if 工 and 工["临时指纹"] not in 基础:
                    基础.append(工["临时指纹"])
                r["活跃指纹集合"] = 基础
                证 = 见证.活跃见证(c, 窗)
                r["见证主键"] = 证["见证主键"] if 证 else ""
                r["集合哈希"] = 证["集合哈希"] if 证 else ""
                continue
            r["状态"] = 关
            r["关窗时"] = r["窗止时"]
        r["活跃指纹集合"] = [在册]
        证 = 见证.取见证(c, 窗号=r["窗号"])
        r["见证主键"] = 证["见证主键"] if 证 else ""
        r["集合哈希"] = 证["集合哈希"] if 证 else ""
    return rows


def 查验(c, 设备键: str, 旧令号: str | None = None, 新令号: str | None = None) -> dict:
    """双持查验：活跃指纹集合、窗截止、两次下发状态、valid；审计同票。"""
    d = c.execute("SELECT * FROM 设备册 WHERE 设备键=?", (设备键,)).fetchone()
    if not d:
        return {"设备键": 设备键, "valid": False, "说明": ["设备不在册"]}
    在册 = d["凭证指纹"]
    集合, 窗 = 活跃指纹集合(c, 设备键, 在册)
    最近窗 = c.execute(
        "SELECT * FROM 双持窗 WHERE 设备键=? ORDER BY 开窗时 DESC LIMIT 1", (设备键,)
    ).fetchone()
    配 = 取配置(c)
    说明 = []
    valid = True
    见证行 = None
    if 窗:
        if 窗["新指纹"] != 在册:
            valid = False
            说明.append("窗新指纹与在册不一致·失败闭")
        if 窗["模式"] == 模式真双持 and not {窗["旧指纹"], 窗["新指纹"]} <= set(集合):
            valid = False
            说明.append("真双持集合未含新旧两枚")
        if 窗["模式"] == 模式展示双持 and 集合 != [窗["新指纹"]]:
            valid = False
            说明.append("展示双持应单活跃")
        见证行 = 见证.活跃见证(c, 窗)
        if not 见证行:
            valid = False
            说明.append("缺有效集合见证·双持成功不得见证空")
        elif 见证行["轮号"] != 窗["轮号"]:
            valid = False
            说明.append("见证轮号与窗轮号不符·邻轮见证禁止串用")
        elif 见证行["集合哈希"] != 见证.集合哈希(集合):
            valid = False
            说明.append("见证集合哈希与活跃集合不符")
        说明.append(f"开窗中·{窗['模式']}·活跃{集合}·止{窗['窗止时']}")
    else:
        if 集合 != [在册]:
            valid = False
            说明.append("未收敛到单指纹")
        else:
            说明.append(f"已收敛单指纹 {在册}")
    探针 = {}
    参照 = 窗 or (dict(最近窗) if 最近窗 else None)
    if 参照:
        for 名, fp in (("旧指纹", 参照["旧指纹"]), ("新指纹", 参照["新指纹"])):
            ok, 由, _据 = 受理判定(c, d, fp)
            探针[名] = {"指纹": fp, "判定": "受理" if ok else "拒令", "说明": 由}
    else:
        ok, 由, _据 = 受理判定(c, d, 在册)
        探针["在册指纹"] = {"指纹": 在册, "判定": "受理" if ok else "拒令", "说明": 由}
    两次 = {}
    for 名, 令号 in (("旧指纹令", 旧令号), ("新指纹令", 新令号)):
        if 令号:
            r = c.execute(
                "SELECT 令号,状态,凭证指纹,说明 FROM 指令廊 WHERE 令号=?", (令号,)
            ).fetchone()
            两次[名] = dict(r) if r else {"令号": 令号, "状态": "查无此令"}
    审们 = [
        dict(r)
        for r in c.execute(
            "SELECT * FROM 双持审计 WHERE 设备键 IN(?, '') ORDER BY 发生时 DESC, 审号 DESC LIMIT 5",
            (设备键,),
        ).fetchall()
    ]
    return {
        "设备键": 设备键,
        "模式": 窗["模式"] if 窗 else 配["模式"],
        "窗状态": 开 if 窗 else (关 if 最近窗 else "无窗"),
        "活跃指纹集合": 集合,
        "窗截止": 窗["窗止时"] if 窗 else None,
        "见证主键": 见证行["见证主键"] if 见证行 else "",
        "集合哈希": 见证行["集合哈希"] if 见证行 else "",
        "集合摘要": 见证.摘要前八位(见证行["集合哈希"]) if 见证行 else "",
        "工单": 见证.列工单(c, 设备键)[:5] if 窗 else [],
        "探针": 探针,
        "两次下发": 两次,
        "审计": 审们,
        "valid": valid,
        "说明": 说明,
    }

