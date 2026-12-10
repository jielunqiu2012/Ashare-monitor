# A股市场监控与复盘系统

个人使用的 A 股市场监控与每日复盘工具，**仅作决策辅助，不做自动交易**。全部服务 Docker 化；数据全部来自真实公开接口，取不到的数据明确标注"不可用"及原因，绝不编造数字，也不用旧数据冒充实时数据。

- 使用说明书：[docs/使用说明书.md](docs/使用说明书.md)
- 界面截图：[docs/screenshots/](docs/screenshots/)

## 架构

| 服务 | 说明 |
| --- | --- |
| `frontend` | Next.js 16 + React + TypeScript + ECharts，端口 3000，`/api/*` 反向代理到后端 |
| `backend` | Python FastAPI：只读查询 + 触发刷新任务；端口 8000 仅绑定 127.0.0.1 |
| `worker` | 独立容器：执行采集入库、任务队列、指标计算 |
| `postgres` | PostgreSQL 16（SQLAlchemy 2 + Alembic，数据存 Docker volume） |
| `migrate` | 一次性迁移容器（`alembic upgrade head`） |
| `redis` / `backup` | 可选 profile：预留 Redis（v1 不启用）；定时备份 |

数据源（免费公开接口，经 AKShare 调用）：新浪（个股/ETF 行情、指数 5 分钟线）、腾讯（换手率/量比/主力净流入、指数日线）、同花顺（行业/概念/资金流/板块历史）、东方财富数据中心（涨跌停池、ETF 净值）、上交所/深交所（ETF 份额）、乐咕（涨跌家数交叉校验）。

## 快速开始

前置：Docker 24+ 与 Docker Compose v2。

```bash
./scripts/start.sh      # 首次会自动生成 .env（随机数据库密码），构建并启动，等待健康检查通过
# 浏览器打开 http://localhost:3000，点击顶部「刷新全部数据」（约 2~4 分钟）
```

| 操作 | 命令 |
| --- | --- |
| 启动 | `./scripts/start.sh`（可加 `--profile backup` 启用定时备份） |
| 停止（保留数据） | `./scripts/stop.sh` |
| 重建镜像 | `./scripts/rebuild.sh` |
| 备份数据库 | `./scripts/backup.sh`（输出到 `backups/`） |
| 恢复数据库 | `./scripts/restore.sh backups/<文件>.sql.gz` |
| 运行测试 | `docker compose --profile test run --rm test` |
| 查看日志 | `docker compose logs -f worker backend` |

## 不用 Docker 本地开发

```bash
# 后端（Python 3.12，需要本地 PostgreSQL）
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://astock:astock@localhost:5432/astock
alembic upgrade head
uvicorn app.main:app --port 8000 &            # API
python -m app.worker.main &                   # worker
pytest -q                                     # 测试（会创建/删除临时数据库）
# 前端
cd ../frontend && npm install && npm run build && npx next start -p 3000
```

## 配置（`.env`）

`POSTGRES_*` 数据库账号；`FRONTEND_PORT`/`BACKEND_HOST_PORT` 端口；`LOG_LEVEL`；`BACKUP_INTERVAL_HOURS`/`BACKUP_KEEP` 备份周期与保留份数；`TUSHARE_TOKEN`、`REDIS_URL` 预留。密钥只放 `.env`（已在 `.gitignore`），代码与 Git 中不含密钥。时区固定 Asia/Shanghai。

## 数据原则

- 无模拟/假数据；缺失即"不可用"并说明原因。每条数据记录来源、交易日、更新时间；盘中与收盘分开存储（`phase`）。
- 盘中成交额只与前一交易日**同一时刻**的累计值比较。
- 情绪评分缺失分项时按有效权重归一化并显示覆盖率，不按 0 分计。
- 资金流向标注供应商口径，不称为真实机构资金流入。
- ETF 的成交额变化 / 份额变化 / 净值变化分列；份额标注实际披露日期；折溢价用净值日当天收盘价计算。
- 接口失败显示错误状态；非交易日显示最近一个交易日。

## 常见问题

- **东方财富 push2 行情被屏蔽**：已改用新浪/腾讯/同花顺为主；东财仅用于数据中心类接口（涨跌停池、ETF 净值）。
- **深交所 ETF 份额偶发 SSL 失败**：自动重试，仍失败则下次刷新补齐。深交所列表不带统计日期，系统按 T-1 记录（页面有说明），深市份额历史需逐日累积。
- **同花顺 3/5 日资金流行数不全**：覆盖率检查并提示。
- **worker 容器重启 / 退出码 139**：AKShare 的 JS 引擎（py_mini_racer/V8）非线程安全；已通过全局锁（`providers/v8_guard.py`）和同花顺串行化规避。
- **个股资金流**较慢（每个窗口约 30–50 秒），不在「刷新全部」内，需在资金流向页单独触发。
- 免费接口字段可能变化：解析器会明确报"缺少字段"并记录到数据状态页，而不是静默填值。

## 目录

```
backend/   FastAPI、worker、providers（数据源适配）、indicators（独立指标模块）、services、alembic、tests
frontend/  Next.js 页面（8 个导航页 + 数据状态页）
scripts/   启停/重建/备份/恢复
docs/      使用说明书、截图
```
