"""轮换双持窗自动化：真双持双受理 / 展示双持单活跃分夹具对照。

夹具主线：开启双持轮换 → 旧指纹令 → 新指纹令 → 关窗后再旧指纹。
"""

import threading
import time

import httpx
import pytest

from app.db import 连接
from app.modules import 轮换双持窗 as 双持窗

键 = "dev-t-01"


def 入册(cl, 指纹="fp-a", 设备键=键):
    r = cl.post("/设备册", json={"设备键": 设备键, "别名": "测试机", "凭证指纹": 指纹})
    assert r.status_code == 200


def 上线(cl, 设备键=键):
    r = cl.post("/影子台/上报", json={"设备键": 设备键, "上报载荷": {}})
    assert r.status_code == 200


def 下发(cl, 指纹, 设备键=键):
    r = cl.post("/指令廊/下发", json={"设备键": 设备键, "动作": "读配置", "载荷": {}, "凭证指纹": 指纹})
    assert r.status_code == 200
    return r.json()


def 轮换(cl, 新指纹="fp-b", **kw):
    r = cl.post("/凭证轮/轮换", json={"设备键": 键, "新指纹": 新指纹, **kw})
    assert r.status_code == 200
    return r.json()


def test_真双持_窗内双受理_关窗收敛单指纹(客户端):
    入册(客户端)
    上线(客户端)
    轮 = 轮换(客户端)
    assert 轮["双持窗"]["模式"] == "真双持"
    assert 轮["旧指纹"] == "fp-a" and 轮["新指纹"] == "fp-b"

    旧令 = 下发(客户端, "fp-a")
    新令 = 下发(客户端, "fp-b")
    assert 旧令["状态"] != "拒令", "真双持窗内旧指纹令须非拒"
    assert 新令["状态"] != "拒令", "真双持窗内新指纹令须非拒"
    assert "双持窗内旧指纹受理" in 旧令["说明"]

    枚举 = 客户端.get("/双持窗").json()
    assert 枚举["窗"][0]["活跃指纹集合"] == ["fp-a", "fp-b"]
    assert 枚举["窗"][0]["状态"] == "开窗中"

    验 = 客户端.post(
        "/双持窗/查验",
        json={"设备键": 键, "旧令号": 旧令["令号"], "新令号": 新令["令号"]},
    ).json()
    assert 验["valid"] is True
    assert 验["活跃指纹集合"] == ["fp-a", "fp-b"]
    assert 验["窗截止"]
    assert 验["两次下发"]["旧指纹令"]["状态"] != "拒令"
    assert 验["两次下发"]["新指纹令"]["状态"] != "拒令"
    assert 验["探针"]["旧指纹"]["判定"] == "受理"
    assert 验["探针"]["新指纹"]["判定"] == "受理"

    关 = 客户端.post("/双持窗/关窗", json={"设备键": 键}).json()
    assert 关["ok"] is True and 关["窗"]["状态"] == "已关窗"

    for _ in range(2):  
        拒 = 下发(客户端, "fp-a")
        assert 拒["状态"] == "拒令"
        assert "不在活跃集合" in 拒["说明"]
    assert 下发(客户端, "fp-b")["状态"] != "拒令"

    验后 = 客户端.post("/双持窗/查验", json={"设备键": 键}).json()
    assert 验后["valid"] is True
    assert 验后["活跃指纹集合"] == ["fp-b"], "窗结束须收敛到单指纹"
    assert 验后["窗状态"] == "已关窗"
    assert 验后["探针"]["旧指纹"]["判定"] == "拒令"


def test_展示双持_单活跃_与真双持对照(客户端):
    r = 客户端.post("/双持窗/配置", json={"模式": "展示双持"})
    assert r.status_code == 200 and r.json()["模式"] == "展示双持"
    入册(客户端)
    上线(客户端)
    轮 = 轮换(客户端)
    assert 轮["双持窗"]["模式"] == "展示双持"

    旧令 = 下发(客户端, "fp-a")
    新令 = 下发(客户端, "fp-b")
    assert 旧令["状态"] == "拒令", "展示双持窗内旧指纹令仍拒（单活跃）"
    assert 新令["状态"] != "拒令"

    枚举 = 客户端.get("/双持窗").json()
    assert 枚举["窗"][0]["活跃指纹集合"] == ["fp-b"]
    assert 枚举["窗"][0]["状态"] == "开窗中", "展示双持仍有窗可展示"

    验 = 客户端.post("/双持窗/查验", json={"设备键": 键}).json()
    assert 验["valid"] is True
    assert 验["模式"] == "展示双持"
    assert 验["探针"]["旧指纹"]["判定"] == "拒令"
    assert 验["探针"]["新指纹"]["判定"] == "受理"

    客户端.post("/双持窗/配置", json={"模式": "真双持"})


def test_窗长零_开窗即关_旧指纹立拒(客户端):
    r = 客户端.post("/双持窗/配置", json={"窗长秒": 0})
    assert r.status_code == 200
    入册(客户端)
    轮 = 轮换(客户端)
    assert 轮["双持窗"]["开窗时"] == 轮["双持窗"]["窗止时"], "零窗长开窗即达窗止"
    拒 = 下发(客户端, "fp-a")
    assert 拒["状态"] == "拒令", "窗止瞬间旧指纹令应立即切到拒令"
    assert 下发(客户端, "fp-b")["状态"] != "拒令"
    枚举 = 客户端.get("/双持窗").json()
    assert 枚举["窗"][0]["状态"] == "已关窗"
    assert 枚举["窗"][0]["活跃指纹集合"] == ["fp-b"]


def test_到点懒收敛_写审计(客户端):
    入册(客户端)
    轮换(客户端)
    ts过去 = "2020-01-01T00:00:00Z"
    c = 连接()
    c.execute("UPDATE 双持窗 SET 窗止时=? WHERE 设备键=?", (ts过去, 键))
    c.commit()
    c.close()
    枚举 = 客户端.get("/双持窗").json()
    assert 枚举["窗"][0]["状态"] == "已关窗", "过窗止即懒收敛"
    assert 枚举["窗"][0]["关窗时"] == ts过去
    审计 = 客户端.get("/双持窗/审计").json()
    assert any(a["动作"] == "到点关窗" for a in 审计)
    assert 下发(客户端, "fp-a")["状态"] == "拒令"


def test_窗长变更写审计_与查验同票(客户端):
    r = 客户端.post("/双持窗/配置", json={"窗长秒": 1200})
    assert r.status_code == 200 and r.json()["窗长秒"] == 1200
    审计 = 客户端.get("/双持窗/审计").json()
    行们 = [a for a in 审计 if a["动作"] == "窗长变更"]
    assert 行们, "窗长变更须写审计行"
    assert "600→1200" in 行们[0]["详情"]
    入册(客户端)
    验 = 客户端.post("/双持窗/查验", json={"设备键": 键}).json()
    assert any(a["审号"] == 行们[0]["审号"] for a in 验["审计"]), "审计行与双持查验同票"


def test_枚举接口可调用(客户端):
    r = 客户端.get("/双持窗")
    assert r.status_code == 200
    体 = r.json()
    assert 体["配置"]["窗长秒"] == 600 and 体["配置"]["模式"] == "真双持"
    assert 体["窗"] == []
    入册(客户端)
    轮换(客户端)
    体 = 客户端.get("/双持窗").json()
    assert len(体["窗"]) == 1
    assert 体["窗"][0]["轮号"]


def test_对影验_双持窗内通过可解释(客户端):
    入册(客户端)
    客户端.post("/影子台/期望", json={"设备键": 键, "期望载荷": {}})
    客户端.post("/影子台/上报", json={"设备键": 键, "上报载荷": {}})
    轮换(客户端)
    验 = 客户端.get("/对影验", params={"设备键": 键}).json()
    assert 验[0]["通过"] is True, "双持窗内对影验须通过"
    assert "双持窗内" in 验[0]["说明"], "须可解释"
    assert 验[0]["双持窗"]


def test_凭证轮时间线_进入与离开双持(客户端):
    入册(客户端)
    轮换(客户端)
    行 = 客户端.get("/凭证轮").json()[0]
    assert 行["开窗时"] and 行["窗止时"], "时间线须展示进入双持"
    assert 行["窗状态"] == "开窗中"
    assert 行["关窗时"] == ""
    客户端.post("/双持窗/关窗", json={"设备键": 键})
    行 = 客户端.get("/凭证轮").json()[0]
    assert 行["窗状态"] == "已关窗" and 行["关窗时"], "时间线须展示离开双持"


def test_不一致失败闭(客户端):
    入册(客户端)
    轮换(客户端)
    c = 连接()  
    c.execute("UPDATE 设备册 SET 凭证指纹='fp-x' WHERE 设备键=?", (键,))
    c.commit()
    c.close()
    for fp in ("fp-a", "fp-b", "fp-x"):
        拒 = 下发(客户端, fp)
        assert 拒["状态"] == "拒令" and "失败闭" in 拒["说明"], f"{fp} 须失败闭"


def test_写事务并发失败闭():
    """一连接持写锁时，另一连接进写事务即失败闭，绝不读旧窗态。"""
    seed连接 = 连接()
    seed连接.isolation_level = None
    双持窗.进入写事务(seed连接)
    try:
        竞争 = 连接()
        竞争.isolation_level = None
        竞争.execute("PRAGMA busy_timeout = 0")
        with pytest.raises(双持窗.并发冲突):
            双持窗.进入写事务(竞争)
        竞争.close()
    finally:
        seed连接.execute("ROLLBACK")
        seed连接.close()


def test_演示双持闭环端点(客户端):
    r = 客户端.post("/演示/双持闭环")
    assert r.status_code == 200
    体 = r.json()
    assert 体["窗内旧令"]["状态"] != "拒令"
    assert 体["窗内新令"]["状态"] != "拒令"
    assert 体["查验窗内"]["valid"] is True
    assert 体["查验窗内"]["两次下发"]["旧指纹令"]["状态"] != "拒令"
    assert 体["关窗后旧令"]["状态"] == "拒令"
    assert 体["查验关窗后"]["活跃指纹集合"] == ["fp-dual-01"]


def test_对影闭环端点_无双持轮换旧证拒(客户端):
    r = 客户端.post("/演示/对影闭环")
    assert r.status_code == 200
    体 = r.json()
    assert 体["轮换"]["双持窗"] is None
    assert 体["旧证拒令"]["状态"] == "拒令"


def test_并发下发与关窗_无脏判(客户端):
    """关窗与下发并发：无 5xx；关窗后旧指纹令稳定拒；受理的旧令不晚于关窗秒。"""
    import socket

    import uvicorn
    from app.main import app

    入册(客户端)
    上线(客户端)
    轮换(客户端)

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    端口 = s.getsockname()[1]
    s.close()
    服务器 = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=端口, log_level="error"))
    线 = threading.Thread(target=服务器.run, daemon=True)
    线.start()
    基 = f"http://127.0.0.1:{端口}"
    for _ in range(50):
        try:
            if httpx.get(f"{基}/健康", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        raise RuntimeError("服务未起")

    错 = []
    停 = threading.Event()

    def 发令():
        while not 停.is_set():
            try:
                r = httpx.post(
                    f"{基}/指令廊/下发",
                    json={"设备键": 键, "动作": "读配置", "载荷": {}, "凭证指纹": "fp-a"},
                    timeout=5,
                )
                if r.status_code != 200:
                    错.append(r.status_code)
            except Exception as e:  
                错.append(str(e))

    线程们 = [threading.Thread(target=发令) for _ in range(3)]
    for t in 线程们:
        t.start()
    time.sleep(0.3)
    关 = httpx.post(f"{基}/双持窗/关窗", json={"设备键": 键}, timeout=5).json()
    assert 关["ok"] is True
    time.sleep(0.3)
    停.set()
    for t in 线程们:
        t.join()

    assert not 错, f"并发期出现非200: {错[:3]}"
    for _ in range(2):
        r = httpx.post(
            f"{基}/指令廊/下发",
            json={"设备键": 键, "动作": "读配置", "载荷": {}, "凭证指纹": "fp-a"},
            timeout=5,
        ).json()
        assert r["状态"] == "拒令", "关窗后旧指纹令须稳定拒"
    关窗时 = 关["窗"]["关窗时"]
    指令 = httpx.get(f"{基}/指令廊", timeout=5).json()
    服务器.should_exit = True
    线.join(timeout=5)
    受理旧 = [x for x in 指令 if x["凭证指纹"] == "fp-a" and x["状态"] != "拒令"]
    assert 受理旧, "窗内须有受理过的旧指纹令"
    for x in 受理旧:
        assert x["下发时"] <= 关窗时, "受理的旧令不得晚于关窗"
