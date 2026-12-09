# 不鸽 Buge 数据库设计（v1.1）

> 适用范围：本机单人时间规划工作台。当前身份固定为 `local`，没有登录、角色和用户隔离。
>
> 结论：**逻辑关系模型按 3NF 设计，物理层采用 SQLite + JSON payload 文档存储**。这是单机小数据量下的主动取舍，不等于“数据库层已经强制 3NF”。报告中必须同时写清逻辑模型和物理实现的差异。

## 1. 设计选择

### 1.1 当前物理结构

- 5 张业务表：`task`、`calendar_block`、`availability`、`reminder`、`risk_preference`。
- 1 张配置表：`settings`。
- 每张业务表只有 `id`、`user_id`、`payload` 三列；业务字段保存在 `payload` JSON 中。
- `settings` 使用 `key/value`，`value` 也是 JSON。
- 表结构脚本：[`server/schema.sql`](../../server/schema.sql)；建表代码：[`server/buge/database.py`](../../server/buge/database.py)。

### 1.2 为什么用 JSON 文档存储

| 原因 | 说明 |
| --- | --- |
| 单机小数据量 | 当前演示规模为 20–1,000 条任务、约 2,000 个时间块，全表扫描仍可接受。 |
| 快速迭代 | 新增任务字段不需要每次写 SQLite `ALTER TABLE` 迁移；Pydantic 负责字段校验。 |
| 与 API 同构 | 前端、FastAPI、SQLite 共用同一份 JSON 结构，减少 DTO/ORM 映射层。 |
| 事务边界简单 | 任务、执行块、提醒的写入仍在同一个 SQLite 事务内完成。 |

### 1.3 代价

- SQLite 层没有业务外键、唯一约束和 JSON 字段二级索引。
- 查询主要依赖全表扫描；数据量继续增长时需要迁移到规范化表或增加生成列/索引。
- 应用层必须负责引用完整性、状态机、派生字段同步和并发版本检查。

> [!important] 报告口径
> 不要写“数据库已经满足 3NF”。应写：**逻辑模型按 3NF 设计，物理层为 JSON 文档存储；当前由 Pydantic 校验、SQLite 事务和应用层约束保证一致性。**

## 2. 逻辑 ER 图

```mermaid
erDiagram
    TASK ||--o{ CALENDAR_BLOCK : "task_id（任务执行块）"
    TASK ||--o{ REMINDER : "task_id"
    CALENDAR_BLOCK ||--o{ REMINDER : "block_id（执行块提醒）"
    TASK ||--o{ RISK_PREFERENCE : "task_id"

    TASK {
        string id PK
        string user_id
        string title
        string status
        string deadline_at
        int remaining_min
        int revision
    }
    CALENDAR_BLOCK {
        string id PK
        string task_id FK
        string kind
        string start_at
        string end_at
        bool repeat_weekly
    }
    AVAILABILITY {
        string id PK
        int weekday
        string start
        string end
    }
    REMINDER {
        string id PK
        string task_id FK
        string block_id FK
        string target
        string due_at
        string status
    }
    RISK_PREFERENCE {
        string id PK
        string task_id
        string reason
        bool disabled
    }
    SETTINGS {
        string key PK
        string value
    }
```

> 说明：图中 `FK` 是逻辑外键，SQLite 的 JSON 物理表中没有真正的 `FOREIGN KEY` 约束；由 `app.py` 在写入前调用 `require()`、`check_conflicts()` 等应用层校验。

## 3. 物理表字典

### 3.1 五张业务表的公共列

| 列名 | 类型 | 主键 | 非空 | 默认 | 索引 | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | TEXT | 是 | 是 | 无 | 主键隐式索引 | 业务记录 ID；任务/时间块/提醒用 UUID hex，可用时段/风险偏好用稳定字符串。 |
| `user_id` | TEXT | 否 | 是 | `'local'` | 无 | 预留多用户隔离；当前固定 `local`。 |
| `payload` | TEXT | 否 | 是 | 无 | 无 | JSON 文本；`CHECK(json_valid(payload))` 保证语法合法。 |

### 3.2 `task`（任务）

物理列：`id`、`user_id`、`payload`。

| JSON 字段 | 类型 | 必填 | 约束/说明 |
| --- | --- | --- | --- |
| `id` | string | 是 | 与物理列 `id` 一致。 |
| `title` | string | 是 | 1–200 字符；去除首尾空白后不得为空。 |
| `deadline_date` | string(date) \| null | 否 | `YYYY-MM-DD`；有 `deadline_at` 时由服务端同步为北京日期。 |
| `deadline_at` | string(datetime) \| null | 否 | 带时区；统一按 `Asia/Shanghai` 解释。 |
| `remaining_min` | int \| null | 否 | 1–525,600 分钟；为空时不做具体容量缺口计算。 |
| `notes` | string | 是 | 默认空串，最长 10,000 字符。 |
| `status` | enum | 是 | `todo` / `doing` / `done` / `cancelled`。 |
| `revision` | int | 是 | 从 1 开始；更新时做乐观锁，过期返回 409。 |
| `started_at` | string(datetime) \| null | 否 | 进入 `doing` 时写入；回到 `todo` 时清空。 |
| `completed_at` | string(datetime) \| null | 否 | 进入 `done` 时写入；离开 `done` 时清空。 |

受控冗余/派生字段：

- `deadline_date` 是 `deadline_at` 的北京日期派生值；两者不一致时 `TaskInput` 拒绝。
- `started_at` / `completed_at` 由状态迁移生成，不由用户直接编辑。
- `revision` 是并发控制字段，不是业务属性。

### 3.3 `calendar_block`（固定安排与任务执行块）

物理列：`id`、`user_id`、`payload`。

| JSON 字段 | 类型 | 必填 | 约束/说明 |
| --- | --- | --- | --- |
| `id` | string | 是 | 与物理列 `id` 一致。 |
| `kind` | enum | 是 | `fixed`（固定安排）或 `task`（任务执行块）。 |
| `title` | string | 是 | 固定安排必填；任务执行块保存任务标题的快照。 |
| `notes` | string | 是 | 默认空串，最长 10,000 字符。 |
| `task_id` | string \| null | 否 | `kind=task` 时必填；`kind=fixed` 时必须为空。 |
| `start_at` | string(datetime) | 是 | 带时区；按北京时间显示。 |
| `end_at` | string(datetime) | 是 | 必须晚于 `start_at`。 |
| `repeat_weekly` | bool | 是 | 仅固定安排可用；重复区间必须短于 7 天。 |
| `revision` | int | 是 | 乐观锁版本。 |

受控冗余：

- `title` 在任务执行块中是任务标题的显示快照；任务改名时 `update_task` 同步更新所有关联块。
- 重复固定安排不展开成多条记录；查询时由 `expand_blocks()` 按周展开，避免无限增长。

### 3.4 `availability`（每周可用时间）

物理列：`id`、`user_id`、`payload`。

| JSON 字段 | 类型 | 必填 | 约束/说明 |
| --- | --- | --- | --- |
| `id` | string | 是 | 例如 `demo-availability-1-1`。 |
| `weekday` | int | 是 | 1–7，ISO 周一到周日。 |
| `start` | string(HH:MM) | 是 | 不得带时区；必须早于 `end`。 |
| `end` | string(HH:MM) | 是 | 不支持跨日；跨日请拆成两天。 |

### 3.5 `reminder`（提醒）

物理列：`id`、`user_id`、`payload`。

| JSON 字段 | 类型 | 必填 | 约束/说明 |
| --- | --- | --- | --- |
| `id` | string | 是 | 同一任务/目标/执行块组合复用旧 ID，并递增 `generation`。 |
| `task_id` | string | 是 | 逻辑外键 → `task.id`。 |
| `block_id` | string \| null | 否 | 目标为执行块时必填，且必须属于同一任务。 |
| `target` | enum | 是 | `deadline`（截止）或 `block`（执行块开始）。 |
| `lead_min` | int | 是 | 0–525,600 分钟。 |
| `generation` | int | 是 | 版本号；旧代次投递结果不得覆盖新代次。 |
| `status` | enum | 是 | `pending` / `uncertain` / `sent` / `failed` / `cancelled`。 |
| `error` | string \| null | 否 | 失败/待确认原因；不得写入密码或验证码。 |
| `sent_at` | string(datetime) \| null | 否 | 成功交给邮件通道的时间。 |
| `due_at` | string(datetime) | 是 | 目标时间减 `lead_min`；不得早于创建时刻。 |

`send_now` 只是 API 请求字段，不进入持久化。

### 3.6 `risk_preference`（风险处理偏好）

物理列：`id`、`user_id`、`payload`。

| JSON 字段 | 类型 | 必填 | 约束/说明 |
| --- | --- | --- | --- |
| `id` | string | 是 | 逻辑主键为 `task_id:reason`；共享风险为 `shared:reason`。 |
| `task_id` | string | 是 | 逻辑外键 → `task.id`；共享风险使用 `shared`。 |
| `reason` | enum | 是 | `capacity` / `shared_capacity` / `near_deadline` / `check_completion` / `overdue` / `incomplete` / `conflict`。 |
| `snooze_until` | string(datetime) \| null | 否 | 暂缓到该时刻后重新提示。 |
| `disabled` | bool | 是 | 关闭该风险的主动提示；可在界面恢复。 |

### 3.7 `settings`（配置与幂等回执）

物理列：`key`、`value`。

| 列名 | 类型 | 主键 | 非空 | 说明 |
| --- | --- | --- | --- | --- |
| `key` | TEXT | 是 | 是 | 配置键。 |
| `value` | TEXT | 否 | 是 | JSON 文本。 |

| 逻辑键 | 值结构 | 用途 |
| --- | --- | --- |
| `email` | string | 已验证的收件邮箱。 |
| `email_verified` | bool | 邮箱是否已验证。 |
| `email_enabled` | bool | 是否启用邮件提醒。 |
| `email_challenge` | object | 验证码挑战：邮箱、盐、摘要、过期时间、尝试次数。 |
| `import:<uuid>` | object | 批量导入幂等回执：指纹 + 已保存结果。 |
| `demo_seed` | object | 演示数据标记：版本 + 生成时间。 |

## 4. 关系与约束

| 关系 | 基数 | 实现方式 | 应用层校验 |
| --- | --- | --- | --- |
| 任务 → 执行块 | 1:N | `calendar_block.task_id` | `create_block`/`update_block` 要求任务存在且未完成/取消。 |
| 任务 → 提醒 | 1:N | `reminder.task_id` | `create_reminder` 要求任务存在且状态有效。 |
| 执行块 → 提醒 | 1:N | `reminder.block_id` | 目标时间必须来自同一任务的执行块。 |
| 任务 → 风险偏好 | 1:N | `risk_preference.task_id` | 非 `shared` 时要求任务存在。 |
| 可用时间 | 独立 | `availability.weekday` | 每周按星期展开，与任务无直接外键。 |
| 配置 | 独立 | `settings.key` | 由业务代码读写。 |

关键业务约束：

- 任务状态机：`todo → doing → done`，允许取消；完成/取消时取消未发提醒。
- 执行块写入前重查最新日程；与固定安排或有效任务块重叠时返回 409。
- 乐观锁：`revision` 不匹配时返回 409，避免覆盖他人/另一标签页的修改。
- 批量导入：同一 `request_id` + 相同指纹返回已保存结果；不同指纹复用同一批次返回 409。
- 提醒：先 claim 为 `uncertain`，再在持有写锁时做最终校验和 SMTP 交接；中断不自动重试，避免重复投递。

## 5. 3NF 说明

### 5.1 逻辑模型

按关系模型看，每张表的主键都能决定其余业务属性：

- `task.id → title, deadline_at, remaining_min, status, ...`
- `calendar_block.id → kind, task_id, start_at, end_at, ...`
- `availability.id → weekday, start, end`
- `reminder.id → task_id, block_id, target, due_at, status, ...`
- `risk_preference.id → task_id, reason, snooze_until, disabled`

没有把“任务标题/截止”重复存进每一行提醒，也没有把“执行块列表”塞进任务行；任务与执行块、提醒、风险偏好通过 ID 关联。这是 3NF 的逻辑设计意图。

### 5.2 物理实现不是严格 3NF

- 业务字段都在 `payload` JSON 中，SQLite 只看到 `id/user_id/payload`。
- 没有数据库级外键、唯一约束和 JSON 字段索引。
- 存在受控冗余：`calendar_block.title`、`task.deadline_date`、`task.started_at/completed_at`、`reminder.due_at`。

这些冗余由应用层同步或派生，目的是减少查询 join、保持历史显示稳定。报告中应把它写成“**逻辑 3NF + 物理 JSON 文档存储 + 受控冗余**”，并说明一致性由 Pydantic、事务和更新逻辑保证。

### 5.3 为什么当前不重构成规范化表

- 单机单人、数据量小，规范化带来的 join 和迁移成本高于收益。
- 课程演示重点是排程规则、冲突检测、容量风险和提醒闭环，不是数据库调优。
- 先保留 JSON 结构，等 P0-02 决定是否补 RBAC 后，再决定是否引入 `users/roles/audit_logs` 和规范化表。

## 6. 索引与性能

当前只有主键隐式索引；业务查询通过 `rows()` 全表读取后在 Python 中计算。已知基准：

- 1,000 条任务、2,000 个时间块、5 并发读请求。
- ASGI in-process：P50 291.81 ms，P95 396.07 ms，HTTP 5xx = 0（2026-12-08）。
- 该数字不是浏览器端/真实 TCP 压测，报告中必须注明。

未来数据量增长时的候选索引：

| 表 | 候选索引 | 用途 |
| --- | --- | --- |
| `calendar_block` | `(user_id, task_id)` 或 JSON 生成列 | 按任务查执行块。 |
| `reminder` | `(status, due_at)` | 提醒进程扫描到期记录。 |
| `task` | `(user_id, status, deadline_at)` | 任务列表/风险筛选。 |
| `risk_preference` | `(task_id, reason)` | 风险偏好查找。 |

## 7. 与代码的对应关系

| 文档对象 | 代码位置 |
| --- | --- |
| 建表/事务 | `server/buge/database.py` |
| 输入校验/字段约束 | `server/buge/models.py` |
| API 写入/冲突检查/状态机 | `server/buge/app.py` |
| 冲突、容量、风险计算 | `server/buge/planner.py` |
| 提醒状态机/SMTP 交接 | `server/buge/reminders.py` |
| 物理表结构 | `server/schema.sql` |
| 演示数据 | `server/buge/demo_data.py`、`scripts/seed_demo.py` |

## 8. 未来扩展（取决于 P0-02）

### 方案 A：补最小 RBAC

新增逻辑实体：

- `users(id, username, password_hash, role, disabled, created_at)`
- `roles(id, name, permissions)`（或用户表内枚举角色）
- `sessions(id, user_id, expires_at)`（若用 Cookie 会话）
- `audit_logs(id, actor_id, action, target, result, ip, created_at)`

同时把所有业务表的 `user_id` 从固定 `local` 改为真实用户 ID，并在每条查询/写入中强制过滤。仅隐藏菜单不算完成。

### 方案 B：明确本机单人版

保留当前 `local` 身份，不新增 `users/roles/audit_logs`；在 README、SRS、设计文档和答辩中统一写“本机单人版”，并把多用户隔离列为后续工作。不要一边写“管理员/普通用户”，一边代码里仍是 `local`。

## 9. 答辩口径（可直接背）

> 当前版本是本机单人工作台。逻辑上我把任务、执行块、可用时间、提醒和风险偏好拆成五类实体，按 ID 关联，逻辑模型按 3NF 设计；物理层为了单机小数据量和快速迭代，采用 SQLite + JSON payload 文档存储，因此数据库层没有强制外键和 JSON 字段索引，一致性由 Pydantic 校验、SQLite 事务和应用层约束保证。任务标题在执行块中的快照、截止日期等属于受控冗余/派生字段，由更新逻辑同步。当前 1,000 条任务、2,000 个时间块的 ASGI 基准 P95 约 396 ms；如果数据量或多人需求增长，我会按 `user_id`、`status/deadline`、`status/due_at` 增加索引，或在 P0-02 选 A 时引入 users/roles/audit_logs 并迁移到规范化表。
