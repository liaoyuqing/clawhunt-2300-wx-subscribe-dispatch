# 会员小程序订阅消息模板注册表与发送服务

本仓库实现会员小程序端订阅消息的统一出口：9 个业务场景的模板注册表与字段映射、领域事件消费、活动提醒定时扫描、订阅额度扣减、微信 `subscribeMessage.send` 调用、指数退避重试、事件幂等、发送流水落库与失败排查接口。

- 工单编号：2300（S3-MINI-082）
- 类别：backend
- 技术栈：Python 3.11 / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16 / Redis
- 测试：136 个自动化用例，含真实 PostgreSQL 16 集成测试

## 1. 交付内容

| 交付项 | 位置 |
| --- | --- |
| 模板注册表（9 场景、字段映射、微信类型规则） | `app/templates/registry.py`、`app/templates/types.py` |
| 9 场景离线 payload 样例导出（不连库） | `scripts/export_scene_samples.py`、`docs/evidence/scene-samples.json` |
| 领域事件消费者 | `app/services/events.py` |
| 每 10 分钟活动提醒扫描 | `app/services/reminders.py`、`app/scheduler.py` |
| 发送编排（幂等、额度、重试、日志） | `app/services/dispatch.py` |
| 订阅额度契约与本地实现 | `app/services/quota.py` |
| 微信发送客户端与 access token | `app/services/wechat.py` |
| 内容安全检查（手机号 / 邮箱 / 微信号 / 金额） | `app/services/content_guard.py` |
| 发送日志表与迁移 | `alembic/versions/0001_subscribe_dispatch.py` |
| 内部 API（事件接入、扫描、日志查询、模板目录） | `app/api/routes.py` |
| 自动化测试 | `tests/` |
| 测试实测记录 | `docs/test-report.md`、`docs/evidence/pytest.log` |

## 2. 目录结构

```
app/
  api/            HTTP 接口与请求响应模型
  services/       事件消费、发送编排、额度、成员目录、微信客户端、内容检查、提醒扫描
  templates/      9 个场景的注册表与微信字段类型规则
  config.py       环境变量配置
  container.py    依赖装配
  models.py       SQLAlchemy 模型
  db.py           引擎与会话
  main.py         FastAPI 应用工厂
  scheduler.py    提醒扫描常驻进程
alembic/          迁移脚本
tests/            单元测试与 PostgreSQL 集成测试
docs/             实测报告与原始测试日志
scripts/          测试库准备脚本
```

## 3. 环境变量

所有配置与密钥只从环境变量读取，仓库内没有任何真实模板 ID、AppID、密钥或数据库口令。

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | 是 | PostgreSQL 连接串，例如 `postgresql+psycopg://USER:***@DB_HOST:5432/DB_NAME` |
| `WX_TPL_SIGNUP_RESULT` | 是 | 报名结果模板 ID |
| `WX_TPL_REVIEW_RESULT` | 是 | 闭门会审核结果模板 ID |
| `WX_TPL_WAITLIST_RESULT` | 是 | 候补结果模板 ID |
| `WX_TPL_EVENT_REMINDER` | 是 | 活动开始提醒模板 ID |
| `WX_TPL_SURVEY_INVITE` | 是 | 问卷邀请模板 ID |
| `WX_TPL_HANDOFF_REPLIED` | 是 | 人工回复模板 ID |
| `WX_TPL_BUTLER_REPLY` | 是 | 管家回复模板 ID |
| `WX_TPL_POST_REVIEW` | 是 | 动态审核结果模板 ID |
| `WX_TPL_DEACTIVATION_PROGRESS` | 是 | 注销进度模板 ID |
| `WX_ACCESS_TOKEN` | 否 | 仅供本地桩/联调注入的静态 token；生产由 TokenProvider 用 AppID/Secret 换短期 token 并按 expires_in 缓存（默认 7200 秒、提前 300 秒刷新），token 不写入日志 |
| `WX_APP_ID` / `WX_APP_SECRET` | 否 | 没有静态 token 时用于换取 token（带缓存） |
| `WX_API_BASE` | 否 | 微信 API 根地址，默认 `https://api.weixin.qq.com` |
| `WX_HTTP_TIMEOUT_SECONDS` | 否 | 微信 HTTP 超时，默认 5 |
| `WX_SEND_MAX_RETRIES` | 否 | 繁忙错误最大重试次数，默认 3 |
| `WX_SEND_RETRY_BASE_SECONDS` | 否 | 指数退避基数，默认 0.5 |
| `APP_TIMEZONE` | 否 | 消息时间展示时区，默认 `Asia/Shanghai` |
| `REDIS_URL` | 否 | 多副本部署时的提醒扫描锁 |
| `INTERNAL_API_TOKEN` | 否 | 设置后内部接口要求 `X-Internal-Token` 头 |
| `REMINDER_INTERVAL_SECONDS` | 否 | 扫描间隔，默认 600 |
| `REMINDER_GRACE_SECONDS` | 否 | 扫描窗口宽限，默认 300 |

任一模板 ID 缺失时，该场景不会调用微信接口，日志记录 `failed / template_not_configured`，避免误发。

## 4. 运行

### 4.1 安装

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

### 4.2 建库与迁移

在目标 PostgreSQL 16 实例上创建数据库后执行：

```bash
export DATABASE_URL="postgresql+psycopg://USER:***@DB_HOST:5432/DB_NAME"
alembic upgrade head
```

迁移创建 5 张表：`subscribe_send_logs`、`subscribe_event_receipts`、`subscribe_quotas`、`member_channels`、`event_reminder_sources`，均带业务审计列（id、org_id、site_id、created_at、created_by、updated_at、deleted_at）。

### 4.3 启动接口

```bash
uvicorn --factory app.main:create_app --port 8080
```

### 4.4 启动提醒扫描

```bash
python -m app.scheduler
```

扫描立即执行一次，之后每 `REMINDER_INTERVAL_SECONDS` 秒执行一次；配置 `REDIS_URL` 后使用 Redis 锁，多个副本同一时刻只有一个实例扫描。

### 4.5 接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/healthz` | 存活探针 |
| GET | `/api/v1/readyz` | 数据库连通性探针 |
| POST | `/api/v1/internal/events` | 接入领域事件 |
| POST | `/api/v1/internal/reminders/scan` | 手动触发一次提醒扫描 |
| GET | `/api/v1/subscribe-logs` | 按 member_id / scene / result 查询发送日志（含失败原因） |
| GET | `/api/v1/templates` | 9 个场景目录与模板 ID 是否已配置 |

## 5. 9 个场景的字段对照表

字段键与微信模板关键词一一对应；`thing` 最多 20 字、`phrase` 最多 5 字、`time` 渲染为“YYYY年M月D日 HH:mm”，超长按类型截断（省略号计入长度）。

| 场景 | 含义 | 模板 ID 变量 | 领域事件（变体） | 字段映射 | 小程序页面 |
| --- | --- | --- | --- | --- | --- |
| signup_result | 报名结果 | WX_TPL_SIGNUP_RESULT | signup.created | thing1 活动名称；phrase2 报名结果（报名成功/报名失败）；time3 活动时间；thing4 活动地点 | pages/events/detail?event_id= |
| review_result | 闭门会审核结果 | WX_TPL_REVIEW_RESULT | signup.reviewed | thing1 活动名称；phrase2 审核结果（审核通过/未通过）；thing3 审核说明；time4 通知时间 | pages/events/detail?event_id= |
| waitlist_result | 候补结果 | WX_TPL_WAITLIST_RESULT | signup.promoted（promoted）/ waitlist.expired（expired） | thing1 活动名称；phrase2 候补结果（候补成功/未能递补）；thing3 后续安排；time4 活动时间 | pages/events/detail?event_id= |
| event_reminder | 活动开始提醒 | WX_TPL_EVENT_REMINDER | 扫描窗口（24h / 2h） | thing1 活动名称；time2 开始时间；thing3 提醒说明（24 小时/2 小时）；thing4 活动地点 | pages/events/detail?event_id= |
| survey_invite | 问卷邀请（仅已签到者） | WX_TPL_SURVEY_INVITE | survey.opened | thing1 问卷名称；thing2 所属活动；time3 截止时间；thing4 填写说明 | pages/surveys/fill?survey_id= |
| handoff_replied | 人工回复 | WX_TPL_HANDOFF_REPLIED | support.replied | thing1 咨询主题；thing2 回复摘要；time3 回复时间；phrase4 处理状态（已回复） | pages/support/ticket?ticket_id= |
| butler_reply | 管家回复 | WX_TPL_BUTLER_REPLY | butler.reply_ready | thing1 服务事项；thing2 管家回复；time3 回复时间 | pages/butler/thread?thread_id= |
| post_review | 动态审核结果 | WX_TPL_POST_REVIEW | post.rejected | thing1 动态标题；phrase2 审核结果（已通过/未通过）；thing3 处理说明；time4 审核时间 | pages/community/post?post_id= |
| deactivation_progress | 注销进度 | WX_TPL_DEACTIVATION_PROGRESS | deactivation.progress | character_string1 申请单号；phrase2 当前进度（已提交/审核中/已完成）；thing3 进度说明；time4 更新时间 | pages/account/deactivation?request_id= |

页面参数使用业务引用号（event_id、survey_id、ticket_id 等），不包含手机号、邮箱、微信号等个人信息。

## 6. 领域事件与提醒

| 事件 | 场景 | 变体 | data 关键字段 |
| --- | --- | --- | --- |
| signup.created | signup_result | - | member_id、event_ref、event_title、signup_status、starts_at、location |
| signup.reviewed | review_result | - | member_id、event_ref、event_title、decision、note、reviewed_at |
| signup.promoted | waitlist_result | promoted | member_id、event_ref、event_title、starts_at |
| waitlist.expired | waitlist_result | expired | member_id、event_ref、event_title、starts_at |
| survey.opened | survey_invite | - | survey_ref、survey_title、event_title、closes_at、instruction、attendees[]（仅 checked_in=true） |
| support.replied | handoff_replied | - | member_id、ticket_ref、subject、reply_excerpt、replied_at |
| butler.reply_ready | butler_reply | - | member_id、thread_ref、service_title、reply_excerpt、replied_at |
| post.rejected | post_review | - | member_id、post_ref、post_title、decision、reason、reviewed_at |
| deactivation.progress | deactivation_progress | - | member_id、request_ref、stage、note、updated_at |

事件体使用 `extra="forbid"` 校验，未知字段直接拒绝，避免把手机号等敏感字段混入消息上下文。

活动提醒由 `python -m app.scheduler` 每 10 分钟扫描 `event_reminder_sources` 读模型：命中“开始前 24 小时窗口”与“开始前 2 小时窗口”各发送一次，幂等键为 `event_reminder:{event_id}:{member_id}:{window}`。

## 7. 发送流水线

1. 从环境变量解析模板 ID；未配置则记录 failed / template_not_configured，不调用微信。
2. 注册表渲染字段并校验类型规则；内容安全检查扫描每个字段与 page，命中手机号、邮箱、微信号、金额则 failed / content_policy，不发送、不写原始内容。
3. 通过成员目录把 member_id 解析为小程序 openid；缺失则 failed / missing_openid，且不占用幂等键。
4. 以 `(org_id, dedupe_key)` 唯一约束插入 `subscribe_event_receipts` 抢占事件，其中 `dedupe_key = 事件类型:事件 id:member_id`（活动提醒为 `event_reminder:事件id:member_id:窗口`）。一个事件类型只路由到一个场景/变体，因此不同场景之间不会互相碰撞；同一事件重复投递会命中唯一约束，直接返回 duplicate，不再发送。
5. 调用订阅授权域 `consume_quota` 原子扣减；额度为 0 时记录 skipped_no_quota，桩与真实客户端均不被调用。
6. 调用 `subscribeMessage.send`；系统繁忙（-1、45009、45011）按 0.5s、1s、2s 指数退避重试，最多 3 次（合计 4 次调用）。
7. 43101（用户拒收或额度不足）不重试，并把该成员该模板的额度清零。
8. 写 `subscribe_send_logs`：member_id、scene、template_id、payload 摘要（SHA-256 + 脱敏预览）、result（sent / skipped_no_quota / failed）、errcode、retry_count、failure_reason，并回写回执状态。

幂等语义为 at-most-once：事件被回执抢占后即使进程崩溃也不会重发；失败可从日志查询，由上游以新事件 id 重放。

## 8. 对接点（其他工单）

| 对接点 | 本仓库契约 | 替换方式 |
| --- | --- | --- |
| access_token 公共组件 | `AccessTokenProvider.get_token()` | 已支持静态 `WX_ACCESS_TOKEN` 与 client_credential 兜底；组件就绪后注入其客户端即可 |
| 订阅授权域 | `QuotaPort.consume / reset / grant` | 默认 `SqlQuotaStore` 读写 `subscribe_quotas`，可替换为授权域 RPC |
| 会员 openid | `MemberDirectoryPort.openid_for()` | 默认读取 `member_channels`，可替换为会员域接口 |
| 领域事件源 | `POST /api/v1/internal/events` | 消息队列消费者可复用 `EventConsumer.handle()` |
| 活动与报名数据 | `event_reminder_sources` 读模型 | 由活动/报名域写入，或以视图/接口适配器提供 |
| 微信发送 | `WechatClient.send()` | 默认 HTTP 实现；无凭据时使用 `StubWechatClient`，调用被完整记录 |

## 9. 测试与实测

### 9.1 准备测试库

```bash
export TEST_ADMIN_URL="postgresql://USER:***@DB_HOST:5432/postgres"
export TEST_DB_NAME=clawhunt2300
python scripts/prepare_test_db.py
```

或直接执行 `CREATE DATABASE clawhunt2300;`。

### 9.2 执行

```bash
export TEST_DATABASE_URL="postgresql+psycopg://USER:***@DB_HOST:5432/clawhunt2300"
export TEST_REDIS_URL="redis://REDIS_HOST:6379/15"   # 可选，用于扫描锁用例
python -m pytest -q
```

测试夹具会清空 public schema 并执行真实 Alembic 迁移，随后每个用例前截断业务表，因此不会污染其他数据。

### 9.3 实测结果

- 命令：`python -m pytest -q`
- 结果：`136 passed`，耗时 102.45 秒（PostgreSQL 16.16 + Redis 3.0.504 实测）
- 环境：Python 3.11.9、FastAPI 0.115.6、SQLAlchemy 2.0.36、Alembic 1.14.0、psycopg 3.2.3
- 原始日志：`docs/evidence/pytest.log`
- 详细报告：`docs/test-report.md`

### 9.4 离线导出 9 场景样例

```bash
python scripts/export_scene_samples.py    # 不连接 PG/Redis，固定输入，输出确定
```

输出 `docs/evidence/scene-samples.json`：9 个场景各 1 条 payload 样例（模板 ID 为 demo 值、数据全部虚构），覆盖 thing 截断到 20 字、phrase≤5、time 渲染与 page 路径。signup_result 样例：

```json
{
  "scene": "signup_result",
  "event": "signup.created",
  "variant": null,
  "template_id": "demo-template-signup_result",
  "page": "pages/events/detail?event_id=EV-2026-0918",
  "keywords": [
    {"key": "thing1", "type": "thing", "value": "2026 秋季产品设计与增长闭门交流会…", "limit": 20, "within_limit": true},
    {"key": "phrase2", "type": "phrase", "value": "报名成功", "limit": 5, "within_limit": true},
    {"key": "time3", "type": "time", "value": "2026年9月18日 19:30", "limit": null, "within_limit": true},
    {"key": "thing4", "type": "thing", "value": "上海 · 静安设计中心 3F", "limit": 20, "within_limit": true}
  ]
}
```

该脚本只导入模板注册表与字段格式化函数，不打开数据库或 Redis，可直接运行复核；样例 JSON 已随仓库提交。
## 10. 验收条款对应

| 验收条款 | 实现 | 测试 |
| --- | --- | --- |
| 1. 9 个场景字段映射各有单元测试，超长 thing 截断到 20 字以内 | `app/templates/registry.py`、`app/templates/types.py` | `tests/test_scene_mapping.py`（9 场景参数化 + 截断断言）、`tests/test_types.py`、`tests/test_registry.py` |
| 2. 额度为 0 不调用微信并记录 skipped_no_quota | `app/services/dispatch.py`、`app/services/quota.py` | `tests/test_dispatch_quota.py`（断言桩调用数为 0） |
| 3. 繁忙错误重试 3 次后 failed；43101 不重试且额度清零 | `app/services/dispatch.py` | `tests/test_dispatch_retry.py`（4 次调用、3 次退避、额度归零） |
| 4. 同一事件重复投递只发送 1 次 | `subscribe_event_receipts` 唯一约束 + `app/services/events.py` | `tests/test_idempotency.py`（串行重复与并发重复） |
| 5. 9 个场景 payload 均不含手机号、邮箱与金额 | `app/services/content_guard.py` + 注册表白名单字段 | `tests/test_content_guard.py`（9 场景样例扫描 + 脏数据拒绝） |

## 11. 已知边界

- 未使用客户真实微信凭据，`subscribeMessage.send` 的协议形状由 `httpx.MockTransport` 覆盖；接入时配置 `WX_ACCESS_TOKEN` 或 AppID/Secret 即可走真实接口。
- 订阅额度表是本单的本地实现；正式环境应替换为订阅授权域（同一 `QuotaPort` 契约）。
- 微信模板 ID 与关键词需在微信后台按第 5 节表格配置；关键词不一致时微信返回错误码并落库，代码不会自行改写模板。
- 事件幂等为 at-most-once：抢占后崩溃不会重发；失败重放需上游生成新事件 id。
- 提醒扫描默认单实例；多副本部署时配置 `REDIS_URL` 启用扫描锁。
- 金额在本服务内既不出现在消息内容，也没有金额类字段；业务金额仍以“分”为单位由其他服务保存。