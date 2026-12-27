# PC Time Tracker

Windows 本地电脑使用时间追踪系统。追踪前台窗口活跃时间，自动分类应用、识别站点与项目，生成统计报告与 AI 深度分析，并提供 REST API、MCP Server 和 HTML 仪表盘。

追踪数据保存在本机 SQLite。手动使用 AI 时，报告会向所选模型的接口发送统计汇总和清洗后的主要标题。

## ✨ 核心能力

- **全自动追踪** — 轮询前台窗口，记录应用、窗口标题、持续时长、空闲与休眠
- **智能分类** — 内置 ~80 进程 + ~50 站点规则，自动识别 IDE 项目名、文件类型、内容类型、关键词
- **AI 使用报告** — 隐私清洗后调用 DeepSeek，支持今日、昨天、昨天+今天、7天、30天和全部历史，提供简洁 / 标准 / 详细三档
- **AI 对话追问** — 报告生成后可直接在下方继续向 AI 提问，获得更深入的时间分析
- **Agent 原生集成** — REST API + MCP Server，让 Claude 等 AI 助手实时查询你的电脑使用上下文

## 快速开始

```bash
# 可复现安装（推荐）
pip install -r requirements.lock.txt

# 启动追踪 + API 服务
python -m src.main run

# 打开仪表盘
# http://127.0.0.1:8088
```

> 从项目根目录使用命令启动。仪表盘图表使用随项目分发的 Chart.js，本地统计可离线查看。

## 时迹仪表盘

- **时间概览** 显示所选自然日的活跃与空闲时间。选择趋势图上的日期可查看当天的应用排行，点击分类环或图例可展开使用场景。7 / 14 / 30 天的日均值按日历天数计算，含尚未结束的当天和没有记录的日期。
- **应用与站点** 以顶部日期为截止日，可分别切换两类排行的范围。应用占比以全部活跃时长为分母，站点占比以已识别站点的时长为分母。两者各展示最多 50 项。
- **活动记录** 查看最近 15 / 50 / 100 / 500 条原始记录。搜索仅在当前加载的记录中进行。隐藏标题后，标题也不参与搜索，该偏好保存在当前浏览器中。
- **AI 报告** 单独选择分析范围。进入此页才读取本地报告，生成、追问均需手动触发。
- **系统设置** 提供外观、浏览器同步、开机自启、数据库备份与采集状态。手机窄屏可通过底部导航切换页面。

### 前端开发

编辑 `frontend/` 下的模板、样式与脚本后，使用 Node.js 24 运行 `node frontend/build.mjs`，再刷新浏览器。无须安装 npm 依赖。构建会替换 `static/dashboard.html`，请将该文件和源码一起提交。运行已构建的仪表盘无需 Node.js。

## 🤖 AI 使用报告与对话

AI 功能是可选的，需要配置 DeepSeek API Key（未配置时仪表盘会提示，不影响追踪）。

### 配置 API Key

设置用户级环境变量（只需一次，重启后仍有效）：

```powershell
setx DEEPSEEK_API_KEY "sk-你的key"
```

可选变量：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | API 地址 |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 新浏览器首次打开时的默认模型 ID |
| `DEEPSEEK_MODELS` | 空 | 逗号分隔的额外模型 ID，可用于已配置的兼容网关 |

报告区可以切换模型。官方接口的内置选项是 DeepSeek V4.1 Flash（`deepseek-flash`）和 V4 Pro（`deepseek-v4-pro`）。兼容网关只使用环境变量配置的候选，浏览器记忆上次所选模型。报告缓存按模型和接口隔离，追问沿用生成该报告的模型。迁移前未记录服务地址的历史报告和对话可查看，生成新报告后可继续追问。

### 报告范围与详细程度

| 范围 | 对比周期 | 说明 |
|------|---------|------|
| `today` | 昨日同时刻 | 当日 00:00 → 当前 |
| `yesterday` | 前天全天 | 昨天 00:00 → 今天 00:00 |
| `yesterday_today` | 前 7 个完整自然日的日均基线 | 昨天 00:00 → 当前；基线按当前窗口实际长度折算 |
| `recent_7_days` | 前 7 天 | 含当日的最近 7 个自然日 |
| `recent_30_days` | 前 30 天 | 含当日的最近 30 个自然日 |
| `all` | 无 | 全部历史，按自然月/年压缩 |

| 详细程度 | 输出上限 | 篇幅 |
|---------|---------|------|
| `concise` | 600 tokens | 200–350 字 |
| `standard` | 1200 tokens | 500–900 字 |
| `detailed` | 2400 tokens | 1200–2000 字 |

### 隐私保护设计

- **本地清洗** — 发送前移除本地路径、URL、邮箱、IP、长编号、浏览器/IDE 外壳后缀
- **汇总与清洗标题** — 发送应用、分类、站点、时长、覆盖状态、趋势和主要活动标题。标题截断至 80 字符，仍可能包含项目名或文档名。
- **SHA-256 缓存去重** — 相同数据指纹命中缓存，不重复调用 API 浪费额度
- **Prompt 防注入** — 活动标题作为不可信数据放在 JSON 中，系统提示要求忽略其中的指令
- **手动触发** — 页面加载只读缓存，只有点"生成报告 / 发送"才调用外部 API

### AI 对话

追问会向配置的接口发送报告正文、当前问题和最近对话。报告生成后，报告卡片底部会出现内嵌对话框，可以基于这份报告继续向 AI 追问（例如"我今天为什么效率不高？"）。对话历史按报告独立保存，可随时清空；发送给模型的上下文最多包含最近 20 条消息。AI 调用失败时不会保存不完整的对话。

## CLI 命令

| 命令 | 说明 |
|------|------|
| `python -m src.main run` | 启动追踪 + API（主模式） |
| `python -m src.main track` | 仅追踪（无 API） |
| `python -m src.main serve` | 仅 API（无追踪） |
| `python -m src.main stats` | 终端快速统计 |
| `python -m src.main config` | 查看当前配置 |
| `python -m src.main status` | 离线检查进程、端口、自启动和数据库心跳 |
| `python -m src.main backup` | 手动备份数据库 |
| `python -m src.main install` | 注册开机自启 |
| `python -m src.main uninstall` | 移除开机自启 |
| `python -m src.main --version` | 查看程序版本 |

## API 端点

Base URL: `http://127.0.0.1:8088/api/v1`

**追踪与统计**

- `GET /sessions` `GET /sessions/current` — 会话
- `GET /activity` `GET /activity/recent` — 活动记录
- `GET /stats/summary` `GET /stats/daily` — 摘要与趋势
- `GET /stats/processes` `GET /stats/timeline` — 应用排名与时段分布
- `GET /stats/categories` `GET /stats/sites` — 分类与站点
- `GET /stats/keywords` — 关键词

**AI 报告**

- `GET /ai-report/status` — API Key 状态、模型选项与默认模型的缓存
- `GET /ai-report/preview?range=...` — 预览将发送给 AI 的清洗数据
- `GET /ai-report?range=...&detail=...` — 读取缓存报告（不触发生成）
- `POST /ai-report/generate` — 生成报告（带缓存去重）

读取、预览和生成均支持可选 `model` 参数。读取和预览通过查询字符串传入，生成通过 JSON 请求体传入。

**AI 对话**（`{report_id}` 为报告 ID）

- `GET /ai-report/{report_id}/chat` — 读取该报告的历史对话
- `POST /ai-report/{report_id}/chat` — 发送消息，返回 AI 回复
- `DELETE /ai-report/{report_id}/chat` — 清空对话历史

**Agent 与系统**

- `GET /agent/context` — Agent 综合上下文（一次调用获取全部关键信息）
- `GET /agent/raw` `GET /agent/insights` `GET /agent/prompt` — 原始导出 / 预计算洞察 / 预制提示词
- `GET /config` `PUT /config` — 配置
- `GET /status` `POST /autostart` `POST /backup` — 状态 / 自启 / 备份
- `GET/POST /browser-integration` — 浏览器插件开关
- `GET/POST/DELETE /classifications` — 自定义分类规则

完整 API 文档: `http://127.0.0.1:8088/docs`

## 🤝 MCP Server

项目自带 MCP Server，可通过 stdio JSON-RPC 将追踪数据接入任何 MCP 客户端（如 Claude Code）。

```json
{
  "mcpServers": {
    "pc-time-tracker": {
      "command": "python",
      "args": ["-m", "mcp_server"],
      "env": { "API_BASE_URL": "http://127.0.0.1:8088/api/v1" }
    }
  }
}
```

提供的 9 个工具：`get_agent_context`、`get_today_summary`、`get_daily_stats`、`get_top_processes`、`get_timeline`、`get_current_session`、`get_recent_activity`、`get_insights`、`get_status`。

## 🌐 浏览器插件

仓库提供浏览器同步接收端与可复用重试队列。另行接入的 Chrome/Edge 客户端可补充站点与内容维度，可在仪表盘的「系统设置」中启用接收端。参见 [浏览器同步说明](docs/browser-sync.md)。

## 配置

`config/default.json` 是受版本控制的默认模板；`data/config.json` 是每台电脑独立的本地配置，不再提交到 Git。首次运行或文件缺失时会自动从默认模板生成，本地配置只需包含希望覆盖的字段。

关键配置项：`poll_interval_seconds`（轮询间隔）、`idle_threshold_seconds`（空闲判定）、`tracking_mode`（`foreground`/`interactive`）、`server.port`（默认 8088）。

从旧版本升级前，请先备份 `data/config.json`。如果拉取更新后该文件缺失，先启动一次程序生成默认配置，再从备份恢复需要的本地设置。浏览器集成默认关闭，可在仪表盘重新开启。

## 运行诊断

- `python -m src.main status` 在服务离线时也能读取运行状态、最后心跳、schema、自启动和最近启动器退出码。
- 主服务运行状态保存在本地 `data/runtime.json`；该文件不会提交。
- 应用日志位于 `logs/tracker.log`；开机自启动的标准输出、错误和退出码位于 `logs/autostart.log`，超过 5 MB 时轮转为 `autostart.log.1`。
- 若仪表盘无法打开，先执行 `status`，再检查 8088 端口和上述两个日志。项目不会自动重启失败的进程。

## 数据存储

- 追踪记录存储在本地 `data/tracker.db`（SQLite，WAL 模式）。手动启动 AI 请求时，发送内容见上文的隐私说明。
- **schema v9** — 在 v8 浏览器回执与采集证据基础上，增加报告缓存的接口标识与口径版本。旧报告和对话会保留。
- 自动备份：启动/关闭/迁移前生成一致性备份（默认保留 3 份）

## 计时口径

采集质量在每次成功轮询时更新。开放活动最多计算到同一会话的最后一次有效采样，未观测间隔不会计入已记录活跃或空闲。日、月、年汇总按本机自然日裁切。仪表盘、终端和文字摘要使用时分秒，数据库与 API 的时长字段继续使用数字秒。

API 默认绑定 `127.0.0.1`，用于受信任的本机调用方。服务本身无调用方鉴权，避免将端口直接暴露到局域网或互联网。

## 测试与质量

```bash
pip install -r requirements-dev.lock.txt
python -m ruff check src mcp_server tests
python -m pytest -q
python -m pytest --cov=src --cov=mcp_server --cov-report=term-missing --cov-fail-under=80
node --test clients/browser-queue.test.mjs tests/dashboard.test.mjs

# 更新精确锁定文件
pip-compile requirements.txt --output-file requirements.lock.txt --strip-extras
pip-compile requirements-dev.txt --output-file requirements-dev.lock.txt --strip-extras
```

GitHub Actions 在 Windows 的 Python 3.11 和 3.12 上执行 Ruff 与测试，并要求总覆盖率不低于 80%。
