---
name: talking-head-monitor
description: 抖音/口播账号数据监测与 DOU+ 投放决策 Agent Skill（只读采集 + 12h 增量对比 + 四维投放决策 + OpenClaw 每日午间手机推送）。严禁自动扣款或绕过登录验证。
---

# 口播数据监测与投放决策 Skill（Talking-Head Monitor）

本 Skill 用于把创作者后台的只读数据采集、12 小时增量追踪、DOU+ 投放四维判断（**要不要投 / 预算多少 / 选哪个目标 / 最佳开投时间**）与手机端定时推送（OpenClaw）沉淀成可复用的标准化流程。

## 安全与合规红线（最高优先级）

1. **严格只读监测，绝不自动付款**：本 Skill **绝不执行任何 DOU+ 下单、扣款或充值操作**。若判定“建议投放”，只输出可直接照抄的参数单与 `https://doujia.douyin.com`（避开 iOS 30% 苹果税）链接，由创作者本人最终确认支付。
2. **绝不绕过登录/验证/风控**：若打开创作者中心跳转至扫码登录页或验证码页面，立即停止采集并输出 `{"status": "login_expired", ...}`，通过手机推送提醒创作者本人扫码恢复。
3. **三层隐私隔离**：公开仓库 **0 账号 ID、0 个人姓名、0 本地绝对路径、0 推送目标 ID、0 Cookie/Token、0 历史数据**。所有私有参数统一存于 `.gitignore` 忽略的 `config.local.json` 与本地 `data/` 目录。

## 目录与组件

- `config.example.json`：公开配置模板（复制为 `config.local.json` 后填入自有参数）。
- `scripts/init_config.py`：一键安全初始化 `config.local.json`。
- `scripts/evaluate_douplus.py`：纯标准库 Python 决策引擎（写入 SQLite、计算 12h 增量、输出手机简报 / Markdown / JSON）。
- `scripts/export_review_table.py`（v1.1.0 新增）：每日午间**红绿高亮 Excel 复盘表生成器** + **已复盘视频增量去重台账**（读取 `<dataDir>/reviewed_videos.json`，自动跳过已调研过的旧视频，仅对最新未复盘视频生成三列循环表格）。
- `scripts/render_report.py`：读取最新日报或历史决策记录。
- `references/decision-matrix.md`：综合评分权重、硬门禁、目标映射与止损规则。
- `references/collector-schema.md`：创作者中心只读采集 JSON 字段规范。
- `references/openclaw-setup.md`：OpenClaw 浏览器登录 + 每 12 小时采集 + 中午 12 点手机推送部署指南。

## 标准执行流程（每次巡检按顺序跑）

1. **加载私有配置**：读取本 Skill 根目录下的 `config.local.json`（缺失时回退至 `config.example.json`）。
2. **只读采集创作者中心数据（v1.1.0 增量去重铁律）**：
   - 先读取本地 `<dataDir>/reviewed_videos.json`（已复盘视频台账）。**凡是已在创作者中心调研复盘过的旧视频，默认不再重复做表格复盘**；仅对台账中不存在的最新未复盘视频采集完整单作品详情页数据（若无新视频，则直接返回 `no_new_videos`，绝不重复刷屏）。
   - 使用已登录的持久化浏览器会话（如 OpenClaw Browser 的 `openclaw` profile）访问 `account.creatorCenterUrl`（默认 `https://creator.douyin.com/creator-micro/content/manage`）。
   - 检查页面是否已跳回登录/扫码/验证页；若是，立刻写入 `{"status": "login_expired", "collectedAt": "<ISO8601>"}` 并跳至第 5 步发出提醒。
   - 若已登录，读取账号概况（粉丝、关注、获赞）以及**未复盘的最新已发布作品**的数据详情页指标（播放量、`2s 跳出率`、`5s 完播率`、`2 分钟留存`、`整体完播率`、`平均停留时长`、点赞/评论/收藏/分享、`净增粉丝`、`主页访问`、`24 - 40 岁观众占比`、省级地域分布、作品状态）。缺失字段一律填 `null`，绝不编造。
   - 按 `references/collector-schema.md` 写入临时快照 JSON（如 `<dataDir>/snapshots/latest.json`）。
3. **运行决策引擎（算 12h 增量 + 四维投放判断）**：
   ```bash
   python3 "<skill_dir>/scripts/evaluate_douplus.py" --snapshot "<snapshot.json>" --format mobile
   ```
   - 脚本自动将快照与决策写入 `<dataDir>/douyin_monitor.sqlite`，并归档 Markdown 报告至 `<dataDir>/reports/`。
   - 输出 4 项核心结论：
     - **要不要投放**（建议投放 / 小额测投 / 暂缓观察 / 改前 5 秒重发 / 强导流风险不投 / 预算已满）
     - **大概投多少、预算多少**（含本月已用/剩余预算校验 + 中途止损消耗线）
     - **具体选择哪个目标**（`点赞评论量` vs `主页浏览` vs 极少数情况小额测 `粉丝量`）
     - **最好什么时间开始投放**（基于时区与活跃高峰窗口，固定推荐 24 小时匀速投放）
4. **生成每日午间红绿高亮 Excel 复盘表（v1.1.0 新增）**：
   ```bash
   python3 "<skill_dir>/scripts/export_review_table.py" --snapshot "<snapshot.json>"
   ```
   - 仅针对**未复盘的新视频**，按「橙色表头三列循环（`核心指标` | `<视频标题>` | `迭代建议`）」生成 8 项核心指标 Excel 表（保存至 `<dataDir>/reports/YYYY-MM-DD_新增视频复盘表.xlsx`），并自动将本次新复盘的视频登记进 `<dataDir>/reviewed_videos.json`。
   - **红绿视觉高亮铁律（一眼抓重点）**：
     - **整格标红（`#F24949`）**：问题很大的短板指标——`2 秒跳出 >= 43%`、`5 秒完播 < 35%`、长片平均停留 `< 20s` 或短片完播 `< 10%`、`评论率 < 0.15%`、收藏 `< 0.5%` 且转发 `< 0.15%`、`吸粉率 < 0.20%`、`24 - 40 岁占比 < 45%`。
     - **整格标绿（`#B2D800`）**：表现优秀的亮点维度——`2 秒跳出 <= 35%`、`5 秒完播 >= 42%`、长片平均停留 `>= 40s` 或短片完播 `>= 15%`、`评论率 >= 0.25%`、收藏 `>= 1.2%` 或转发 `>= 0.4%`、`吸粉率 >= 0.50%`、`24 - 40 岁占比 >= 60%`。
     - **白底**：常规观察区间或后台未展示字段。
   - **固定数据迭代复盘输出范式（必遵）**：每次输出数据复盘与迭代建议时，按各核心指标固定输出 5 段——**① 不达标/达标条数与占比 → ② 不达标共同问题（按问题 1/2/3 逐一列出具体问题与代表视频）→ ③ 针对每个问题的具体迭代动作 → ④ 达标视频好在哪里 → ⑤ 必须保持并继续学习的动作**。
5. **手机端推送（仅推送时段触发，例如每天 12:00）**：
   - 在 `00:00` 夜间静默采集任务中，不打扰手机（仅落盘 SQLite 供午间计算 12h 增量）。
   - 在 `12:00` 午间任务中，将 `evaluate_douplus.py --format mobile` 的结论连同最新生成的红绿高亮 Excel 复盘表（若当日有未复盘新视频）推送给创作者。

## 常用调试命令

```bash
# 用内置脱敏演示数据跑通决策引擎（无需登录）
python3 scripts/evaluate_douplus.py --demo --format mobile
python3 scripts/evaluate_douplus.py --demo --format markdown

# 查看最近存储的日报与决策历史
python3 scripts/render_report.py --mode latest
python3 scripts/render_report.py --mode history --limit 10
```
