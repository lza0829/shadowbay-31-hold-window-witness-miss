"""双持见证戳：双持窗集合见证（hold-window-witness）。

进入真双持/展示双持成功时，在本模块的「集合见证表」写一行集合见证
（轮号、活跃集合哈希、窗截止、见证时），与开窗同票同事务。
窗内任何「扩枚」（扩窗工单登记第三枚临时指纹）或集合外指纹下发，
鉴权闸口必须先消化本见证：

- 无见证行 / 见证空：第三枚禁止入集合、禁止入廊（失败闭）；
- 邻轮见证禁止串用：见证轮号须与当前活跃窗轮号一致；
- 抹掉见证后再登记第三枚/再下发，均须可观测地区分：
  集合是否变三（取决于工单是否在册）与令是否落廊（取决于闸口）。

证据臂（二选一，本实现取集合见证表臂）：
  扩枚前查见证表，缺行或指纹不在集合则第三枚失败；
  凭证轮/双持窗不另设不可变窗哈希列——禁止见证表与轮字段双写。
本模块表结构独立，严禁复用「凭证宽限期」凭证表，二者不混表。
"""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

# 见证行状态
见证有效 = "有效"
见证抹除 = "已抹除"
# 工单状态
工单在册 = "在册"
工单收回 = "已收回"
工单到期 = "已到期"

前缀_见证 = "WIT-"
前缀_工单 = "EXT-"


def 现在dt() -> datetime:
    return datetime.now(timezone.utc)


def 格式ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def 解析ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def 表名() -> str:
    return "双持见证戳表"


def 工单表名() -> str:
    return "扩窗工单"


def 集合哈希(指纹列表: list[str]) -> str:
    """集合见证哈希：排序后的指纹列表计算（集合无序，先排序再拼接哈希）。"""
    序 = sorted(指纹列表)
    return "sha256:" + hashlib.sha256("|".join(序).encode("utf-8")).hexdigest()


def 摘要前八位(哈希值: str) -> str:
    """集合指纹摘要前八位（拒令回执与拒令引用的集合哈希前缀）：取哈希体前 8 位十六进制。"""
    体 = (哈希值 or "").split(":", 1)[-1]
    return 体[:8]


def 初始化(conn) -> None:
    """独立表结构：不与凭证宽限期凭证表同构、不同表。"""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 双持见证戳表 ("
        "编号 INTEGER PRIMARY KEY AUTOINCREMENT, "
        "见证主键 TEXT NOT NULL UNIQUE, "
        "设备键 TEXT NOT NULL DEFAULT '', "
        "窗号 TEXT NOT NULL DEFAULT '', "
        "轮号 TEXT NOT NULL, "
        "集合哈希 TEXT NOT NULL, "
        "窗截止 TEXT NOT NULL, "
        "工单 TEXT NOT NULL DEFAULT '', "
        "状态 TEXT NOT NULL DEFAULT '有效', "
        "见证时 TEXT NOT NULL, "
        "时刻 TEXT NOT NULL DEFAULT '', "
        "载荷 TEXT NOT NULL DEFAULT '{}')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 扩窗工单 ("
        "工单号 TEXT PRIMARY KEY, "
        "见证主键 TEXT NOT NULL, "
        "设备键 TEXT NOT NULL, "
        "窗号 TEXT NOT NULL, "
        "轮号 TEXT NOT NULL, "
        "临时指纹 TEXT NOT NULL, "
        "临时摘要 TEXT NOT NULL, "
        "登记时 TEXT NOT NULL, "
        "到期时 TEXT NOT NULL, "
        "状态 TEXT NOT NULL DEFAULT '在册')"
    )


# ---------- 见证行 ----------

def 登记证明(conn, 设备键: str, 窗号: str, 轮号: str, 活跃集合: list[str],
             窗截止: str, 见证时: str | None = None) -> str:
    """进入双持成功时写集合见证行；同票同事务，禁止见证空。

    一窗一行：同窗号已存在有效见证则直接复用其主键（重入不另开）。
    """
    ts = 见证时 or 格式ts(现在dt())
    已有 = conn.execute(
        "SELECT 见证主键 FROM 双持见证戳表 WHERE 窗号=? AND 状态=?",
        (窗号, 见证有效),
    ).fetchone()
    if 已有:
        return 已有["见证主键"]
    主键 = 前缀_见证 + uuid.uuid4().hex[:10]
    conn.execute(
        "INSERT INTO 双持见证戳表"
        "(见证主键,设备键,窗号,轮号,集合哈希,窗截止,工单,状态,见证时,时刻) "
        "VALUES(?,?,?,?,?,?, '', ?, ?, ?)",
        (主键, 设备键, 窗号, 轮号, 集合哈希(活跃集合), 窗截止, 见证有效, ts, ts),
    )
    return 主键


def 取见证(conn, 见证主键: str | None = None, 轮号: str | None = None,
           窗号: str | None = None) -> dict | None:
    sql = "SELECT * FROM 双持见证戳表 WHERE 1=1"
    参: list = []
    if 见证主键:
        sql += " AND 见证主键=?"
        参.append(见证主键)
    if 轮号:
        sql += " AND 轮号=?"
        参.append(轮号)
    if 窗号:
        sql += " AND 窗号=?"
        参.append(窗号)
    sql += " ORDER BY 编号 DESC LIMIT 1"
    r = conn.execute(sql, 参).fetchone()
    return dict(r) if r else None


def 活跃见证(conn, 窗: dict) -> dict | None:
    """取当前活跃窗的有效见证；邻轮/已抹除/缺行一律返回 None（失败闭）。"""
    r = conn.execute(
        "SELECT * FROM 双持见证戳表 WHERE 窗号=? AND 轮号=? AND 状态=? LIMIT 1",
        (窗["窗号"], 窗["轮号"], 见证有效),
    ).fetchone()
    return dict(r) if r else None


def 抹见证(conn, 见证主键: str) -> bool:
    """抹集合见证：只改见证状态，不动工单与集合——使「落廊」与「集合变三」可分开观测。"""
    r = conn.execute(
        "UPDATE 双持见证戳表 SET 状态=? WHERE 见证主键=? AND 状态=?",
        (见证抹除, 见证主键, 见证有效),
    )
    return r.rowcount > 0


def _重钉集合哈希(conn, 见证主键: str, 集合: list[str]) -> None:
    """扩窗只允许重钉集合哈希，不得另开第二正确性、不得双写轮字段。"""
    conn.execute(
        "UPDATE 双持见证戳表 SET 集合哈希=? WHERE 见证主键=?",
        (集合哈希(集合), 见证主键),
    )


# ---------- 扩窗工单（第三枚临时指纹） ----------

def 登记扩窗工单(conn, 窗: dict, 活跃集合: list[str], 临时指纹: str,
                 续秒: int | None = None, ts: str | None = None) -> dict:
    """扩枚：在双持窗内登记第三枚临时指纹。

    硬约束：
    - 必须存在当前轮有效集合见证，否则失败闭（无见证禁止第三枚入集合）；
    - 临时指纹不得与窗内旧/新枚重复（必须是真「第三枚」）；
    - 一窗至多一张在册工单（扩枚与下发交错失败闭，不产生半截集合）；
    - 到期时不得超过窗截止，到期自动收回第三枚。
    """
    now = 解析ts(ts) if ts else 现在dt()
    ts = 格式ts(now)
    见证 = 活跃见证(conn, 窗)
    if not 见证:
        raise 见证缺失(
            f"轮号{窗['轮号']}缺有效集合见证·禁止第三枚入集合",
            见证主键="",
            集合摘要=摘要前八位(集合哈希(活跃集合)),
        )
    if 临时指纹 in (窗["旧指纹"], 窗["新指纹"]):
        raise 见证缺失("临时指纹与窗内旧/新枚重复·非第三枚",
                     见证主键=见证["见证主键"], 集合摘要=摘要前八位(见证["集合哈希"]))
    在册 = conn.execute(
        "SELECT 1 FROM 扩窗工单 WHERE 窗号=? AND 状态=?", (窗["窗号"], 工单在册)
    ).fetchone()
    if 在册:
        raise 工单冲突(f"窗{窗['窗号']}已有在册扩窗工单·禁止重复扩枚")
    截止 = 解析ts(窗["窗止时"])
    默续 = int((截止 - now).total_seconds())
    续 = 默续 if 续秒 is None else int(续秒)
    if 续 <= 0:
        raise 见证缺失("窗已到截止·扩窗工单无可续时长",
                     见证主键=见证["见证主键"], 集合摘要=摘要前八位(见证["集合哈希"]))
    到期 = min(now + timedelta(seconds=续), 截止)
    工单号 = 前缀_工单 + uuid.uuid4().hex[:10]
    conn.execute(
        "INSERT INTO 扩窗工单"
        "(工单号,见证主键,设备键,窗号,轮号,临时指纹,临时摘要,登记时,到期时,状态) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (工单号, 见证["见证主键"], 窗["设备键"], 窗["窗号"], 窗["轮号"],
         临时指纹, 摘要前八位(集合哈希([临时指纹])), ts, 格式ts(到期), 工单在册),
    )
    扩集合 = list(活跃集合) + [临时指纹]
    _重钉集合哈希(conn, 见证["见证主键"], 扩集合)
    conn.execute(
        "UPDATE 双持见证戳表 SET 工单=? WHERE 见证主键=?",
        (工单号, 见证["见证主键"]),
    )
    return {
        "工单号": 工单号, "见证主键": 见证["见证主键"], "设备键": 窗["设备键"],
        "窗号": 窗["窗号"], "轮号": 窗["轮号"], "临时指纹": 临时指纹,
        "临时摘要": 摘要前八位(集合哈希([临时指纹])),
        "登记时": ts, "到期时": 格式ts(到期), "状态": 工单在册,
        "集合哈希": 集合哈希(扩集合),
    }


def 懒收工单(conn, 窗: dict, ts: str | None = None) -> list[str]:
    """到期自动收回第三枚：到点的在册工单打回已到期，集合哈希重钉回原双枚。"""
    now = 解析ts(ts) if ts else 现在dt()
    到期们 = [
        dict(r) for r in conn.execute(
            "SELECT * FROM 扩窗工单 WHERE 窗号=? AND 状态=? ORDER BY 登记时",
            (窗["窗号"], 工单在册),
        ).fetchall()
        if now >= 解析ts(r["到期时"])
    ]
    for 工 in 到期们:
        conn.execute(
            "UPDATE 扩窗工单 SET 状态=? WHERE 工单号=?", (工单到期, 工["工单号"])
        )
        见证 = 取见证(conn, 见证主键=工["见证主键"])
        if 见证 and 见证["状态"] == 见证有效:
            原集合 = [窗["旧指纹"], 窗["新指纹"]] if 窗["模式"] == "真双持" else [窗["新指纹"]]
            _重钉集合哈希(conn, 见证["见证主键"], 原集合)
            conn.execute(
                "UPDATE 双持见证戳表 SET 工单='' WHERE 见证主键=?",
                (见证["见证主键"],),
            )
    return [工["工单号"] for 工 in 到期们]


def 收回窗内工单(conn, 窗: dict, 结局: str = 工单收回) -> list[dict]:
    """关窗/再轮换收敛：无条件收回窗内在册工单，第三枚随之失效。"""
    工们 = [
        dict(r) for r in conn.execute(
            "SELECT * FROM 扩窗工单 WHERE 窗号=? AND 状态=?", (窗["窗号"], 工单在册)
        ).fetchall()
    ]
    for 工 in 工们:
        conn.execute(
            "UPDATE 扩窗工单 SET 状态=? WHERE 工单号=?", (结局, 工["工单号"])
        )
        见证 = 取见证(conn, 见证主键=工["见证主键"])
        if 见证 and 见证["状态"] == 见证有效:
            原集合 = [窗["旧指纹"], 窗["新指纹"]] if 窗["模式"] == "真双持" else [窗["新指纹"]]
            _重钉集合哈希(conn, 见证["见证主键"], 原集合)
            conn.execute(
                "UPDATE 双持见证戳表 SET 工单='' WHERE 见证主键=?",
                (见证["见证主键"],),
            )
    return 工们


def 列工单(conn, 设备键: str | None = None) -> list[dict]:
    if 设备键:
        rows = conn.execute(
            "SELECT * FROM 扩窗工单 WHERE 设备键=? ORDER BY 登记时 DESC", (设备键,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM 扩窗工单 ORDER BY 登记时 DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]


def 追溯工单(conn, 工单号: str) -> dict:
    """一张扩窗工单可追溯到集合见证与双持审计（工单→见证→审计同票链路）。"""
    工 = conn.execute("SELECT * FROM 扩窗工单 WHERE 工单号=?", (工单号,)).fetchone()
    if not 工:
        return {"工单号": 工单号, "valid": False, "说明": ["查无此工单"]}
    工 = dict(工)
    证 = 取见证(conn, 见证主键=工["见证主键"])
    说明 = []
    valid = bool(证)
    if not 证:
        说明.append("工单引用的集合见证缺失")
    elif 证["轮号"] != 工["轮号"] or 证["窗号"] != 工["窗号"]:
        valid = False
        说明.append("工单与见证的轮号/窗号不符·邻轮禁止串用")
    审 = [
        dict(r) for r in conn.execute(
            "SELECT 审号,动作,设备键,详情,发生时 FROM 双持审计 "
            "WHERE 设备键=? AND (详情 LIKE ? OR 详情 LIKE ?) "
            "ORDER BY 发生时 DESC, 审号 DESC",
            (工["设备键"], f"%{工单号}%", f"%{工['见证主键']}%"),
        ).fetchall()
    ]
    挂审计 = any(工单号 in a["详情"] and "扩窗工单" in a["动作"] for a in 审)
    if not 挂审计:
        valid = False
        说明.append("缺扩窗工单审计行")
    return {
        "工单号": 工单号,
        "valid": valid,
        "工单": 工,
        "见证": 证,
        "审计": 审,
        "说明": 说明 or ["工单→见证→审计链路完整"],
    }


# ---------- 第三枚鉴权闸口 ----------

class 见证缺失(Exception):
    """缺有效集合见证：第三枚失败闭。"""

    def __init__(self, 说明: str, 见证主键: str = "", 集合摘要: str = ""):
        super().__init__(说明)
        self.说明 = 说明
        self.见证主键 = 见证主键
        self.集合摘要 = 集合摘要


class 工单冲突(Exception):
    """扩枚与下发/重复扩枚抢锁冲突：失败闭。"""


def 第三枚闸口(conn, 窗: dict, 活跃集合: list[str], 指纹: str,
               ts: str | None = None) -> dict:
    """集合外指纹（第三枚）鉴权：消化集合见证与扩窗工单。

    返回 {受理, 见证主键, 集合摘要, 工单号, 说明}；
    无见证/邻轮串用/工单失效一律失败闭，回执带见证主键与集合摘要前八位。
    """
    now = 解析ts(ts) if ts else 现在dt()
    ts = 格式ts(now)
    懒收工单(conn, 窗, ts)
    见证 = 活跃见证(conn, 窗)
    if not 见证:
        # 抹见证/缺行/邻轮串用：见证主键给空串，摘要按当前活跃集合现算
        raise 见证缺失(
            f"无有效集合见证·禁止第三枚指纹入廊（轮号{窗['轮号']}）",
            见证主键="",
            集合摘要=摘要前八位(集合哈希(活跃集合)),
        )
    工 = conn.execute(
        "SELECT * FROM 扩窗工单 WHERE 见证主键=? AND 临时指纹=? AND 状态=? LIMIT 1",
        (见证["见证主键"], 指纹, 工单在册),
    ).fetchone()
    if not 工:
        raise 见证缺失(
            "集合外指纹无在册扩窗工单·第三枚拒令",
            见证主键=见证["见证主键"],
            集合摘要=摘要前八位(见证["集合哈希"]),
        )
    if now >= 解析ts(工["到期时"]):
        raise 见证缺失(
            f"扩窗工单{工['工单号']}已到期收回·第三枚拒令",
            见证主键=见证["见证主键"],
            集合摘要=摘要前八位(见证["集合哈希"]),
        )
    return {
        "受理": True, "见证主键": 见证["见证主键"],
        "集合摘要": 摘要前八位(见证["集合哈希"]),
        "工单号": 工["工单号"], "说明": f"扩窗工单{工['工单号']}临时指纹受理（至{工['到期时']}）",
    }


# ---------- 核证现场 ----------

def 查现场(conn, 键: str | None = None) -> dict:
    """双持见证台：集合见证行 + 扩窗工单 + 校验 valid，禁止与宽限截止凭证混表。

    核证回：轮号、集合（哈希+枚数）、工单有无、valid。
    """
    if 键:
        证明 = [dict(r) for r in conn.execute(
            "SELECT * FROM 双持见证戳表 WHERE 设备键=? ORDER BY 编号 DESC LIMIT 40", (键,)
        ).fetchall()]
        工单 = [dict(r) for r in conn.execute(
            "SELECT * FROM 扩窗工单 WHERE 设备键=? ORDER BY 登记时 DESC LIMIT 40", (键,)
        ).fetchall()]
    else:
        证明 = [dict(r) for r in conn.execute(
            "SELECT * FROM 双持见证戳表 ORDER BY 编号 DESC LIMIT 40"
        ).fetchall()]
        工单 = [dict(r) for r in conn.execute(
            "SELECT * FROM 扩窗工单 ORDER BY 登记时 DESC LIMIT 40"
        ).fetchall()]
    valid = True
    说明 = []
    for r in 证明:
        if r["状态"] == 见证有效 and not r["见证时"]:
            valid = False
            说明.append(f"见证{r['见证主键']}见证时为空")
        if r["状态"] == 见证有效 and not r["集合哈希"]:
            valid = False
            说明.append(f"见证{r['见证主键']}集合哈希为空")
        # 工单有无 + 集合枚数：只读本模块工单与双持窗表，不引入模块循环依赖
        工数 = conn.execute(
            "SELECT COUNT(*) n FROM 扩窗工单 WHERE 见证主键=? AND 状态=?",
            (r["见证主键"], 工单在册),
        ).fetchone()["n"]
        r["工单有无"] = 工数 > 0
        w = conn.execute(
            "SELECT 模式, 状态 FROM 双持窗 WHERE 窗号=?", (r["窗号"],)
        ).fetchone()
        if w and w["状态"] == "开窗中":
            基枚数 = 2 if w["模式"] == "真双持" else 1
            r["集合枚数"] = 基枚数 + 工数
        else:
            # 关窗后收敛单指纹（可核）
            r["集合枚数"] = 1
    return {
        "证明": 证明,
        "工单": 工单,
        "闸口": "第三枚指纹放行",
        "接写": True,
        "nn": "31",
        "kind": "hold-witness",
        "证据臂": "集合见证表臂",
        "表": 表名(),
        "valid": valid,
        "说明": 说明,
    }


def 巡检包(payload: dict | None = None) -> dict:
    base = {
        "kind": "hold-witness",
        "nn": "31",
        "linked": True,
        "enforce": True,
        "证据臂": "集合见证表臂",
        "表": 表名(),
    }
    if payload:
        base.update(payload)
    return base

