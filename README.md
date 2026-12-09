# 不鸽 Buge 个人时间规划工作台

帮助多事务并行的学生记录任务、安排时间，并在截止之前看清冲突和容量缺口。首版使用明确的时间规则，支持手动录入、今日及周视图、固定安排、风险处理、邮件提醒与 SQLite 数据保存。

## 本机运行

需要 Node.js 22、Python 3.11+ 和 uv。首次安装前端依赖使用 pnpm 10.33.2。

```bash
corepack pnpm install --frozen-lockfile
uv venv server/.venv
uv pip install --python server/.venv/bin/python -r server/requirements.txt
npm run dev:planner
```

打开 [工作台](http://127.0.0.1:3000)。脚本同时启动前端、Python API 和独立提醒进程，Ctrl+C 停止。

[运行说明与验收步骤](docs/planner-v1.md) 包含日常使用、SMTP 配置、自动验证及备份恢复。

## 演示数据与一键重置

首次演示前，或演示现场需要恢复时，先停止工作台，再运行：

```bash
bash scripts/reset_demo.sh
npm run dev:planner
```

脚本会先把现有数据库备份到 `server/data/backups/`，再写入 20+ 条任务、固定课程、可用时间、冲突与容量风险、邮件提醒。数据以运行当天为基准；跨天演示前重新运行即可刷新日期。已有数据默认受保护，直接调用 `python scripts/seed_demo.py --backup` 也可以完成同样的初始化。

## 日常使用

- **今日与周视图**展示固定安排、任务执行块、截止和已声明空档。
- **AI 录入**从文字、通知或图片提取多项任务与日程，核对草稿后批量保存。模型使用根目录 `.env.local` 中的 API 配置，现有 DeepSeek key 可直接复用，配置示例见 `.env.local.example`。
- **任务收集箱**允许只填标题保存，随后补充截止、预计剩余时长和备注。
- **排程校验**展示重叠对象和区间，写入时按最新日程复查。
- **容量风险**同时考虑固定占用、已安排时间和多项任务对空档的争用。
- **提醒与完成**由用户设置和确认，关页后由独立进程交给已启用的邮件通道。

首页直接使用本机当前时间（北京时间），任务和设置保存在 `server/data/planner-real.db`。页面每 30 秒更新，在回到窗口时立即校时；查看今天时会随跨天自动切换日期。实际邮箱投递需要在 `server/.env` 配置 SMTP，随后在设置中验证收件邮箱并开启提醒。

当前为本机单人版本，支持模型辅助录入。多人身份隔离属于后续阶段。

## 技术结构

Next.js 与 React 提供界面，FastAPI 校验请求，Python 执行时间规则，SQLite 保留数据。根页面访问 `/api/planner/*`，基础流程独立于模型配置。

原校园群聊原型保存在 [/legacy](http://127.0.0.1:3000/legacy)，其说明见 [原 Demo 功能架构](docs/buge-product-function-architecture.md)。

## 项目文档

- [运行说明与验收步骤](docs/planner-v1.md)
- [数据库设计（表字典/ER/3NF 口径）](docs/course/database-design.md)
- [原校园群聊原型说明](docs/buge-product-function-architecture.md)
- [早期产品探索文档](docs/product/README.md)

## 验证

```bash
(cd server && .venv/bin/python -m pytest -q)
./node_modules/.bin/tsc --noEmit --incremental false
./node_modules/.bin/eslint .
./node_modules/.bin/next build
(cd server && .venv/bin/python -m buge.benchmark)
```
