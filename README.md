# RedNote 本机账号数据分析工作台

这是一个单机自用的 RedNote / 小红书账号数据采集与分析 MVP。它复用现有可视 Chromium 采集器，把主页与作品数据保存为 raw JSON，再通过离线 analytics 生成稳定的 dashboard JSON，由 FastAPI 和 React 工作台展示。

工具不会自动登录、绕过验证码或风控、重放私有请求、构造签名、下载视频，也不会把 Cookie 或浏览器认证状态发给前端。

## 安装

需要 Python 3.10+ 和 Node.js 18+：

```powershell
cd rednote_collector
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m playwright install chromium

cd frontend
npm install
npm run build
cd ..
```

## 启动工作台

```powershell
.venv\Scripts\python.exe run_dashboard.py
```

它会启动 FastAPI、托管已经构建的前端，并打开：

```text
http://127.0.0.1:8789/social-radar
```

`/social-radar` 是“今日工作台”首页；原账号自查页面已迁移到
`/account-audit`。左侧导航还提供热点播报、选题中心、内容创作和数据复盘。
如果更新代码后仍看到旧页面，请先停止旧的 `run_dashboard.py` 进程，重新执行
上面的启动命令，再在浏览器中强制刷新（`Ctrl+F5`）。

不自动打开浏览器：

```powershell
.venv\Scripts\python.exe run_dashboard.py --no-browser
```

也可单独启动后端：

```powershell
.venv\Scripts\python.exe -m server.main
# 或
.venv\Scripts\uvicorn.exe server.main:app --host 127.0.0.1 --port 8789
```

前端开发模式（先启动后端）：

```powershell
cd frontend
npm run dev
```

## 加载已有数据

访问 `GET /api/dashboard/latest` 时，后端会自动查找 `output/profile_*.json` 中最新的一份。如果还没有对应的 dashboard，后端会先运行 analytics，因此不需要重新采集就能查看现有结果。

也可以独立运行分析：

```powershell
.venv\Scripts\python.exe -m analytics.engine output\profile_xxx.json
```

结果保存为 `output/dashboard_<user_id>_<timestamp>.json`。

## 输入主页开始分析

在工作台顶部粘贴 RedNote / 小红书用户主页链接，选择最近 10、20、40、60 或 100 篇，然后点击“开始分析”。HTTP 请求只创建本地后台任务；页面会轮询并显示检查登录、获取主页、作品列表、作品详情和分析阶段的进度。详情采集数与所选作品数一致。

`rednote.com/user/profile/...` 与 `xiaohongshu.com/user/profile/...` 两种主页链接均可输入；后者会在本机自动映射到同账号的 RedNote 页面。作品列表加载到底部后，采集器会点击“回到顶部”，等待首张卡片真正回到视口后再按顺序采集详情。

采集仍由唯一的 `collect_rednote.py` 完成，使用 `headless=False` 和持久化 `browser_profile/`。同一时间只运行一个采集任务，避免多个 Chromium 实例争用浏览器目录。

## 二维码登录与登录失效

若登录状态失效，任务会进入 `WAITING_LOGIN`，Chromium 保持打开。请在窗口中手动扫码登录；登录成功后任务会自动继续，不用再次点击开始。最长等待 300 秒。超时后任务会进入 `PAUSED_AUTH_REQUIRED`，重新点击开始即可再次打开登录流程。

`browser_profile/` 保存本机 Chromium 登录状态。不要删除、分享或提交它；登录失效并不表示数据被删除，只需重新扫码。工具不保存账号密码。

## 文件与 API

- `output/profile_*.json`：原始结构化采集结果
- `output/notes_*.csv`：作品简表
- `output/dashboard_*.json`：标准化分析数据
- `output/collection_report.md`：采集报告
- `debug/`：启用调试时的脱敏页面与被动网络候选

主要 API：

- `GET /api/health`
- `GET /api/dashboard/latest`
- `GET /api/dashboard/{analysis_id}`
- `GET /api/notes/{note_id}`
- `POST /api/analysis`
- `GET /api/tasks/{task_id}`
- `GET /api/home`
- `GET /api/content-projects`
- `POST /api/content-projects/from-idea/{idea_id}`
- `GET /api/content-projects/by-idea/{idea_id}`
- `PATCH /api/content-projects/{id}`
- `POST /api/content-projects/{id}/generate-titles`
- `POST /api/content-projects/{id}/generate-body`
- `POST /api/content-projects/{id}/generate-cover`
- `POST /api/content-projects/{id}/generate-hashtags`
- `POST /api/publications`
- `GET /api/publications`
- `GET /api/publications/{id}`
- `POST /api/publications/{id}/collect`
- `GET /api/publications/{id}/snapshots`
- `POST /api/publications/{id}/snapshots`
- `POST /api/publications/{id}/review`
- `POST /api/publications/{id}/ai-review`
- `POST /api/publications/{id}/next-idea`

## 发布记录与数据复盘

内容项目标记为“待发布”后，可在内容创作页点击“我已发布”，登记真实的
小红书或 RedNote 作品链接和发布时间。登记只保存发布结果，不会自动发布内容。

`/data-review` 支持浏览器更新数据和手动录入两种方式。每次成功更新都会在
`metric_snapshots` 中追加一条新快照，不覆盖历史；规则复盘会比较账号最近作品，
输出透明的复刻星级和证据。复盘后可以生成带有父选题、来源作品和来源复盘关系的
下一篇选题。浏览器采集失败不会删除发布记录或以前的成功快照。

## 直接运行采集器

```powershell
.venv\Scripts\python.exe collect_rednote.py "REDNOTE_PROFILE_URL" --max-notes 20 --detail-notes 20 --capture-json
```

浏览器固定以可视模式启动。`REDNOTE_LOGIN_TIMEOUT_SECONDS` 可调整人工登录等待秒数，工作台任务固定使用 300 秒。

## 测试

```powershell
.venv\Scripts\python.exe -m unittest discover -v
.venv\Scripts\python.exe -m py_compile collect_rednote.py analytics\*.py server\*.py run_dashboard.py
cd frontend
npm run build
```

系统按当前产品规则处理互动字段：作品的点赞、收藏、评论、分享如果没有采集到，统一按 `0` 计算和展示。新采集的成功详情也会把缺失互动写为 `0`；旧 raw JSON 不会被改写，但生成 dashboard 时同样按 `0` 处理。平台显示评论数与实际加载评论数组长度分别保留。

## 安全说明

`.gitignore` 排除了 `browser_profile/`、`auth/`、`*.storage.json`、`debug/`、输出数据、前端依赖和构建结果。已有 URL 与网络候选输出仍沿用采集器的 token、签名、授权信息脱敏逻辑。请始终把本工具绑定在 `127.0.0.1`，不要直接暴露到公网。

