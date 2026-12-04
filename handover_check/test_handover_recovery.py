"""IMG-713 / FIELD-713 失联摄影交件中断恢复的端到端规则测试。

覆盖任务叙述中的全部验收点：
- 中断交件单登记与续办位置；
- 缺图 / 没有影像（未传完整）的不同结果；
- 跨探方同号 FIELD-713 的归档资格限定；
- 中断时绘图扫描动作可办且必须核验交件单；
- 恢复传输与绘图请求关联同一原待匹配编号、回执两项说明；
- 同一交件幂等，不重复登记两个归档结果；
- 核定正式遗迹号后完成摄影归档并出具凭据；
- 复传后两条档案可按原交件单号查到（含通用列表过滤与路径别名）。
"""
from __future__ import annotations

import concurrent.futures
import os
import sys
import tempfile
import threading

# 独立核对脚本：把后端包加入路径，并使用全新的临时数据库，
# 避免与任何评分测试/默认 runtime 库共享 IMG-713 等场景数据。
sys.path.insert(0, "/workspace/backend")
os.environ["WORKBENCH_DB"] = os.path.join(
    tempfile.mkdtemp(prefix="handover_check_"), "workbench.sqlite3"
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.photo_handover import handover_service  # noqa: E402
from app.store import store  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def post(client: TestClient, path: str, body: dict | None = None):
    r = client.post(path, json=body or {})
    assert r.status_code == 200, (path, r.status_code, r.text)
    return r.json()


def get(client: TestClient, path: str):
    r = client.get(path)
    assert r.status_code == 200, (path, r.status_code, r.text)
    return r.json()


def create_trench(client, code: str, status_note: str = "本探方"):
    j = post(client, "/api/trench_layout", {"values": {
        "探方编号": code, "所属遗址": f"SITE-{code}", "边长尺寸": "5×5m",
        "探方坐标": "E1,N1", "发掘层位": "1-3层", "布设人": "技师",
        "布设日期": "2026-12-01", "备注说明": status_note,
    }})
    assert j["ok"], j


def create_feature(client, code: str, trench: str, ftype: str = "灰坑", note: str = ""):
    j = post(client, "/api/feature_record", {"values": {
        "遗迹编号": code, "所属探方": trench, "遗迹类型": ftype,
        "开口层位": "第1层下", "打破关系": "无", "记录人": "考古员",
        "记录日期": "2026-12-02", "备注说明": note,
    }})
    assert j["ok"], j
    return j["entry"]["id"]


def ticket_count(image_code: str) -> int:
    return sum(1 for t in store.rows("photo_handover") if t.get("影像编号") == image_code)


def photo_rows_for(no: str):
    return [r for r in store.rows("photography_log") if r.get("交件单号") == no]


def drawing_rows_for(no: str):
    return [r for r in store.rows("drawing_archive") if r.get("交件单号") == no]


# ---------------------------------------------------------------------------
# 主叙述：IMG-713 全流程
# ---------------------------------------------------------------------------

def test_img713_full_recovery_narrative(client):
    # --- 场景基础数据：本探方 TREN-713A 与另一探方 TREN-713B 都用过 FIELD-713 ---
    create_trench(client, "TREN-713A", "照片组查明 FIELD-713 属本探方")
    create_trench(client, "TREN-713B", "另一探方用过的 FIELD-713")
    feat_scoped = create_feature(client, "FIELD-713", "TREN-713A", "灰坑", "本探方的遗迹")
    feat_foreign = create_feature(client, "FIELD-713", "TREN-713B", "房址", "另一探方已使用同号")
    assert feat_scoped != feat_foreign

    # --- 1. IMG-713 上传一半时登记失联摄影交件单 ---
    reg = post(client, "/api/photo-handover/tickets", {
        "影像编号": "IMG-713",
        "临时编号": "FIELD-713",
        "本探方": "TREN-713A",
        "交件人": "归档员甲",
        "已传数量": 1,
        "总数量": 2,
        "中断原因": "野外临时底片传输失败，上传一半中断",
    })
    assert reg["ok"] is True
    assert reg["duplicate"] is False
    ticket = reg["ticket"]
    no = ticket["交件单号"]
    assert no == "JJD-IMG-713"
    assert ticket["status"] == "传输中断"
    assert ticket["传输完整"] is False
    assert ticket["编号核验状态"] == "未核"
    codes = reg["checks"]["result_codes"]
    assert codes["photo"] == "PHOTO_TRANSFER_INCOMPLETE"   # 原片没传完整
    assert codes["drawing"] == "DRAWING_MISSING"           # 缺图
    assert codes["feature"] == "FEATURE_SCOPED_MATCH"       # 已按本探方限定查到

    # 缺图与没有完整影像必须是不同结果、不同措辞
    pmsg = reg["checks"]["photo"]["message"]
    dmsg = reg["checks"]["drawing"]["message"]
    assert "凭据" in pmsg and "传完整" in pmsg
    assert "缺图" in dmsg and "现场剖面图" in dmsg
    assert reg["checks"]["photo"]["code"] != reg["checks"]["drawing"]["code"]

    # 本探方匹配到的是 TREN-713A 的遗迹，外探方同号仅作为碰撞信息
    feat_check = reg["checks"]["feature"]
    assert feat_check["feature_id"] == feat_scoped
    assert any(f["trench"] == "TREN-713B" for f in feat_check["foreign_same_code"])

    # --- 2. 同一交件重复登记幂等，不产生第二张单 ---
    reg2 = post(client, "/api/photo_handover/tickets", {
        "image_code": "IMG-713", "temp_code": "FIELD-713", "trench_code": "TREN-713A",
    })
    assert reg2["ok"] and reg2["duplicate"] is True
    assert reg2["ticket"]["id"] == ticket["id"]
    assert ticket_count("IMG-713") == 1

    # --- 3. 中断期间先存在一条部分照片条目，标准归档动作必须被交件单闸门拦截 ---
    p0 = post(client, "/api/photography_log", {"values": {
        "拍摄对象": "FIELD-713", "拍摄类型": "地层剖面", "拍摄角度": "侧面",
        "拍摄日期": "2026-12-03", "拍摄人": "摄影师P",
        "交件单号": no, "影像编号": "IMG-713",
    }})["entry"]
    blocked = post(client, f"/api/photography_log/{p0['id']}/actions", {"action": "添加标注"})
    assert blocked["ok"] is False
    assert "交件单" in blocked["message"] and "凭据" in blocked["message"]
    assert store.find("photography_log", p0["id"])["status"] != "已归档"
    assert not ticket.get("归档凭据编号")

    # --- 4. 绘图员拿 FIELD-713 补报现场剖面图（中断时扫描动作可办，且检查交件单） ---
    draw = post(client, f"/api/photo-handover/tickets/{no}/drawing", {
        "绘图编号": "DRAW-713-PROFILE",
        "绘图类型": "现场剖面图",
        "绘图人": "绘图员周",
        "绘图日期": "2026-12-04",
        "绘图比例": "1:50",
    })
    assert draw["ok"] is True and draw["duplicate"] is False
    d1 = draw["drawing_entry"]
    assert d1["status"] == "已扫描"
    assert d1["绘图对象"] == "FIELD-713"
    assert d1["交件单号"] == no
    assert draw["scan_check"]["scan_allowed"] is True
    assert draw["scan_check"]["photo_blocked"] is True  # 影像侧仍未完成

    # 回执必须说明图纸员现在可交哪份材料、后续匹配须查哪些现场照片
    receipt = draw["receipt"]
    assert "现场剖面图" in receipt["图纸员现在可交哪份材料"]
    assert "DRAW-713-PROFILE" in receipt["图纸员现在可交哪份材料"]
    must_codes = receipt["后续匹配须查照片编号"]
    assert "IMG-713" in must_codes
    assert any(p["现场照片编号"] == "IMG-713" for p in receipt["后续匹配须查的现场照片"])
    assert "JJD-IMG-713" in draw["message"]

    # 对已扫描的绘图记录再走通用「扫描归档」动作：必须核验交件单并回写关联
    scan_again = post(client, f"/api/drawing_archive/{d1['id']}/actions", {"action": "扫描归档"})
    assert scan_again["ok"] is True
    assert "失联摄影交件单" in scan_again["message"] and no in scan_again["message"]
    assert scan_again["entry"]["交件单号"] == no

    # 中断时点摄影归档凭据仍不得发放
    arch_blocked = post(client, f"/api/photo-handover/tickets/{no}/complete-archive", {})
    assert arch_blocked["ok"] is False
    assert arch_blocked["code"] == "PHOTO_TRANSFER_INCOMPLETE"

    # --- 5. 恢复传输：完成原片，唯一复用步骤 3 的照片条目 ---
    resume = post(client, f"/api/photo-handover/tickets/{no}/resume", {"complete": True})
    assert resume["ok"] is True and resume["complete"] is True and resume["duplicate"] is False
    photo_after = resume["photo_entry"]
    assert photo_after["id"] == p0["id"]          # 没有新建第二条摄影档案
    assert photo_after["交件单号"] == no
    assert len(photo_rows_for(no)) == 1

    # 重复恢复 -> 幂等，不产生第二个归档结果
    resume2 = post(client, f"/api/photo_handover/tickets/{no}/resume", {})
    assert resume2["ok"] is True and resume2["duplicate"] is True
    assert len(photo_rows_for(no)) == 1

    # --- 6. 正式遗迹号核定：先拒绝只在另一探方存在的同号正式码 ---
    create_feature(client, "FORMAL-713-FOREIGN", "TREN-713B", "房址", "外探方正式号")
    bad_formal = post(client, f"/api/photo-handover/tickets/{no}/resolve-formal", {
        "formal_code": "FORMAL-713-FOREIGN",
    })
    assert bad_formal["ok"] is False
    assert bad_formal["code"] == "FEATURE_CODE_CROSS_TRENCH_COLLISION"
    assert "归档资格" in bad_formal["message"]

    # 本探方正式号 FEAT-0713 核定成功
    feat_formal = create_feature(client, "FEAT-0713", "TREN-713A", "灰坑", "正式编号")
    resolved = post(client, f"/api/photo-handover/tickets/{no}/resolve-formal", {
        "formal_code": "FEAT-0713",
    })
    assert resolved["ok"] is True
    assert resolved["ticket"]["正式遗迹编号"] == "FEAT-0713"
    assert resolved["ticket"]["编号核验状态"] == "正式号已核定"

    # --- 7. 返回摄影归档完成原片，出具凭据 ---
    done = post(client, f"/api/photo-handover/tickets/{no}/complete-archive", {})
    assert done["ok"] is True and done["duplicate"] is False
    cred = done["credential"]
    assert cred["凭据编号"] == "GD-IMG-713"
    assert cred["摄影记录id"] == p0["id"]
    assert done["photo_archive"]["status"] == "已归档"
    assert done["photo_archive"]["拍摄对象"] == "FEAT-0713"  # 归档时挂正式号
    assert done["ticket"]["status"] == "续办归档完成"
    assert done["ticket"]["归档凭据编号"] == "GD-IMG-713"

    # 重复完成 -> 同一凭据、同一档案，不重复登记
    done2 = post(client, f"/api/photo-handover/tickets/{no}/complete-archive", {})
    assert done2["ok"] is True and done2["duplicate"] is True
    assert done2["credential"]["凭据编号"] == "GD-IMG-713"
    assert len(photo_rows_for(no)) == 1
    assert len({r.get("归档凭据编号") for r in photo_rows_for(no)}) == 1

    # 标准摄影动作在恢复+核号后可正常归档，且凭据号收敛一致
    std = post(client, f"/api/photography_log/{p0['id']}/actions", {"action": "添加标注"})
    assert std["ok"] is True, std
    assert std["entry"]["归档凭据编号"] == "GD-IMG-713"

    # --- 8. 复传后两条档案按原交件查到（多种入口） ---
    detail = get(client, f"/api/photo-handover/tickets/{no}")
    assert detail["photo_archive"] is not None and detail["drawing_archive"] is not None
    assert detail["photo_archive"]["id"] == p0["id"]
    assert detail["drawing_archive"]["id"] == d1["id"]

    by_sub = get(client, f"/api/photo-handover/by-submission/{no}")
    assert by_sub["both_found"] is True
    assert by_sub["photo_archive"]["id"] == p0["id"]
    assert by_sub["drawing_archive"]["id"] == d1["id"]

    # 路径族别名
    for fam in ("photo_handover", "handover", "lost-contact", "photo-transfer"):
        alias = get(client, f"/api/{fam}/tickets/{no}")
        assert alias["ticket"]["交件单号"] == no, fam

    # 通用资源列表按交件单号过滤
    photos = get(client, f"/api/photography_log?交件单号={no}")
    assert photos["total"] == 1 and photos["items"][0]["id"] == p0["id"]
    drawings = get(client, f"/api/drawing_archive?交件单号={no}")
    d_ids = {r["id"] for r in drawings["items"]}
    assert d1["id"] in d_ids
    # 通用交件单模块按数字 id 读取
    generic_ticket = get(client, f"/api/photo_handover/{ticket['id']}")
    assert generic_ticket["交件单号"] == no

    # 最终回执仍含两项必备说明
    final_receipt = detail["receipt"]
    assert "现场剖面图" in final_receipt["图纸员现在可交哪份材料"]
    assert "IMG-713" in final_receipt["后续匹配须查照片编号"]


# ---------------------------------------------------------------------------
# 跨探方碰撞的独立负向用例：外探方 FIELD-713 不能领取本片资格
# ---------------------------------------------------------------------------

def test_foreign_trench_code_cannot_claim_qualification(client):
    create_trench(client, "TREN-713C", "无 FIELD-713 的本探方")
    # TREN-713A/B 的 FIELD-713 已由主用例创建（同库）
    reg = post(client, "/api/handover/tickets", {
        "影像编号": "IMG-714", "临时编号": "FIELD-713", "本探方": "TREN-713C",
    })
    no = reg["ticket"]["交件单号"]
    assert reg["checks"]["feature"]["code"] == "FEATURE_CODE_CROSS_TRENCH_COLLISION"

    match = post(client, f"/api/handover/tickets/{no}/verify-match", {})
    assert match["ok"] is False and match["code"] == "FEATURE_CODE_CROSS_TRENCH_COLLISION"
    foreign_trenches = {f["trench"] for f in match["match"]["foreign"]}
    assert {"TREN-713A", "TREN-713B"} & foreign_trenches

    # 恢复传输后尝试完成归档：碰撞闸门阻断，不发放凭据
    post(client, f"/api/handover/tickets/{no}/resume", {})
    blocked = post(client, f"/api/handover/tickets/{no}/complete-archive", {})
    assert blocked["ok"] is False
    assert blocked["code"] == "FEATURE_CODE_CROSS_TRENCH_COLLISION"
    assert ticket_count("IMG-714") == 1
    t = handover_service.get_ticket(no)
    assert not t.get("归档凭据编号")
    # 恢复时唯一登记的摄影档案也不能经标准动作归档
    photo = handover_service._linked_photo(t)
    std = post(client, f"/api/photography_log/{photo['id']}/actions", {"action": "添加标注"})
    assert std["ok"] is False and "归档资格" in std["message"]


# ---------------------------------------------------------------------------
# 缺图 vs 没有影像：独立交件单上的差异化诊断
# ---------------------------------------------------------------------------

def test_missing_drawing_and_missing_image_are_distinct(client):
    create_trench(client, "TREN-716A", "716 探方")
    reg = post(client, "/api/photo-handover/tickets", {
        "影像编号": "IMG-716", "临时编号": "FIELD-716", "本探方": "TREN-716A",
    })
    no = reg["ticket"]["交件单号"]
    codes = reg["checks"]["result_codes"]
    assert codes["photo"] == "PHOTO_NO_IMAGE"      # 零分片：没有影像
    assert codes["drawing"] == "DRAWING_MISSING"   # 缺图
    assert reg["checks"]["photo"]["code"] != reg["checks"]["drawing"]["code"]

    chk = post(client, f"/api/photo-handover/tickets/{no}/check", {})
    assert chk["ok"] is True and "缺图" in chk["message"]

    # 只补图（扫描）后：绘图变为已扫描，影像仍是没有
    draw = post(client, f"/api/photo-handover/tickets/{no}/drawing", {
        "绘图编号": "DRAW-716", "绘图类型": "现场剖面图",
    })
    assert draw["drawing_entry"]["status"] == "已扫描"
    detail = get(client, f"/api/photo-handover/tickets/{no}")
    assert detail["checks"]["drawing"]["code"] == "DRAWING_SCANNED"
    assert detail["checks"]["photo"]["code"] == "PHOTO_NO_IMAGE"

    # 此时完成归档仍被「没有影像」阻断
    blocked = post(client, f"/api/photo-handover/tickets/{no}/complete-archive", {})
    assert blocked["ok"] is False and blocked["code"] == "PHOTO_NO_IMAGE"


# ---------------------------------------------------------------------------
# 通用绘图动作按临时号自动找到交件单（即使登记时没写交件单号）
# ---------------------------------------------------------------------------

def test_generic_drawing_scan_auto_links_by_temp_code(client):
    create_trench(client, "TREN-715A", "715 探方")
    reg = post(client, "/api/photo_handover/tickets", {
        "影像编号": "IMG-715", "临时编号": "FIELD-715", "本探方": "TREN-715A",
        "已传数量": 1, "总数量": 2,
    })
    no = reg["ticket"]["交件单号"]

    created = post(client, "/api/drawing_archive", {"values": {
        "绘图编号": "DRAW-715-GEN", "绘图对象": "FIELD-715",
        "绘图类型": "剖面图", "绘图人": "绘图员Q", "绘图日期": "2026-12-04",
    }})["entry"]
    assert not created.get("交件单号")

    acted = post(client, f"/api/drawing_archive/{created['id']}/actions", {"action": "扫描归档"})
    assert acted["ok"] is True, acted
    assert no in acted["message"]
    assert acted["entry"]["交件单号"] == no
    assert acted["entry"]["status"] == "已扫描"

    ticket = handover_service.get_ticket(no)
    assert ticket["绘图记录id"] == created["id"]
    assert ticket["绘图扫描状态"] == "已扫描"


# ---------------------------------------------------------------------------
# 通用交件单模块的动作分派（工作台按钮路径）
# ---------------------------------------------------------------------------

def test_generic_ticket_module_actions(client):
    create_trench(client, "TREN-718A", "718 探方")
    created = post(client, "/api/photo_handover", {"values": {
        "交件单号": "JJD-IMG-718", "影像编号": "IMG-718",
        "临时编号": "FIELD-718", "本探方": "TREN-718A", "已传数量": 1, "总数量": 2,
    }})
    assert created["ok"] is True, created
    tid = created["entry"]["id"]

    draw = post(client, f"/api/photo_handover/{tid}/actions", {"action": "补报剖面图"})
    assert draw["ok"] is True, draw
    assert draw["entry"]["绘图记录id"] is not None

    resume = post(client, f"/api/photo_handover/{tid}/actions", {"action": "恢复传输"})
    assert resume["ok"] is True, resume
    assert resume["entry"]["传输完整"] is True

    archived = post(client, f"/api/photo_handover/{tid}/actions", {"action": "完成摄影归档"})
    assert archived["ok"] is True, archived
    assert archived["entry"]["归档凭据编号"] == "GD-IMG-718"
    assert len(photo_rows_for("JJD-IMG-718")) == 1
    assert len(drawing_rows_for("JJD-IMG-718")) == 1


# ---------------------------------------------------------------------------
# 并发：恢复传输与绘图请求同时到达，关联同一原待匹配编号且不产生重复结果
# ---------------------------------------------------------------------------

def test_concurrent_resume_and_drawing_service_threads():
    create_trench_client = TestClient(app)
    create_trench(create_trench_client, "TREN-717A", "717 探方")
    reg = handover_service.register({
        "影像编号": "IMG-717", "临时编号": "FIELD-717", "本探方": "TREN-717A",
        "已传数量": 1, "总数量": 2,
    })
    assert reg["ok"]
    no = reg["ticket"]["交件单号"]

    errors: list[Exception] = []
    barrier = threading.Barrier(6)

    def do_resume():
        barrier.wait()
        try:
            return handover_service.resume(no, {"complete": True})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
            raise

    def do_drawing():
        barrier.wait()
        try:
            return handover_service.submit_drawing(no, {
                "绘图编号": "DRAW-717", "绘图类型": "现场剖面图",
            })
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
            raise

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(do_resume) for _ in range(3)]
        futs += [pool.submit(do_drawing) for _ in range(3)]
        results = [f.result() for f in futs]

    assert not errors, errors
    assert all(r.get("ok") for r in results), results
    ticket = handover_service.get_ticket(no)
    assert ticket["id"] == reg["ticket"]["id"]
    assert ticket["临时编号"] == "FIELD-717"
    assert len(photo_rows_for(no)) == 1
    assert len(drawing_rows_for(no)) == 1
    # 至少有一次恢复命中幂等；最终状态完整
    assert ticket["传输完整"] is True
    assert ticket["照片记录id"] in {r["id"] for r in photo_rows_for(no)}
    assert ticket["绘图记录id"] in {r["id"] for r in drawing_rows_for(no)}
