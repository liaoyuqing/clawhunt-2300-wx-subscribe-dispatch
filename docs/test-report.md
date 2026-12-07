# 测试实测报告（2300 订阅消息模板注册表与发送服务）

- 执行日期：2026-12-07
- 执行环境：Windows（PowerShell）、Python 3.11.9
- 依赖版本：FastAPI 0.115.6、SQLAlchemy 2.0.36、Alembic 1.14.0、psycopg 3.2.3、redis-py 6.4.0、pytest 8.4.2
- 数据库：PostgreSQL 16.16（pgvector 0.8.7），独立测试库 `clawhunt2300`
- 缓存：Redis 3.0.504（`db=15`，仅扫描锁用例）
- 原始日志：`docs/evidence/pytest.log`

## 1. 命令与结果

测试库由夹具自动重置：清空 public schema，执行真实 Alembic 迁移 `0001_subscribe_dispatch`，随后每个用例前截断业务表。

```bash
export TEST_DATABASE_URL="postgresql+psycopg://USER:***@DB_HOST:5432/clawhunt2300"
export TEST_REDIS_URL="redis://REDIS_HOST:6379/15"
python -m pytest -p no:warnings -q
```

实测输出：

```
136 passed in 102.45s (0:01:42)
```

- 用例总数：136
- 通过：136
- 失败：0
- 跳过：0（未配置 Redis 时扫描锁用例会跳过；本次已配置真实 Redis，故全部执行）
- 退出码：0

## 2. 用例分布

| 文件 | 用例数 | 覆盖内容 |
| --- | --- | --- |
| tests/test_types.py | 16 | thing / phrase / name / time / date / number / character_string 截断与格式化，非法值拒绝 |
| tests/test_registry.py | 13 | 9 场景存在性、模板 ID 环境变量、变体、字面量、非法选择与页面校验、摘要稳定性 |
| tests/test_scene_mapping.py | 27 | 验收 1：9 场景字段逐项类型规则（9）、超长 thing 截断（9）、模板 ID 归属（9） |
| tests/test_content_guard.py | 21 | 验收 5：9 场景样例无个人/金额内容（9）、9 场景脏数据拒发（9）、检查规则与误报对照（3） |
| tests/test_dispatch_quota.py | 6 | 验收 2：额度为 0、无额度行、成功扣减、模板未配置、缺少 openid、摘要与预览落库 |
| tests/test_dispatch_retry.py | 6 | 验收 3：繁忙重试 3 次、重试后成功、43101 清零额度、非繁忙不重试、传输错误重试 |
| tests/test_idempotency.py | 3 | 验收 4：串行重复、并发重复、同事件不同成员 |
| tests/test_events.py | 14 | 9 类事件映射、问卷只发已签到、未知事件、非法数据、多余字段、重复投递 |
| tests/test_reminders.py | 6 | 24 小时/2 小时窗口、窗口外忽略、重复扫描、多成员、零额度 |
| tests/test_api.py | 10 | 事件接入、提醒扫描、日志过滤、模板目录、健康检查、内部令牌 |
| tests/test_schema.py | 4 | 迁移版本、模型与迁移零差异、审计列、result 检查约束 |
| tests/test_wechat.py | 8 | token 缓存与刷新、send 请求体、错误码、网络错误、非 200、桩记录 |
| tests/test_scan_lock.py | 1 | Redis 扫描锁互斥与释放（真实 Redis） |
| tests/test_scene_samples.py | 1 | 离线样例导出：9 场景齐全、两次导出完全一致、不连库 |

## 3. 验收条款逐条实测

### 验收 1：9 个场景字段映射各有单元测试，超长 thing 截断到 20 字以内

- 用例：`tests/test_scene_mapping.py::test_scene_fields_respect_wechat_type_rules`（9 个参数化用例，每个场景一条）
- 用例：`tests/test_scene_mapping.py::test_long_thing_values_are_truncated_to_twenty`（9 个参数化用例）
- 断言：每个场景字段集合与注册表一致；thing 长度 ≤20、phrase ≤5、time 匹配“YYYY年M月D日 HH:mm”；超长 thing 以省略号结尾且仍 ≤20。
- 补充：`tests/test_types.py::test_thing_is_truncated_to_twenty_characters` 断言长度恰为 20。

### 验收 2：额度为 0 时不调用微信接口并记录 skipped_no_quota

- 用例：`tests/test_dispatch_quota.py::test_zero_quota_skips_without_calling_wechat`
- 断言：结果 `skipped_no_quota`；桩调用列表为空；日志 result、retry_count=0、errcode 为空；回执状态同步为 `skipped_no_quota`。
- 补充：`test_missing_quota_row_is_treated_as_zero` 覆盖“从未授权”的情况。

### 验收 3：系统繁忙错误重试 3 次后记录 failed；43101 不重试且额度清零

- 用例：`tests/test_dispatch_retry.py::test_busy_error_is_retried_three_times_then_failed`
- 断言：桩被调用 4 次（1 次首发 + 3 次重试）；退避间隔 0.5s、1.0s、2.0s；结果 failed；errcode=-1；retry_count=3。
- 用例：`test_43101_is_not_retried_and_clears_quota`
- 断言：只调用 1 次；retry_count=0；结果 failed；errcode=43101；该成员该模板额度由 5 变为 0。
- 补充：`test_retry_stops_on_success`（第 3 次成功）、`test_non_busy_error_is_not_retried`（40003 不重试）、`test_transport_error_is_retried_then_recorded`（网络错误按繁忙处理并落库）。

### 验收 4：同一事件重复投递只发送 1 次

- 用例：`tests/test_idempotency.py::test_duplicate_event_is_sent_only_once`
- 断言：第一次 sent，第二次 duplicate；桩调用 1 次；日志 1 行；回执 1 行。
- 用例：`test_concurrent_duplicate_delivery_sends_once`
- 断言：两个线程同时投递，结果集合为 `{sent, duplicate}`，桩调用 1 次。
- 补充：`tests/test_events.py::test_redelivered_event_is_sent_once` 从事件消费者层验证同一事件体重复投递。

### 验收 5：9 个场景 payload 测试样例中均不含手机号、邮箱与金额

- 用例：`tests/test_content_guard.py::test_sample_payload_has_no_personal_or_financial_content`（9 个场景）
- 断言：每个场景的字段值与 page 均不匹配手机号、邮箱、金额、微信号正则；内容检查返回空列表。
- 用例：`test_dirty_free_text_is_rejected_and_never_sent`（9 个场景）
- 断言：把“手机号 + 邮箱 + 金额”注入自由文本字段后，发送结果为 failed / content_policy，桩未被调用，原始内容不落库。

## 4. 其他关键实测

- 迁移一致性：`test_models_match_the_migration` 使用 Alembic `compare_metadata` 断言模型与迁移零差异。
- 提醒窗口：`test_24h_window_sends_one_reminder` 与 `test_2h_window_sends_the_short_notice` 分别断言提醒文案；重复扫描返回 duplicate 且只发一次。
- 问卷范围：`test_survey_is_only_sent_to_checked_in_members` 中两名参会者只有已签到者收到消息。
- 失败可查：`test_failed_send_is_queryable_with_reason` 通过 `GET /api/v1/subscribe-logs?result=failed` 回读 errcode=43101、failure_reason、retry_count。
- 内部令牌：`test_internal_token_is_enforced` 断言缺少 `X-Internal-Token` 返回 401，携带后返回 200。
- 离线样例：`test_scene_samples_are_complete_deterministic_and_offline` 断言 9 场景齐全、两次 `build_samples()` 结果一致、`uses_database=false`，且所有关键词命中类型长度上限。

## 5. 未覆盖与说明

- 未调用生产微信接口：没有客户真实凭据，HTTP 客户端由 `httpx.MockTransport` 覆盖协议形状（URL、access_token 参数、请求体、错误码映射）；接入时生产配置 AppID/Secret（TokenProvider 换短期 token 并缓存），本地/联调可注入 `WX_ACCESS_TOKEN`。
- 订阅授权域为本地 `subscribe_quotas` 实现，按 `QuotaPort` 契约可替换为真实域服务。
- 提醒扫描的定时精度依赖调度器；扫描窗口默认 600 秒 + 300 秒宽限，重复扫描由幂等键兜底。