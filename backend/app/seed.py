from datetime import datetime, timezone

from app.db import 连接

STUBS = [
    "影子冲突仲裁",
    "指令幂等键",
    "在途超时作废",
    "补投序缺口",
    "凭证宽限期",
    "期望版本钉",
    "上报晚到",
    "多端共册",
    "网关代理转发",
    "指令优先级插队",
    "离线容量闸",
    "影子部分对齐",
    "轮换双持窗",
    "补投失败隔离",
    "设备吊销涟漪",
    "遥测旁路",
    "指令回执分叉",
    "期望回滚",
    "指纹吊销清单",
    "边缘缓冲溢出",
]

建表 = """
CREATE TABLE IF NOT EXISTS 双持见证戳表 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  见证主键 TEXT NOT NULL UNIQUE,
  设备键 TEXT NOT NULL DEFAULT '',
  窗号 TEXT NOT NULL DEFAULT '',
  轮号 TEXT NOT NULL,
  集合哈希 TEXT NOT NULL DEFAULT '',
  窗截止 TEXT NOT NULL DEFAULT '',
  工单 TEXT NOT NULL DEFAULT '',
  状态 TEXT NOT NULL DEFAULT '有效',
  见证时 TEXT NOT NULL DEFAULT '',
  时刻 TEXT NOT NULL DEFAULT '',
  载荷 TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS 扩窗工单 (
  工单号 TEXT PRIMARY KEY,
  见证主键 TEXT NOT NULL,
  设备键 TEXT NOT NULL,
  窗号 TEXT NOT NULL,
  轮号 TEXT NOT NULL,
  临时指纹 TEXT NOT NULL,
  临时摘要 TEXT NOT NULL DEFAULT '',
  登记时 TEXT NOT NULL,
  到期时 TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '在册'
);

CREATE TABLE IF NOT EXISTS 设备册 (
  设备键 TEXT PRIMARY KEY,
  别名 TEXT NOT NULL,
  在线 TEXT NOT NULL DEFAULT '离线',
  凭证指纹 TEXT NOT NULL,
  入册时 TEXT NOT NULL,
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 影子台 (
  设备键 TEXT PRIMARY KEY,
  期望载荷 TEXT NOT NULL DEFAULT '{}',
  上报载荷 TEXT NOT NULL DEFAULT '{}',
  对齐态 TEXT NOT NULL DEFAULT '未齐',
  期望版 INTEGER NOT NULL DEFAULT 0,
  上报版 INTEGER NOT NULL DEFAULT 0,
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 指令廊 (
  令号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  动作 TEXT NOT NULL,
  载荷 TEXT NOT NULL DEFAULT '{}',
  状态 TEXT NOT NULL DEFAULT '在途',
  凭证指纹 TEXT NOT NULL DEFAULT '',
  下发时 TEXT NOT NULL,
  闭环时 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT '',
  见证主键 TEXT NOT NULL DEFAULT '',
  集合摘要 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 补投条 (
  条号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  令号 TEXT NOT NULL,
  序 INTEGER NOT NULL,
  状态 TEXT NOT NULL DEFAULT '积压',
  入条时 TEXT NOT NULL,
  补投时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 凭证轮 (
  轮号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  旧指纹 TEXT NOT NULL,
  新指纹 TEXT NOT NULL,
  生效时 TEXT NOT NULL,
  说明 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 双持窗 (
  窗号 TEXT PRIMARY KEY,
  设备键 TEXT NOT NULL,
  轮号 TEXT NOT NULL,
  旧指纹 TEXT NOT NULL,
  新指纹 TEXT NOT NULL,
  模式 TEXT NOT NULL DEFAULT '真双持',
  开窗时 TEXT NOT NULL,
  窗止时 TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '开窗中',
  关窗时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 双持配置 (
  键 TEXT PRIMARY KEY,
  值 TEXT NOT NULL,
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 双持审计 (
  审号 TEXT PRIMARY KEY,
  动作 TEXT NOT NULL,
  设备键 TEXT NOT NULL DEFAULT '',
  详情 TEXT NOT NULL DEFAULT '',
  发生时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  状态 TEXT NOT NULL DEFAULT '空桩'
);
"""


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _列名(c, 表: str) -> set:
    return {r["name"] for r in c.execute(f"PRAGMA table_info({表})").fetchall()}


def _迁移(c) -> None:
    """旧快照库的轻量迁移：只补列/补表，不动数据。"""
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='指令廊'").fetchone():
        列 = _列名(c, "指令廊")
        if "见证主键" not in 列:
            c.execute("ALTER TABLE 指令廊 ADD COLUMN 见证主键 TEXT NOT NULL DEFAULT ''")
        if "集合摘要" not in 列:
            c.execute("ALTER TABLE 指令廊 ADD COLUMN 集合摘要 TEXT NOT NULL DEFAULT ''")
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='双持见证戳表'").fetchone():
        列 = _列名(c, "双持见证戳表")
        for 名, 声明 in (
            ("见证主键", "TEXT NOT NULL DEFAULT ''"),
            ("设备键", "TEXT NOT NULL DEFAULT ''"),
            ("窗号", "TEXT NOT NULL DEFAULT ''"),
            ("见证时", "TEXT NOT NULL DEFAULT ''"),
        ):
            if 名 not in 列:
                c.execute(f"ALTER TABLE 双持见证戳表 ADD COLUMN {名} {声明}")


def 初始化库() -> None:
    from app.modules.轮换双持窗 import 默认窗长秒, 模式真双持
    from app.modules import 双持见证戳

    c = 连接()
    c.executescript(建表)
    _迁移(c)
    双持见证戳.初始化(c)
    c.execute("DELETE FROM 空桩")
    c.executemany(
        "INSERT INTO 空桩(名, 状态) VALUES (?, ?)",
        [(s, "已实" if s in ("轮换双持窗", "双持见证戳") else "空桩") for s in STUBS + ["双持见证戳"]],
    )
    ts = 现在()
    c.execute(
        "INSERT OR IGNORE INTO 双持配置(键,值,更新时) VALUES('窗长秒',?,?)",
        (str(默认窗长秒), ts),
    )
    c.execute(
        "INSERT OR IGNORE INTO 双持配置(键,值,更新时) VALUES('模式',?,?)",
        (模式真双持, ts),
    )
    c.commit()
    c.close()

