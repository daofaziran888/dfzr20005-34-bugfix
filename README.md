# 智慧蜂场采蜜管理平台

蜂农、采蜜队长和品控员共同管理蜂场选址、蜂群迁移与蜂蜜采收，确保每一批次蜂蜜从蜜源到灌装全程可追踪。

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
| 蜂场选址 | `apiary_site` | 蜂场 | 地理位置、蜜源植被、通风朝向 |
| 蜂群管理 | `colony` | 蜂群 | 蜂种品系、群势框数、蜂王年龄 |
| 转场调度 | `migration` | 转场计划 | 出发蜂场、目标蜜源、转运日期 |
| 花期监测 | `floral_period` | 花期记录 | 蜜源植物、开花始日、盛花日期 |
| 病害防治 | `disease_ctrl` | 防治记录 | 病害类型、用药名称、施药剂量 |
| 蜂蜜采收 | `honey_extract` | 采收批次 | 采收日期、蜜脾数量、含水率 |
| 过滤工段 | `filter_station` | 过滤记录 | 滤网目数、过滤温度、过滤时长 |
| 浓缩工序 | `concentrate` | 浓缩记录 | 真空度设定、浓缩温度、蒸发水量 |
| 蜂蜜调配 | `blending_honey` | 调配批次 | 蜜源配比、调配日期、色泽评分 |
| 灌装产线 | `filling_line` | 灌装批次 | 瓶型规格、灌装量、封口方式 |
| 标签审核 | `label_design` | 标签方案 | 产品名称、配料表、营养成分 |
| 质量检测 | `quality_lab` | 检测报告 | 检测项目、标准限值、实测数值 |
| 成品仓储 | `warehouse_honey` | 仓储记录 | 入库温度、入库湿度、存放区域 |
| 溯源批次 | `trace_honey` | 溯源记录 | 溯源编号、关联蜂场、关联采收 |
| 有机认证 | `cert_organic` | 认证档案 | 认证标准、审核机构、取证日期 |
| 发运交付 | `shipment_honey` | 发运单 | 收货客户、物流方式、发运日期 |
| 客诉反馈 | `customer_fb` | 客诉记录 | 客诉内容、涉及批次、处理进展 |
| 设备维护 | `equip_maint` | 维护记录 | 设备名称、保养项目、保养周期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，负责各模块的业务逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
- 关联字段在登记表单里从真实记录中选择（`frontend/src/data/modules.ts` 的 `links`），
  不再手工填写 ID。

## 采收批次 → 过滤 → 浓缩的交接规则

- 过滤登记必须显式选择「关联采收批次」；字段缺失会得到明确的缺项提示。
- 过滤确认时，只从该采收批次**符合规格且未被其他工单领用**的原料桶中领料，
  领料结果（桶号、重量）冻结在 `确认桶号` / `确认领料重量` / `确认采收批次` 上。
  同一只桶同一时刻最多由一张过滤工单领到。
- 关联采收被撤回或改选后，本行保留原关联并标记失效，不会自动改挂其他批次。
  只有操作者对草稿 / 待确认记录执行「重新关联」并明确选择新批次，才会替换；
  滤网目数、过滤温度、过滤时长等登记参数原样保留，可直接重新办理。
- 过滤记录只有在「已确认 + 关联有效 + 已领料」时才标记为「可交浓缩」，成为浓缩可引用的过滤批次。
- 浓缩开工只接受可交浓缩的过滤记录，并把实际采收批次、获准领料重量、领料桶号
  写入 `确认采收批次` / `确认领料重量` / `确认桶号` 快照；原关联失效的过滤记录不能开工。
