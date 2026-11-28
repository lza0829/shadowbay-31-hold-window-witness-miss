"""双持集合见证（bf31 hold-window-witness-miss）自动化。

证据臂：集合见证表臂——扩枚前查见证表，缺行或指纹不在集合则第三枚失败；
凭证轮/双持窗不写窗哈希字段（禁止见证表与轮字段双写）。

夹具对应 fixtures/hold_third/：
- 第三枚负例：开双持抹见证打第三枚须拒，抹后「落廊」与「集合变三」可分开；
- 窗内双枚正例：新旧两枚合法令同票同见证；
- 扩枚下发抢锁：交错失败闭，无半截集合。
"""

import threading

import pytest

from app.db import 连接
from app.modules import 双持见证戳 as 见证
from app.modules import 轮换双持窗 as 双持窗

键 = "dev-hold-31"
旧 = "fp-third-old"
新 = "fp-third-new"
第三 = "fp-c"


def 入册(cl, 指纹=旧, 设备键=键):
    r = cl.post("/设备册", json={"设备键": 设备键, "别名": "第三枚机", "凭证指纹": 指纹})
    assert r.status_code == 200


def 上线(cl, 设备键=键):
    assert cl.post("/影子台/上报", json={"设备键": 设备键, "上报载荷": {}}).status_code == 200


def 下发(cl, 指纹, 设备键=键):
    r = cl.post("/指令廊/下发",
                json={"设备键": 设备键, "动作": "读配置", "载荷": {}, "凭证指纹": 指纹})
    assert r.status_code == 200
    return r.json()


def 轮换(cl, 设备键=键, 新指纹=新):
    r = cl.post("/凭证轮/轮换", json={"设备键": 设备键, "新指纹": 新指纹})
    assert r.status_code == 200
    return r.json()


def 取窗行(cl, 设备键=键):
    窗们 = cl.get("/双持窗").json()["窗"]
    return next(w for w in 窗们 if w["设备键"] == 设备键)


def test_开双持即写集合见证行_四要素齐全(客户端):
    入册(客户端)
    轮 = 轮换(客户端)
    证号 = 轮["双持窗"]["见证主键"]
    assert 证号.startswith("WIT-")
    c = 连接()
    证 = 见证.取见证(c, 见证主键=证号)
    c.close()
    assert 证 is not None
    # 轮号、活跃集合哈希、窗截止、见证时 四要素
    assert 证["轮号"] == 轮["轮号"]
    assert 证["窗截止"] == 轮["双持窗"]["窗止时"]
    assert 证["见证时"] == 轮["双持窗"]["开窗时"]
    assert 证["集合哈希"] == 见证.集合哈希([旧, 新])
    assert 证["状态"] == "有效"
    # 集合哈希按排序后指纹列表计算
    assert 见证.集合哈希([新, 旧]) == 见证.集合哈希([旧, 新])


def test_无工单第三枚裸下发_拒且回执带主键摘要(客户端):
    入册(客户端)
    轮 = 轮换(客户端)
    拒 = 下发(客户端, 第三)
    assert 拒["状态"] == "拒令"
    # 拒收回执携带见证主键与集合指纹摘要前八位
    assert 拒["见证主键"] == 轮["双持窗"]["见证主键"]
    assert len(拒["集合摘要"]) == 8
    assert 拒["集合摘要"] == 见证.摘要前八位(见证.集合哈希([旧, 新]))
    assert "第三枚" in 拒["说明"] or "见证" in 拒["说明"]


def test_窗内新旧两枚合法令_同票同见证(客户端):
    """fixtures/hold_third/窗内双枚正例：窗内双枚均受理，挂同一见证主键。"""
    入册(客户端)
    轮 = 轮换(客户端)
    旧令 = 下发(客户端, 旧)
    新令 = 下发(客户端, 新)
    assert 旧令["状态"] != "拒令" and 新令["状态"] != "拒令"
    assert 旧令["见证主键"] == 新令["见证主键"] == 轮["双持窗"]["见证主键"]
    assert len(旧令["集合摘要"]) == 8


def test_扩窗工单_集合枚举变三_第三枚可入廊(客户端):
    入册(客户端)
    轮 = 轮换(客户端)
    r = 客户端.post("/双持窗/扩窗工单", json={"设备键": 键, "临时指纹": 第三})
    assert r.status_code == 200 and r.json()["ok"] is True
    工 = r.json()
    assert 工["见证主键"] == 轮["双持窗"]["见证主键"]
    assert 工["临时指纹"] == 第三
    # 扩窗工单审计列出临时指纹摘要
    审计 = 客户端.get("/双持窗/审计").json()
    扩审 = next(a for a in 审计 if a["动作"] == "扩窗工单")
    assert 工["临时摘要"] in 扩审["详情"] and 工["工单号"] in 扩审["详情"]
    # 自动化断言集合枚举长度
    窗行 = 取窗行(客户端)
    assert len(窗行["活跃指纹集合"]) == 3
    assert 窗行["活跃指纹集合"][-1] == 第三
    令 = 下发(客户端, 第三)
    assert 令["状态"] != "拒令", "在册工单的第三枚应入廊"
    assert 令["工单号"] == 工["工单号"]
    assert 令["见证主键"] == 工["见证主键"]


def test_抹见证_落廊与集合变三可分开观测(客户端):
    """fixtures/hold_third/第三枚负例核心：抹见证后集合仍三，但第三枚令被拒。"""
    入册(客户端)
    轮 = 轮换(客户端)
    工 = 客户端.post("/双持窗/扩窗工单",
                   json={"设备键": 键, "临时指纹": 第三}).json()
    assert len(取窗行(客户端)["活跃指纹集合"]) == 3
    # 抹集合见证（工单保留）
    r = 客户端.post("/核证/双持见证/抹",
                    json={"见证主键": 轮["双持窗"]["见证主键"]})
    assert r.status_code == 200 and r.json()["ok"] is True
    # 集合是否变三：仍三（工单未动）
    assert len(取窗行(客户端)["活跃指纹集合"]) == 3, "抹见证不得回滚已登记工单"
    # 令是否落廊：第三枚直拒
    拒 = 下发(客户端, 第三)
    assert 拒["状态"] == "拒令"
    assert 拒["见证主键"] == "", "见证已抹，回执主键为空串"
    assert len(拒["集合摘要"]) == 8
    # 抹见证后再登记第三枚：须拒登
    再登 = 客户端.post("/双持窗/扩窗工单",
                      json={"设备键": 键, "临时指纹": "fp-d"})
    assert 再登.json()["ok"] is False and 再登.json()["状态"] == "拒登"
    # 原双枚仍可下发（集合内指纹不受见证抹除影响）
    assert 下发(客户端, 新)["状态"] != "拒令"


def test_邻轮见证禁止串用(客户端):
    入册(客户端)
    第一轮 = 轮换(客户端, 新指纹=新)
    客户端.post("/双持窗/扩窗工单", json={"设备键": 键, "临时指纹": 第三})
    # 再轮换：旧窗收敛、工单收回，开新一轮新见证
    第二轮 = 客户端.post("/凭证轮/轮换",
                       json={"设备键": 键, "新指纹": "fp-e"}).json()
    assert 第二轮["双持窗"]["见证主键"] != 第一轮["双持窗"]["见证主键"]
    # 旧第三枚在新轮无工单：拒
    拒 = 下发(客户端, 第三)
    assert 拒["状态"] == "拒令"
    assert 拒["见证主键"] == 第二轮["双持窗"]["见证主键"]


def test_扩窗工单到期自动收回_集合回双枚(客户端):
    入册(客户端)
    轮换(客户端)
    工 = 客户端.post("/双持窗/扩窗工单",
                   json={"设备键": 键, "临时指纹": 第三, "续秒": 1}).json()
    assert len(取窗行(客户端)["活跃指纹集合"]) == 3
    # 把工单到期时钉到过去
    c = 连接()
    c.execute("UPDATE 扩窗工单 SET 到期时=? WHERE 工单号=?",
              ("2020-01-01T00:00:00Z", 工["工单号"]))
    c.commit()
    c.close()
    窗行 = 取窗行(客户端)  # 枚举触发懒收回
    assert len(窗行["活跃指纹集合"]) == 2, "到期自动收回第三枚"
    assert 下发(客户端, 第三)["状态"] == "拒令"
    c = 连接()
    态 = c.execute("SELECT 状态 FROM 扩窗工单 WHERE 工单号=?",
                   (工["工单号"],)).fetchone()["状态"]
    c.close()
    assert 态 == "已到期"


def test_关窗收敛单指纹_第三枚随窗收回(客户端):
    入册(客户端)
    轮换(客户端)
    客户端.post("/双持窗/扩窗工单", json={"设备键": 键, "临时指纹": 第三})
    assert len(取窗行(客户端)["活跃指纹集合"]) == 3
    关 = 客户端.post("/双持窗/关窗", json={"设备键": 键}).json()
    assert 关["ok"] is True
    窗行 = 取窗行(客户端)
    assert len(窗行["活跃指纹集合"]) == 1 and 窗行["活跃指纹集合"] == [新]
    assert 下发(客户端, 第三)["状态"] == "拒令"
    assert 下发(客户端, 旧)["状态"] == "拒令"
    assert 下发(客户端, 新)["状态"] != "拒令"


def test_展示双持_不扩枚(客户端):
    客户端.post("/双持窗/配置", json={"模式": "展示双持"})
    入册(客户端)
    轮换(客户端)
    r = 客户端.post("/双持窗/扩窗工单", json={"设备键": 键, "临时指纹": 第三})
    assert r.json()["ok"] is False
    客户端.post("/双持窗/配置", json={"模式": "真双持"})


def test_重复扩枚_失败闭不产生半截集合(客户端):
    入册(客户端)
    轮换(客户端)
    assert 客户端.post("/双持窗/扩窗工单",
                      json={"设备键": 键, "临时指纹": 第三}).json()["ok"] is True
    r = 客户端.post("/双持窗/扩窗工单", json={"设备键": 键, "临时指纹": "fp-d"})
    assert r.status_code == 409, "重复扩枚须冲突失败闭"
    assert len(取窗行(客户端)["活跃指纹集合"]) == 3, "抢锁冲突不得半截扩枚"


def test_扩窗续秒超窗长_到期钳到窗截止(客户端):
    """Q3 边界：扩窗手段只重钉集合哈希，到期不得越过窗截止（自动收回）。"""
    入册(客户端)
    轮 = 轮换(客户端)
    窗止 = 轮["双持窗"]["窗止时"]
    工 = 客户端.post("/双持窗/扩窗工单",
                   json={"设备键": 键, "临时指纹": 第三, "续秒": 999999}).json()
    assert 工["ok"] is True
    assert 工["到期时"] == 窗止, "续秒超窗长时到期须钳到窗截止，不另开正确性"


def test_首单到期后_可顺序再开但不并行(客户端):
    """Q3 边界：一窗至多一张在册工单；首单到期自动收回后可再开（顺序替换，绝不并行）。"""
    入册(客户端)
    轮换(客户端)
    甲 = 客户端.post("/双持窗/扩窗工单",
                   json={"设备键": 键, "临时指纹": 第三, "续秒": 1}).json()
    assert 甲["ok"] is True
    # 甲在册时开乙：409，无第二张在册工单
    assert 客户端.post("/双持窗/扩窗工单",
                      json={"设备键": 键, "临时指纹": "fp-d"}).status_code == 409
    c = 连接()
    c.execute("UPDATE 扩窗工单 SET 到期时=? WHERE 工单号=?",
              ("2020-01-01T00:00:00Z", 甲["工单号"]))
    c.commit()
    c.close()
    取窗行(客户端)  # 触发懒收回
    # 甲已到期：可再开乙
    乙 = 客户端.post("/双持窗/扩窗工单",
                   json={"设备键": 键, "临时指纹": "fp-d"}).json()
    assert 乙["ok"] is True and 乙["工单号"] != 甲["工单号"]
    c = 连接()
    在册 = c.execute(
        "SELECT COUNT(*) n FROM 扩窗工单 WHERE 窗号=? AND 状态='在册'",
        (取窗行(客户端)["窗号"],),
    ).fetchone()["n"]
    甲态 = c.execute("SELECT 状态 FROM 扩窗工单 WHERE 工单号=?",
                    (甲["工单号"],)).fetchone()["状态"]
    c.close()
    assert 在册 == 1, "任何时刻至多一张在册工单，不并行"
    assert 甲态 == "已到期"


def test_扩窗工单可追溯_见证与审计同票(客户端):
    入册(客户端)
    轮换(客户端)
    工 = 客户端.post("/双持窗/扩窗工单",
                   json={"设备键": 键, "临时指纹": 第三}).json()
    追 = 客户端.get("/双持窗/工单/追溯", params={"工单号": 工["工单号"]}).json()
    assert 追["valid"] is True
    assert 追["工单"]["工单号"] == 工["工单号"]
    assert 追["见证"]["见证主键"] == 工["见证主键"]
    assert any(a["动作"] == "扩窗工单" and 工["工单号"] in a["详情"] for a in 追["审计"])
    # 查无此工单
    空 = 客户端.get("/双持窗/工单/追溯", params={"工单号": "EXT-不存在"}).json()
    assert 空["valid"] is False


def test_扩枚与下发抢锁_失败闭(客户端):
    """fixtures/hold_third/扩枚下发抢锁：持写锁期间扩枚抢不到锁即 409，无在册工单。"""
    入册(客户端)
    轮换(客户端)
    seed连接 = 连接()
    seed连接.isolation_level = None
    双持窗.进入写事务(seed连接)
    try:
        r = 客户端.post("/双持窗/扩窗工单",
                       json={"设备键": 键, "临时指纹": 第三})
        assert r.status_code == 409, "扩枚抢锁须失败闭"
    finally:
        seed连接.execute("ROLLBACK")
        seed连接.close()
    c = 连接()
    n = c.execute("SELECT COUNT(*) n FROM 扩窗工单 WHERE 状态='在册'").fetchone()["n"]
    c.close()
    assert n == 0, "抢锁失败不得留下工单"
    assert len(取窗行(客户端)["活跃指纹集合"]) == 2


def test_并发扩枚只有一张在册工单():
    """两线程并发扩不同第三枚：一胜一拒，绝不出现两张在册工单。"""
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as cl:
        入册(cl, 设备键="dev-hold-lock")
        上线(cl, "dev-hold-lock")
        轮换(cl, 设备键="dev-hold-lock", 新指纹="fp-lock-new")
        果 = []

        def 扩(临时):
            r = cl.post("/双持窗/扩窗工单",
                       json={"设备键": "dev-hold-lock", "临时指纹": 临时})
            果.append(r.status_code == 200 and r.json().get("ok") is True)

        ts = [threading.Thread(target=扩, args=(f"fp-lock-{i}",)) for i in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        assert sum(果) == 1, "并发扩枚只允许一张在册工单"
        c = 连接()
        n = c.execute(
            "SELECT COUNT(*) n FROM 扩窗工单 WHERE 设备键=? AND 状态='在册'",
            ("dev-hold-lock",),
        ).fetchone()["n"]
        c.close()
        assert n == 1


def test_窗长变更审计挂见证行(客户端):
    入册(客户端)
    轮 = 轮换(客户端)
    r = 客户端.post("/双持窗/配置", json={"窗长秒": 900})
    assert r.status_code == 200
    审计 = 客户端.get("/双持窗/审计").json()
    行们 = [a for a in 审计 if a["动作"] == "窗长变更"]
    assert 行们 and 轮["双持窗"]["见证主键"] in 行们[0]["详情"], "窗长变更审计只挂见证行"


def test_凭证轮时间线_进出双持同一见证行号(客户端):
    入册(客户端)
    轮 = 轮换(客户端)
    行 = 客户端.get("/凭证轮").json()[0]
    assert 行["见证主键"] == 轮["双持窗"]["见证主键"]
    客户端.post("/双持窗/关窗", json={"设备键": 键})
    行 = 客户端.get("/凭证轮").json()[0]
    # 进入/离开双持跳同一见证行号
    assert 行["见证主键"] == 轮["双持窗"]["见证主键"]


def test_核证现场_独立表_不混宽限凭证(客户端):
    入册(客户端)
    轮 = 轮换(客户端)
    客户端.post("/双持窗/扩窗工单", json={"设备键": 键, "临时指纹": 第三})
    现场 = 客户端.get("/核证/双持见证").json()
    assert 现场["kind"] == "hold-witness"
    assert 现场["证据臂"] == "集合见证表臂"
    assert 现场["表"] == "双持见证戳表"
    assert 现场["接写"] is True and 现场["valid"] is True
    assert 现场["证明"] and 现场["证明"][0]["集合哈希"]
    # 核证回轮号、集合（枚数）、工单有无、valid
    行 = next(r for r in 现场["证明"] if r["见证主键"] == 轮["双持窗"]["见证主键"])
    assert 行["轮号"] == 轮["轮号"]
    assert 行["集合枚数"] == 3
    assert 行["工单有无"] is True
    assert any(g["状态"] == "在册" and g["临时指纹"] == 第三 for g in 现场["工单"])
    # 严禁与宽限截止凭证混表：表名不含宽限字样
    assert "宽限" not in 现场["表"]


def test_凭证轮无窗哈希列_禁止双写():
    """轮窗哈希列臂互斥：本实现只在见证表存哈希，双持窗/凭证轮表无哈希字段。"""
    c = 连接()
    窗列 = {r["name"] for r in c.execute("PRAGMA table_info(双持窗)").fetchall()}
    轮列 = {r["name"] for r in c.execute("PRAGMA table_info(凭证轮)").fetchall()}
    c.close()
    assert "集合哈希" not in 窗列 and "窗哈希" not in 窗列
    assert "集合哈希" not in 轮列 and "窗哈希" not in 轮列


def test_演示第三枚端点_全链路分叉(客户端):
    r = 客户端.post("/演示/双持第三枚")
    assert r.status_code == 200
    体 = r.json()
    assert 体["无工单裸第三枚拒"]["状态"] == "拒令"
    assert 体["窗内旧令"]["状态"] != "拒令"
    assert 体["窗内新令"]["状态"] != "拒令"
    assert len(体["扩枚后集合"]) == 3
    assert 体["第三枚令"]["状态"] != "拒令"
    assert len(体["抹后集合"]) == 3, "抹见证后集合仍三"
    assert 体["抹后第三枚拒"]["状态"] == "拒令", "抹见证后令不落廊"
