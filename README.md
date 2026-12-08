# 网络舆情智能预警平台

采集多源舆情数据，用本地文本分类模型判断情感倾向与预警等级，低置信度转人工研判。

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
| 信息源管理 | `source` | 信息源 | 源名称、源类型、URL |
| 采集任务 | `crawl` | 采集任务 | 任务名称、信息源、关键词 |
| 舆情收录 | `inbox` | 舆情条目 | 标题、来源、URL |
| 情感模型 | `model` | 模型版本 | 模型名称、算法类型、训练样本数 |
| 情感分析 | `predict` | 分析结果 | 舆情编号、预测情感、置信度 |
| 预警规则 | `rule` | 预警规则 | 规则名称、触发条件、预警等级 |
| 预警事件 | `alert` | 预警事件 | 事件编号、舆情编号、预警等级 |
| 专题追踪 | `topic` | 专题 | 专题名称、关键词组合、创建日期 |
| 人工研判 | `review` | 研判记录 | 舆情编号、研判人、研判意见 |
| 复核任务 | `task` | 复核单 | 任务编号、舆情编号、复核原因 |
| 标签字典 | `label` | 标签 | 标签名称、标签类别、判定说明 |
| 关键词库 | `keyword` | 关键词 | 关键词、词性、权重 |
| 舆情报告 | `report` | 舆情报告 | 报告名称、报告周期、统计范围 |
| 趋势分析 | `trend` | 趋势数据 | 分析日期、话题名称、热度值 |
| 标注反馈 | `feedback` | 标注记录 | 舆情编号、原始预测、人工标注 |
| 模型重训 | `retrain` | 训练记录 | 训练编号、训练样本、训练日期 |
| 敏感词管理 | `sensitive` | 敏感词 | 敏感词、级别、启用日期 |
| 竞品分析 | `compete` | 竞品档案 | 竞品名称、监测关键词、最新动态 |
| 信源核验 | `verify` | 核验记录 | 信息源编号、核验日期、核验方式 |
| 监控面板 | `dashboard` | 统计指标 | 统计日期、指标名称、指标值 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size, summary }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 信息源管理：分页性能、导出一致性与交接名单

### 真分页与请求预算

- 工作台列表按 `id` 升序做服务端分页，默认每页 20 条（可选 20/50/100），
  首屏只发一次 `GET /api/source?page=1&size=20`，不会像旧版那样用 `size=200`
  循环取完全部页（401 条时冷启动会连发 3 页），也没有任何定时预取余页。
- 前端为每次翻页/查询维护请求代际并取消上一个在途请求；旧条件的晚到响应
  会被直接丢弃，计数、列表始终对应最新生效条件。
- `summary` 是当前筛选全集的状态计数，顶部统计卡和状态图例不再只统计当前页。

### 导出与筛选快照

- 点击「查询」后筛选条件才成为已生效快照；翻页只改页码，不改变导出范围。
  点击「导出信息源清单」时固定使用该快照，因此之后继续翻页不会改变导出编号。
- `GET /api/{module}/export` 的 CSV 列序固定为
  `id, 源名称, 源类型, URL, 采集频率, 负责人, 是否启用, 备注, status`，
  行按编号升序，每个编号恰好一次；空结果只输出表头（含 BOM）。
- 中断续取走 `GET /api/{module}/export/segments?<筛选>&after_id=<末个已取编号>&limit=<n>`，
  返回同列序的 JSON 分段；用已有 CSV 最后一个编号作为 `after_id` 即可续取，
  表头列序与编号排列保持兼容。

### 交接号与可复核名单（`source` 模块）

交接把一次导出领取变成不可变、可校验的名单版本，接口前缀 `/api/source/handover`：

| 接口 | 作用 |
| --- | --- |
| `POST /claims` `{spec, claimer, note}` | 按当前筛选冻结第 1 版名单（编号、列序、整行快照、CSV SHA-256），返回交接号 `HJ-YYYYMMDD-XXXX` |
| `GET /{handover_no}` | 查看交接号下所有版本与相对当前数据的范围漂移（移出/新增编号） |
| `GET /{no}/revisions/{rev}/segments/{seq}?size=100` | 取冻结版本的分段（首段即第 0 段） |
| `GET /{no}/revisions/{rev}/csv` | 下载该冻结版本的完整 CSV（响应头带交接号、版本、指纹） |
| `POST /{no}/complete` | 完成已领取的旧名单：旧版本按领取时快照完整交付，不受后续撤回/新增影响 |
| `POST /{no}/revoke` | 撤销本次领取，在**同一交接号**下按最新数据重新确认下一版，并返回新旧版本对账 |
| `POST /{no}/revisions/{rev}/verify` `{csv}` | 上传 CSV，按表头列序、编号序列、逐单元格比对指纹版本 |
| `GET /api/handover/{handover_no}` | 下游点名系统仅凭交接号查询当前版本与对账说明 |

撤销重确认的对账（`reconciliation.downstream.notice`）会明确交代下游：
仍在新版范围内的旧编号，其此前点名核对继续有效；被撤回/移出的编号，
此前核对自新版起失效并须从点名册移除；新增编号待核对。新旧两版不得各取一半拼接。
`source` 模块的交接有效范围默认排除状态为「已撤回」的记录
（普通列表/导出仍展示全部匹配行与状态列）。

### 准备 401 条压测来源

```bash
cd backend
WORKBENCH_DB="$PWD/runtime/workbench.sqlite3" .venv/bin/python scripts/seed_source_401.py --reset
```

脚本写入 401 条按编号排列的来源（id 1..401），其余模块种子不变；
末条名称为 `末条唯一来源-401`，可直接用于“只匹配末条来源名称”的竞态场景。
不传 `--reset` 时幂等；也可用 `--count` / `--last-name` 自定义。

## 工作台使用

分类器在本机用带标签的反馈样本构建 TF-IDF 向量，按余弦相似度寻找邻近样本。样本不足或类别分数接近时转人工复核，复核记录会进入后续预测。无需模型密钥。
