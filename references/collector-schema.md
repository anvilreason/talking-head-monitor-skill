# 采集输入 JSON 规范（只读 · 创作者中心）

Agent 通过浏览器（如 OpenClaw Browser）访问创作者中心后台 `https://creator.douyin.com/creator-micro/content/manage` 及单作品数据详情页后，将读到的数据整理为以下统一 JSON，再传入 `scripts/evaluate_douplus.py --snapshot <file>`。

> **安全边界**：本流程仅做只读数据读取，**严禁保存密码、导出 Cookie 到仓库、绕过验证码或自动下单付款**。若页面跳回登录/扫码页，必须输出 `{"status": "login_expired", "collectedAt": "..."}` 以便推送提醒用户本人扫码恢复。

---

## 一、 正常采集 JSON 结构

```json
{
  "status": "ok",
  "collectedAt": "2026-12-19T12:00:00+08:00",
  "account": {
    "followers": 1200,
    "following": 180,
    "totalLikes": 15400
  },
  "videos": [
    {
      "videoId": "unique_item_id_or_title_slug",
      "title": "视频标题",
      "publishedAt": "2026-12-18T19:30:00+08:00",
      "durationSec": 210,
      "views": 6800,
      "likes": 210,
      "comments": 8,
      "saves": 120,
      "shares": 32,
      "newFollowers": 26,
      "profileVisits": 145,
      "bounce2s": 0.31,
      "complete5s": 0.44,
      "completeFull": 0.08,
      "avgWatchSec": 31.2,
      "retention2m": 0.045,
      "workStatus": "正常",
      "hasHardCta": false
    }
  ]
}
```

### 字段说明
- 所有百分比字段统一使用 **0 - 1 小数**（如 `33.5%` 写作 `0.335`）。
- 若某个细项在当前页面不可见，填 `null`（切勿编造数值）。
- `videoId` 优先取平台唯一作品 ID（保证每 12 小时增量对比准确）；若无，则使用稳定标题标识。

---

## 二、 登录过期 / 异常 JSON 结构

```json
{
  "status": "login_expired",
  "collectedAt": "2026-12-19T12:00:00+08:00",
  "error": "Creator Center redirected to QR login page"
}
```

```json
{
  "status": "error",
  "collectedAt": "2026-12-19T12:00:00+08:00",
  "error": "具体失败原因"
}
```
