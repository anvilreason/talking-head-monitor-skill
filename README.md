# 口播数据监测与 DOU+ 投放决策 Skill（Talking-Head Monitor Skill）

> **补齐 AI 口播工业化流水线的第 4 块拼图（Write → Cut → Publish → Monitor & Promote）：每 12 小时只读监测创作者中心后台，基于真实漏斗数据自动算出「要不要投 / 投多少 / 选哪个目标 / 几点开投」，并在每天中午 12 点通过 OpenClaw 推送到手机。**

![Version](https://img.shields.io/badge/version-v1.0.0-black)
![License](https://img.shields.io/badge/license-MIT-blue)
![Format](https://img.shields.io/badge/format-Agent%20Skill%20(SKILL.md)-green)

---

## 为什么需要这个 Skill？

大多数创作者发完视频后，最容易犯两个投流错误：
1. **凭感觉瞎烧钱**：没看 `2 秒跳出率` 和 `5 秒完播率` 就冲动充 DOU+，把钱砸进前 5 秒失守的片子里；或者一上来无脑选“粉丝量”买回一堆低活泛粉，拉垮播放粉比。
2. **盯盘太耗精力**：发片后反复刷新后台看播放，忘了记录每 12 小时增速，也抓不准最佳开投时间窗和中途止损点。

**`talking-head-monitor-skill` 用纯标准库 Python + SQLite + OpenClaw 定时任务，把「只读采集 → 12h 增量对比 → 四维投放决策 → 午间手机推送」变成全自动提醒闭环，同时守死“绝不自动扣款”的安全底线。**

---

## 核心能力一览

| 模块 | 能帮你解决什么问题 |
| :--- | :--- |
| **1. 只读采集与登录过期保护** | 通过持久化浏览器只读提取创作者中心核心漏斗指标（播放、`2s 跳出`、`5s 完播`、`2m 留存`、互动、涨粉、主页访问）；遇扫码过期/验证码立即停止并推送提醒，绝不绕过风控 |
| **2. 12h 增量追踪（SQLite）** | 自动保存每次快照到本机 SQLite，精确计算较上次采集的新增播放、涨粉、评论与流速 |
| **3. DOU+ 四维智能决策** | 对每条新视频给出：**要不要投**（含“改前 5 秒重发 / 强导流风险”一票否决）+ **预算与止损线**（校核月预算上限）+ **目标推荐**（`点赞评论量` vs `主页浏览` vs `粉丝量`）+ **最佳开投时间窗**（固定建议 24 小时匀速） |
| **4. OpenClaw 手机端推送** | 支持北京时间 `00:00` 静默落盘 + `12:00` 准点将简洁决策简报推送至微信插件 / 飞书 / Telegram 等手机端通道 |
| **5. 三层隐私隔离 & 零自动扣费** | 公开仓库 0 个人信息、0 账号 ID、0 路径、0 Key、0 Cookie；所有私有参数放在被 `.gitignore` 忽略的 `config.local.json`，且仅输出决策单与 `doujia.douyin.com`（避开 iOS 30% 苹果税）供本人手动确认支付 |

---

## 3 分钟上手

### 第 1 步：克隆到你的 Skills 目录并体验脱敏 Demo

```bash
git clone https://github.com/anvilreason/talking-head-monitor-skill.git ~/.gemini/config/skills/talking-head-monitor
cd ~/.gemini/config/skills/talking-head-monitor

# 无需登录，零风险体验四维投放决策输出
python3 scripts/evaluate_douplus.py --demo --format mobile
```

### 第 2 步：初始化你的本地私有配置（不会被 Git 提交）

```bash
python3 scripts/init_config.py
```

编辑生成的 `config.local.json`，填入你自己的账号名称、月预算上限、垂直对标「相似达人」列表、数据存储目录与 OpenClaw 推送通道参数。

### 第 3 步：接入 OpenClaw 实现每 12 小时监测 + 每天 12:00 推送

完整命令（含显式 `--tz Asia/Shanghai` 防时区偏移踩坑指南与浏览器一次性扫码步骤）见 [`references/openclaw-setup.md`](./references/openclaw-setup.md)。

---

## 配套文档

- [`SKILL.md`](./SKILL.md)：Agent 通用执行规范（支持 OpenClaw / Antigravity / Claude Code / Codex / Cursor）
- [`references/decision-matrix.md`](./references/decision-matrix.md)：评分权重、硬门禁、目标映射与止损规则
- [`references/collector-schema.md`](./references/collector-schema.md)：只读采集 JSON 字段协议
- [`references/openclaw-setup.md`](./references/openclaw-setup.md)：OpenClaw 浏览器 + 定时任务 + 手机推送接入指南
- [`CHANGELOG.md`](./CHANGELOG.md)：版本迭代日志

---

## 开源许可

[MIT License](./LICENSE)
