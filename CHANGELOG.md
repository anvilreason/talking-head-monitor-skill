# Changelog

All notable changes to `talking-head-monitor-skill` will be documented in this file.

## [v1.0.0] - 2026-12-19

### Added
- 初始公开发布（完全脱敏模板，0 个人信息 / 0 账号 / 0 路径 / 0 Key）。
- `SKILL.md`：标准化只读数据监测与 DOU+ 四维投放决策流程（支持 OpenClaw / Antigravity / Claude Code / Codex / Cursor）。
- `scripts/evaluate_douplus.py`：纯标准库 Python 决策引擎，内置 SQLite 历史快照与 12 小时增量对比、前 5 秒生死线一票否决、硬导流词拦截、月预算护栏、目标自动推荐（`点赞评论量` / `主页浏览` / `粉丝量`）、黄金开投时间窗计算及 `login_expired` 优雅告警。
- `scripts/init_config.py` 与 `scripts/render_report.py`：本地私有配置初始化与历史决策查询工具。
- `references/decision-matrix.md`、`references/collector-schema.md`、`references/openclaw-setup.md`：决策规则、采集 JSON 协议与 OpenClaw 12 小时采集 + 午间手机推送完整指南。
- `config.example.json` 与严格 `.gitignore`（隔离 `config.local.json`、`data/`、`*.sqlite` 与日志）。
