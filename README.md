# HoldLedger

HoldLedger 是一个可本地独立运行的多租户预约与票务交易后端系统，覆盖租户与组织、票务目录、
库存、订单、模拟支付、退款、通知和可观测性。PostgreSQL 是库存与交易状态的唯一事实来源，
系统通过 Transactional Outbox、RabbitMQ 和幂等消费者保证异步消息的可靠投递与处理。

当前版本：**HoldLedger 1.0.1**，阶段 1–8 已全部完成。

## 当前能力

- Python 3.12、FastAPI、Pydantic v2、SQLAlchemy 2 与 Alembic 工程基线。
- `domain`、`application`、`infrastructure`、`api` 的明确依赖方向。
- PostgreSQL 16、Redis、RabbitMQ 与 Celery 的本地 Compose 环境。
- 租户、组织、用户、成员关系和刷新会话数据模型。
- Access JWT、HttpOnly refresh Cookie、刷新令牌轮换与重用检测。
- 四类租户角色和统一 RBAC 依赖。
- PostgreSQL `FORCE ROW LEVEL SECURITY` 租户隔离。
- 追加式审计日志和真实审计查询页面。
- 场馆、活动、场次、票种和 PostgreSQL 库存账本。
- `Idempotency-Key` 下单、实时库存查询和待支付订单取消。
- `SELECT FOR UPDATE` 固定顺序锁库存，数据库检查约束阻止超卖。
- RESERVE / CONFIRM_SALE / RELEASE 库存流水。
- HMAC-SHA256 模拟支付回调和时间戳窗口校验。
- 支付事件唯一键、重复回调幂等、金额与币种校验。
- `PENDING_PAYMENT → PAID / CANCELLED` 状态机。
- Celery Beat 每 30 秒扫描超时订单，使用 `SKIP LOCKED` 并释放库存。
- 管理端支付与回调页面，展示 `PROCESSED / DUPLICATE / REJECTED`。
- PostgreSQL Transactional Outbox，业务状态与事件在同一事务提交。
- 独立 Outbox Relay，通过 `SKIP LOCKED` 抢占、租约恢复和发布确认推进事件。
- RabbitMQ direct exchange、通知/退款队列、至少一次投递和消费者数据库去重。
- 幂等模拟退款：`PAID → REFUNDING → REFUNDED`，重复消息不会重复推进订单。
- Celery 指数重试与死信队列，故障耗尽后消息进入 `holdledger.dead`。
- 管理端通知与消息页，展示 Outbox、通知投递和退款真实状态。
- Prometheus 指标：请求量、状态码、P95 延迟、订单成功率和库存冲突。
- Outbox 积压、最老未发布事件年龄、用户消费结果和消费失败指标。
- Celery prefork 多进程指标聚合，Worker 指标独立暴露。
- Prometheus 7 条可靠性告警规则和 Grafana 自动配置仪表盘。
- Request ID 与 W3C Trace ID 从 HTTP 传播至 Outbox、Relay 和 Celery 消费日志。
- 管理端“可观测性”页面展示真实指标快照和监控入口。
- 31 个快速测试覆盖状态机、安全、API、消息和可观测性契约。
- 6 个真实 PostgreSQL、Redis、RabbitMQ 集成测试。
- k6 100 VU 争抢 12 张真实库存：12 成功、88 冲突、0 超卖。
- 压测结果同时用客户端计数、Prometheus 和 PostgreSQL 三方交叉核验。
- 一条 `make demo` 完成真实下单、支付、退款和异步通知演示。
- GitHub Actions 覆盖快速测试、真实依赖集成、前端构建和容器构建。
- 手动 Full-stack workflow 可启动完整 Compose 并执行 100 VU k6 验收。
- 完整架构、ER、API、可靠性、可观测性、测试和演示文档索引。
- PostgreSQL、Redis、RabbitMQ 真实就绪探测。
- JSON 结构化日志、请求 ID、W3C Trace ID 传播和统一错误结构。
- OpenAPI 文档、存活/就绪检查和最小 React/Vite 管理端。
- 认证、令牌、RBAC、API Cookie 与迁移安全测试。

本项目不包含真实支付或真实退款通道，模拟退款当前为每单一次全额退款，
且不返还已售库存。生产部署前仍需完成安全、容量和数据保留策略评审。
界面不会展示伪造的订单量、并发量或运行指标。

阶段 1–8 的逐项验证记录见
[docs/verification-stage-1.md](docs/verification-stage-1.md) 和
[docs/verification-stage-2.md](docs/verification-stage-2.md)、
[docs/verification-stage-3.md](docs/verification-stage-3.md)、
[docs/verification-stage-4.md](docs/verification-stage-4.md)、
[docs/verification-stage-5.md](docs/verification-stage-5.md)、
[docs/verification-stage-6.md](docs/verification-stage-6.md)、
[docs/verification-stage-7.md](docs/verification-stage-7.md)、
[docs/verification-stage-8.md](docs/verification-stage-8.md)。管理端视觉令牌与组件规则见
[docs/design-system.md](docs/design-system.md)。

## 快速启动

前置条件：Docker Engine 或 Docker Desktop，并支持 Docker Compose v2。

```bash
cp .env.example .env
docker compose up --build
```

首次启动会运行 Alembic 迁移并创建本地演示租户：

| 配置 | 默认值 |
|---|---|
| 租户 slug | `demo` |
| 管理员邮箱 | `admin@example.com` |
| 管理员密码 | `.env` 中的 `HOLDLEDGER_BOOTSTRAP_ADMIN_PASSWORD` |

默认密码只用于本机演示，使用前应修改 `.env`。

完整交易演示：

```bash
make demo
```

服务地址：

| 服务 | 地址 |
|---|---|
| 管理端 | http://localhost:8080 |
| API | http://localhost:8000 |
| OpenAPI | http://localhost:8000/docs |
| RabbitMQ 管理端 | http://localhost:15672 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

停止并保留数据：

```bash
docker compose down
```

同时删除本地卷：

```bash
docker compose down -v
```

## 本地开发

```bash
uv sync
uv run uvicorn holdledger.main:app --reload

cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

前端开发服务器会把 `/health`、`/api`、`/docs` 和 `/openapi.json` 代理到
`http://localhost:8000`。

## 认证与租户隔离

- 登录成功后只有短期 access token 返回 JSON，长期 refresh token 写入 HttpOnly Cookie。
- Access token 只保存在浏览器内存，不写入 `localStorage`。
- Refresh token 每次续期都会轮换；已轮换凭证再次出现时，会撤销整个 token family。
- JWT 包含用户、租户、会话和成员版本，但角色权限始终以数据库中的当前成员关系为准。
- 每个认证事务使用 `set_config('app.tenant_id', ..., true)` 注入租户上下文。
- `organizations`、`memberships`、`refresh_sessions` 和 `audit_logs` 都启用了强制 RLS。
- 客户端不能通过请求参数切换租户；租户来自已校验令牌和服务端成员查询。

角色权限：

| 角色 | 权限 |
|---|---|
| `TENANT_ADMIN` | 全部租户管理、交易、退款、通知和 Outbox 权限 |
| `OPERATOR` | 目录、库存、订单、退款、通知和 Outbox 运营权限 |
| `SUPPORT` | 租户、订单与通知读取 |
| `VIEWER` | 租户、组织和票务目录只读 |

完整文档入口见 [docs/README.md](docs/README.md)。接口清单见 [docs/api.md](docs/api.md)，安全设计见
[docs/authentication-and-tenancy.md](docs/authentication-and-tenancy.md)，指标与告警设计见
[docs/observability.md](docs/observability.md)，测试与压测矩阵见
[docs/testing.md](docs/testing.md)。

## 验证

```bash
uv run ruff check .
uv run pytest -m "not integration"
cd frontend && pnpm typecheck && pnpm build
```

完整容器回归：

```bash
docker compose config
docker compose up --build --wait
curl http://localhost:8000/health/ready
```

集成测试使用本地 PostgreSQL 应用角色：

```bash
make test-integration
```

真实 100 VU 防超卖验收：

```bash
make loadtest
```

GitHub Actions：

- `CI`：快速测试、真实依赖集成、前端构建和容器构建。
- `Full-stack contention acceptance`：手动启动完整环境并运行 k6。

## 目录

```text
src/holdledger/domain         角色、权限和租户身份领域对象
src/holdledger/application    认证用例、身份端口和错误契约
src/holdledger/infrastructure 数据库、缓存、消息和可观测性适配器
src/holdledger/api            HTTP 路由、Schema、中间件和错误映射
src/holdledger/bootstrap      幂等本地演示数据初始化
frontend                      React/Vite 管理端
migrations                    Alembic 迁移历史
tests                         单元、集成和并发测试
docs                          架构、一致性与运行文档
observability                 Prometheus 配置、告警规则和 Grafana 仪表盘
loadtest                      k6 并发争抢脚本与运行说明
scripts                       本地交易演示脚本
```

## 设计边界

- PostgreSQL 是身份、库存与交易状态的唯一事实来源。
- Redis 只用于缓存、限流和短时辅助数据。
- 订单、库存、审计与 Outbox 在同一数据库事务中提交。
- RabbitMQ 采用至少一次投递语义，消费者必须依赖消息 ID 实现幂等。
- PostgreSQL 仍是库存和交易状态的唯一事实来源，消息队列不承担最终账本。
- 模拟支付不接触真实支付机构、银行卡或持卡人信息。

详细阶段计划和架构约束见 [docs/architecture.md](docs/architecture.md)，
可靠性边界与重试策略见 [docs/reliability.md](docs/reliability.md)。

版本变更见 [CHANGELOG.md](CHANGELOG.md)。

