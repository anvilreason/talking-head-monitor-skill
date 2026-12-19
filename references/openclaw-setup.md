# OpenClaw 12 小时自动监测 + 每日中午 12 点手机推送配置指南

本指南说明如何将本 Skill 接入 **OpenClaw**，实现：
1. **每 12 小时**（例如北京时间 `00:00` 与 `12:00`）自动在独立浏览器会话中只读巡检创作者中心并写入本地 SQLite 历史库；
2. **`00:00` 静默落盘不扰民**；
3. **`12:00` 准点对比 12 小时增量**，输出 DOU+ 投放建议（要不要投 / 投多少 / 选哪个目标 / 几点开投）并推送到你的手机端通道（微信插件 / 飞书 / Telegram 等）。

---

## 一、 一次性准备：在 OpenClaw 浏览器中扫码登录

1. 确认 OpenClaw 网关运行正常并检查浏览器状态：
   ```bash
   openclaw channels status
   openclaw browser status
   ```
2. 启动独立持久化浏览器并打开创作者中心，**由你本人完成一次扫码登录**（登录态保存在本地浏览器 profile 中，绝不写入 Git）：
   ```bash
   openclaw browser start --profile openclaw
   openclaw browser open https://creator.douyin.com/creator-micro/content/manage --profile openclaw
   ```
   *(若你的账号需要手机验证码或风控滑块，请在可见浏览器窗口手动完成；本 Skill 严禁绕过任何验证。)*

---

## 二、 挂载 Skill 并配置私有参数

```bash
# 安装到个人 Skills 目录
git clone https://github.com/anvilreason/talking-head-monitor-skill.git ~/.gemini/config/skills/talking-head-monitor

# 可选：软链给 OpenClaw 读取
mkdir -p ~/.openclaw/skills
ln -s ~/.gemini/config/skills/talking-head-monitor ~/.openclaw/skills/talking-head-monitor

# 初始化本地私有配置（已被 .gitignore 忽略）
cd ~/.gemini/config/skills/talking-head-monitor
python3 scripts/init_config.py
```

编辑 `config.local.json`，填好你自己的：
- `account.displayName` / `account.handle`
- `budget.monthlyCap` / `defaultOrderAmount` / `stopLossSpend`
- `targeting.similarCreators`（3 - 5 个垂直腰部对标账号）
- `openclaw.channel` / `openclaw.account` / `openclaw.target`（使用 `openclaw sessions list` 查看你手机对话对应的通道 ID 与目标 ID）

---

## 三、 注册两条 OpenClaw 定时任务（注意强制指定 `--tz Asia/Shanghai`！）

> **避坑提示**：若你的 Mac / 服务器系统时区是美西或 UTC，**务必显式传入 `--tz Asia/Shanghai`**，否则中午 12 点会跑成凌晨！

```bash
# 1) 夜间 00:00 静默采集（不推送、不半夜打扰）
openclaw cron add \
  --name "douyin-monitor-collect-midnight" \
  --cron "0 0 * * *" \
  --tz "Asia/Shanghai" \
  --exact \
  --session isolated \
  --no-deliver \
  --message "请读取 talking-head-monitor Skill，使用 openclaw browser（profile=openclaw）只读打开创作者中心，提取最新账号与最近 5 条作品数据整理为 JSON（若跳回登录页则 status=login_expired），运行 python3 ~/.gemini/config/skills/talking-head-monitor/scripts/evaluate_douplus.py --snapshot <tmp.json> --format mobile 写入 SQLite 快照并归档 Markdown，无需发送通知。"

# 2) 中午 12:00 采集 + 对比 12h 增量 + 推送手机
openclaw cron add \
  --name "douyin-monitor-noon-push" \
  --cron "0 12 * * *" \
  --tz "Asia/Shanghai" \
  --exact \
  --session isolated \
  --announce \
  --channel "<你的通道名，如 openclaw-weixin 或 feishu>" \
  --account "<你的通道账号ID>" \
  --to "<你的手机接收目标ID>" \
  --message "请读取 talking-head-monitor Skill，使用 openclaw browser（profile=openclaw）只读打开创作者中心，提取最新账号与最近 5 条作品数据整理为 JSON（若跳回登录页则 status=login_expired），运行 python3 ~/.gemini/config/skills/talking-head-monitor/scripts/evaluate_douplus.py --snapshot <tmp.json> --format mobile。请直接把脚本输出的完整手机端决策简报作为最终回复发送，不要自行编造数据或执行任何付款操作。"
```

---

## 四、 验活与日常维护
- 查看定时任务列表与下次触发时间：`openclaw cron list`
- 手动立即试跑一次午间推送：`openclaw cron run <job-id>`
- 查看历史 SQLite 决策记录：`python3 scripts/render_report.py --mode history --limit 10`
- 每月初将 `config.local.json` 的 `budget.spentThisMonth` 重置为 `0`，并根据上月投放实效微调 `similarCreators`。
