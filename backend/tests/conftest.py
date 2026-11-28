import os
import sys
import tempfile
from pathlib import Path


_TMP = tempfile.mkdtemp(prefix="影湾测试-")
os.environ["数据目录"] = _TMP

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app import seed
from app.db import 连接
from app.main import app

表们 = ["设备册", "影子台", "指令廊", "补投条", "凭证轮", "双持窗", "双持审计",
        "双持配置", "双持见证戳表", "扩窗工单"]


@pytest.fixture()
def 客户端():
    seed.初始化库()
    c = 连接()
    for t in 表们:
        c.execute(f"DELETE FROM {t}")
    c.commit()
    c.close()
    seed.初始化库()  
    with TestClient(app) as cl:
        yield cl
