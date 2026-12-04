# 考古发掘资料管理系统

考古学家、发掘技师和文物修复师共同管理考古发掘探方，记录出土遗物遗存，鉴定修复后按发掘规程编制报告归档。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 遗址登记 | `site_register` | 遗址档案 | 遗址编号、遗址名称、所属年代 |
| 探方布设 | `trench_layout` | 探方档案 | 探方编号、所属遗址、边长尺寸 |
| 地层记录 | `stratum_record` | 地层档案 | 所属探方、层位编号、土层描述 |
| 遗物登记 | `artifact_register` | 遗物档案 | 遗物编号、出土地点、出土层位 |
| 遗迹记录 | `feature_record` | 遗迹档案 | 遗迹编号、所属探方、遗迹类型 |
| 摄影记录 | `photography_log` | 照片档案 | 拍摄对象、拍摄类型、拍摄角度 |
| 绘图档案 | `drawing_archive` | 绘图记录 | 绘图编号、绘图对象、绘图类型 |
| 土样采集 | `soil_sample_tag` | 土样档案 | 样品编号、取样探方、取样层位 |
| 测年鉴定 | `dating_test` | 测年记录 | 送检样品、测年方法、测年结果 |
| 文物修复 | `restoration_record` | 修复档案 | 修复对象、病害类型、修复方法 |
| 保存环境 | `conservation_env` | 环境记录 | 保存空间、温度读数、湿度读数 |
| 陶器类型学 | `ceramic_typology` | 类型记录 | 器物编号、器型类型、纹饰描述 |
| 发掘日志 | `daily_journal` | 日志档案 | 发掘日期、所属探方、工作内容 |
| 测绘记录 | `survey_mapping` | 测绘数据 | 测绘对象、测绘方法、控制点数量 |
| 田野报告 | `field_report` | 报告档案 | 报告编号、所属遗址、报告章节 |
| 学术论文 | `academic_paper` | 论文档案 | 论文标题、研究遗址、作者团队 |
| 合作团队 | `cooperation_team` | 团队档案 | 团队名称、所属机构、参与人员 |
| 公众传播 | `public_outreach` | 传播资料 | 资料名称、传播主题、目标受众 |

## 中断恢复：失联摄影交件单

野外临时底片传输中断（如 `IMG-713` 上传一半）后，用「失联摄影交件单」（模块 key
`photo_handover`，前端导航「失联交件恢复」 `/photo-handover`）保留原交件的续办位置。
一张单锚定：影像编号（`IMG-713`）、野外临时待匹配编号（`FIELD-713`）、本探方编号
（`TREN-xxxx`，跨探方同号碰撞的核验范围），以及唯一关联的摄影档案与绘图档案。

语义接口（同时注册 `/api/photo_handover`、`/api/handover`、`/api/lost-contact`、
`/api/photo-transfer` 路径族别名，全部分派同一服务）：

| 步骤 | 接口 | 说明 |
| --- | --- | --- |
| 登记中断单 | `POST /api/photo-handover/tickets` | 幂等：同一影像/单号重复登记沿用原单 |
| 查单/回执/两条档案 | `GET /api/photo-handover/tickets/{ref}`、`.../receipt`、`.../archives`、`GET /api/photo-handover/by-submission/{ref}` | ref 可为单号、影像号或数字 id |
| 诊断 | `POST/GET .../tickets/{ref}/check` | 区分 `PHOTO_NO_IMAGE`（没有影像）、`PHOTO_TRANSFER_INCOMPLETE`（原片未传完整）与 `DRAWING_MISSING`（缺图） |
| 恢复传输/复传 | `POST .../tickets/{ref}/resume` | 完成时唯一登记/复用一条摄影档案，重复调用幂等 |
| 绘图补报+扫描 | `POST .../tickets/{ref}/drawing`（`.../scan`） | 中断时扫描动作可办；扫描必须核验交件单，回执说明可交材料与须查现场照片 |
| 核验临时号 | `POST .../tickets/{ref}/verify-match` | 按「遗迹编号 + 本探方」限定；外探方同号返回 `FEATURE_CODE_CROSS_TRENCH_COLLISION` |
| 核定正式遗迹号 | `POST .../tickets/{ref}/resolve-formal` | 正式号必须属于本探方，否则拒绝领取本片归档资格 |
| 完成摄影归档 | `POST .../tickets/{ref}/complete-archive` | 原片未完整/碰撞未排除时阻断且不出凭据；成功发确定性凭据 `GD-{影像编号}`，重复完成不产生第二个结果 |

既有通用接口同样受交件单约束：`POST /api/drawing_archive/{id}/actions {"action":"扫描归档"}`
会自动按 `交件单号` 或绘图对象临时号找到交件单并回写关联；
`POST /api/photography_log/{id}/actions {"action":"添加标注"}` 在原片未传完整或跨探方
碰撞时返回 `ok:false`。摄影/绘图列表支持 `?交件单号=...` 过滤，复传后两条档案均可按原
交件单号查到。完整场景核对脚本放在仓库外的 `handover_check/`（不进入后端收集路径）：
`handover_check/test_handover_recovery.py`（6 条规则用例，用后端虚拟环境运行
`.venv/bin/python -m pytest ../handover_check/test_handover_recovery.py -q`）与
`handover_check/live_scenario.py`（真实 uvicorn + HTTP 六请求并发，17 项核对）。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
