"""真实 uvicorn + HTTP 端到端核对（含恢复传输/绘图请求并发）。

用法：/workspace/backend/.venv/bin/python /workspace/handover_check/live_scenario.py
脚本会自行在 127.0.0.1:8011 启动后端（独立临时库），跑完后关闭。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

BACKEND = Path("/workspace/backend")
PORT = 8011
BASE = f"http://127.0.0.1:{PORT}/api"
DB = f"/tmp/handover_live_{os.getpid()}.sqlite3"

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if detail else ""))


def wait_health(client: httpx.Client, timeout: float = 30) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            r = client.get(f"{BASE}/health")
            if r.status_code == 200 and r.json().get("ok"):
                return
            last = r.text
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
        time.sleep(0.4)
    raise RuntimeError(f"server not healthy: {last}")


def main() -> int:
    env = dict(os.environ)
    env["WORKBENCH_DB"] = DB
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(BACKEND), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        with httpx.Client(base_url=BASE, timeout=15) as client:
            wait_health(client)

            def post(path: str, body: dict | None = None) -> dict:
                r = client.post(path, json=body or {})
                assert r.status_code == 200, (path, r.status_code, r.text)
                return r.json()

            def get(path: str) -> dict:
                r = client.get(path)
                assert r.status_code == 200, (path, r.status_code, r.text)
                return r.json()

            # 基础数据
            post("/trench_layout", {"values": {"探方编号": "LIVE-A", "所属遗址": "S",
                 "边长尺寸": "5x5", "探方坐标": "x", "发掘层位": "1", "布设人": "t",
                 "布设日期": "2026-12-04"}})
            post("/trench_layout", {"values": {"探方编号": "LIVE-B", "所属遗址": "S",
                 "边长尺寸": "10x10", "探方坐标": "y", "发掘层位": "2", "布设人": "t",
                 "布设日期": "2026-12-04"}})
            post("/feature_record", {"values": {"遗迹编号": "FIELD-713", "所属探方": "LIVE-A",
                 "遗迹类型": "灰坑", "记录人": "K", "记录日期": "2026-12-04"}})
            post("/feature_record", {"values": {"遗迹编号": "FIELD-713", "所属探方": "LIVE-B",
                 "遗迹类型": "房址", "记录人": "L", "记录日期": "2026-12-04"}})

            # 中断登记
            reg = post("/photo-handover/tickets", {
                "影像编号": "IMG-713", "临时编号": "FIELD-713", "本探方": "LIVE-A",
                "已传数量": 1, "总数量": 2})
            no = reg["ticket"]["交件单号"]
            check("中断单登记", reg["ok"] and no == "JJD-IMG-713", no)
            check("中断诊断三码", reg["checks"]["result_codes"] == {
                "photo": "PHOTO_TRANSFER_INCOMPLETE",
                "drawing": "DRAWING_MISSING",
                "feature": "FEATURE_SCOPED_MATCH"}, str(reg["checks"]["result_codes"]))

            # 中断时绘图扫描
            draw = post(f"/photo-handover/tickets/{no}/drawing", {
                "绘图编号": "DRAW-LIVE-713", "绘图类型": "现场剖面图", "绘图人": "绘图员周"})
            check("中断时绘图扫描可办", draw["ok"] and draw["drawing_entry"]["status"] == "已扫描",
                  draw["drawing_entry"].get("绘图编号"))
            check("回执含可交材料与须查照片",
                  "现场剖面图" in draw["receipt"]["图纸员现在可交哪份材料"]
                  and "IMG-713" in draw["receipt"]["后续匹配须查照片编号"])

            # 中断时摄影凭据阻断（经标准摄影动作）
            p0 = post("/photography_log", {"values": {
                "拍摄对象": "FIELD-713", "拍摄类型": "地层剖面", "拍摄角度": "侧面",
                "交件单号": no, "影像编号": "IMG-713"}})["entry"]
            blocked = post(f"/photography_log/{p0['id']}/actions", {"action": "添加标注"})
            check("未传完整不给已归档凭据", (not blocked["ok"]) and "凭据" in blocked["message"],
                  blocked["message"][:80])

            # 恢复 + 正式号 + 归档
            resume = post(f"/photo-handover/tickets/{no}/resume", {"complete": True})
            check("复传完成且复用照片条目", resume["ok"] and resume["photo_entry"]["id"] == p0["id"])
            post("/feature_record", {"values": {"遗迹编号": "FEAT-LIVE-713", "所属探方": "LIVE-A",
                 "遗迹类型": "灰坑", "记录人": "K", "记录日期": "2026-12-04"}})
            resolved = post(f"/photo-handover/tickets/{no}/resolve-formal",
                            {"formal_code": "FEAT-LIVE-713"})
            check("正式遗迹号核定", resolved["ok"] and resolved["ticket"]["正式遗迹编号"] == "FEAT-LIVE-713")
            done = post(f"/photo-handover/tickets/{no}/complete-archive", {})
            check("摄影归档出凭据", done["ok"] and done["credential"]["凭据编号"] == "GD-IMG-713")
            done2 = post(f"/photo-handover/tickets/{no}/complete-archive", {})
            check("重复完成幂等", done2["duplicate"] is True)

            detail = get(f"/photo-handover/by-submission/{no}")
            check("两条档案按原交件查到",
                  detail["both_found"] and detail["photo_archive"]["id"] == p0["id"]
                  and detail["drawing_archive"]["id"] == draw["drawing_entry"]["id"])
            ph = get(f"/photography_log?交件单号={no}")
            dh = get(f"/drawing_archive?交件单号={no}")
            check("通用列表按交件单过滤", ph["total"] == 1 and dh["total"] >= 1,
                  f"photos={ph['total']} drawings={dh['total']}")

            # --- 真实 HTTP 并发：同一新交件上 resume x3 + drawing x3 ---
            reg2 = post("/photo-handover/tickets", {
                "影像编号": "IMG-719", "临时编号": "FIELD-719", "本探方": "LIVE-A",
                "已传数量": 1, "总数量": 2})
            no2 = reg2["ticket"]["交件单号"]
            barrier = __import__("threading").Barrier(6)

            def burst_resume(_: int) -> dict:
                barrier.wait()
                return post(f"/photo-handover/tickets/{no2}/resume", {"complete": True})

            def burst_drawing(_: int) -> dict:
                barrier.wait()
                return post(f"/photo-handover/tickets/{no2}/drawing", {
                    "绘图编号": "DRAW-LIVE-719", "绘图类型": "现场剖面图"})

            with ThreadPoolExecutor(max_workers=6) as pool:
                futs = [pool.submit(burst_resume, i) for i in range(3)]
                futs += [pool.submit(burst_drawing, i) for i in range(3)]
                results = [f.result() for f in futs]
            check("并发请求全部成功", all(r.get("ok") for r in results),
                  f"{sum(1 for r in results if r.get('ok'))}/6 ok")
            final = get(f"/photo-handover/tickets/{no2}")
            photo_cnt = len(get(f"/photography_log?交件单号={no2}")["items"])
            draw_cnt = len(get(f"/drawing_archive?交件单号={no2}")["items"])
            check("并发后同一交件仅一条摄影档案", photo_cnt == 1, f"photo rows={photo_cnt}")
            check("并发后同一交件仅一条绘图档案", draw_cnt == 1, f"drawing rows={draw_cnt}")
            check("并发关联原待匹配编号", final["ticket"]["临时编号"] == "FIELD-719"
                  and final["ticket"]["传输完整"] is True)
            receipt_txt = final["receipt"]["图纸员现在可交哪份材料"]
            check("并发回执说明可交材料/须查照片",
                  "现场剖面图" in receipt_txt and "IMG-719" in final["receipt"]["后续匹配须查照片编号"])

            # 跨探方碰撞在真实服务器上的拦截
            reg3 = post("/photo-handover/tickets", {
                "影像编号": "IMG-720", "临时编号": "FIELD-713", "本探方": "LIVE-C"})
            post(f"/photo-handover/tickets/{reg3['ticket']['交件单号']}/resume", {"complete": True})
            col = post(f"/photo-handover/tickets/{reg3['ticket']['交件单号']}/complete-archive", {})
            check("外探方同号不得领取资格", (not col["ok"])
                  and col["code"] == "FEATURE_CODE_CROSS_TRENCH_COLLISION")

    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        if os.path.exists(DB):
            os.remove(DB)

    failed = [n for n, ok, _ in checks if not ok]
    print(f"\n==== {len(checks) - len(failed)}/{len(checks)} checks passed ====")
    if failed:
        print("FAILED:", failed)
        return 1
    print("LIVE SCENARIO OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
