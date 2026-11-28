# 会展布展协作平台

策展人、设计师和施工团队共同编排展位布局、展品运输与搭建进度，按同一版执行方案完成布展交付。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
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
│   ├── app/routers/incident_control_routes.py  事件批量封闭/复查许可接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/incident_control.py  事件封闭、复查许可与按展位解除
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
| 场馆规划 | `venue` | 场馆 | 场馆名称、可用面积、层高限制 |
| 展位编排 | `booth` | 展位 | 展位编号、面积尺寸、开口方向 |
| 参展商管理 | `exhibitor` | 参展商 | 企业名称、展品类别、联系人 |
| 方案设计 | `design` | 设计方案 | 设计风格、结构材料、搭建高度 |
| 搭建物料 | `material` | 物料 | 物料名称、规格型号、配额数量 |
| 展品运输 | `transport` | 运输单 | 展品名称、运输方式、预计到达 |
| 搭建进度 | `construction` | 进度节点 | 节点名称、计划日期、完成日期 |
| 用电配置 | `electrical` | 用电回路 | 回路编号、额定功率、所属展位 |
| 安全巡检 | `safety` | 巡检记录 | 检查点位、隐患等级、整改措施 |
| 灯光编排 | `lighting` | 灯光方案 | 灯位坐标、色温设定、光束角度 |
| 影音布置 | `audio_visual` | 影音设备 | 设备型号、安装位置、信号线路 |
| 家具配置 | `furniture` | 家具方案 | 家具类型、摆放位置、数量需求 |
| 导视系统 | `signage` | 导视牌 | 指示内容、安装点位、尺寸规格 |
| 验收清单 | `checklist` | 验收项 | 验收条目、验收标准、负责班组 |
| 变更指令 | `change_order` | 变更单 | 变更内容、影响展位、施工班组 |
| 布展排期 | `schedule` | 排期计划 | 活动名称、布展起始、撤展截止 |
| 交场确认 | `handover` | 交场单 | 交出班组、接收人员、遗留事项 |
| 突发事件 | `incident` | 事件记录 | 事件类型、发生位置、处置班组 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 突发事件封闭与复查

在事件登记之外补上闭环处置，入口在「突发事件」页的批量封闭面板和
「安全巡检」页的事件复查许可面板，前端另有独立的「进场与复查」页。

- `POST /api/incident-control/batch-close`：按事件批量封闭其影响的展位。
  发生位置支持 `BOOT-A01、BOOT-A02` 这类多展位写法；同一事件重复提交
  （含请求内重复 id）不会重复封闭，已解除的事件也不会被重新封上。
- `GET /api/incident-control/safety/permits?booth_no=&team=`：巡检台按受影响
  展位和复查班组打开与事件关联的待办复查许可。
- `POST /api/incident-control/safety/recheck`：按「事件+展位」定位许可并提交
  复查报告，只能由该许可登记的班组办理。
- `GET /api/incident-control/booth/{booth_no}`：单展位视角，列出还能办的复查
  和能否进场；同批封闭的其它展位互不影响。
- 复查结论合格时只解除该许可对应的那一笔封闭。同展位其它事件（例如另一类
  事故）的限制继续有效，进场 / 验收签收 / 交场门禁仍以剩余封闭为准。

示例数据里 `INCI-0002` 是同时影响 A01、A02 的坠物事件，`INCI-0003` 是 A02
的电气事故，可直接用来验证「只收到 A01 报告时两展位结论不同」。

领域：应用开发
子方向：web前端/全栈开发
