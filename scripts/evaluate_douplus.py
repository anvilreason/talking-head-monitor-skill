#!/usr/bin/env python3
"""Read-only creator analytics evaluator & DOU+ decision engine (stdlib only).

Never places orders, never logs in, never handles passwords or cookies.
Reads a normalized JSON snapshot captured from Creator Center, computes 12h
deltas against local SQLite history, and outputs a structured DOU+ decision
report ready for mobile push (e.g., OpenClaw WeChat / Feishu / Telegram).
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent


def load_config(config_path: Path | None) -> dict[str, Any]:
    if config_path is not None:
        return json.loads(config_path.read_text(encoding="utf-8"))
    local_cfg = SKILL_ROOT / "config.local.json"
    if local_cfg.exists():
        return json.loads(local_cfg.read_text(encoding="utf-8"))
    return json.loads((SKILL_ROOT / "config.example.json").read_text(encoding="utf-8"))


def resolve_data_dir(cfg: dict[str, Any]) -> Path:
    raw = cfg.get("storage", {}).get("dataDir", "./data")
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = (SKILL_ROOT / p).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def init_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS account_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            collected_at TEXT NOT NULL,
            status TEXT NOT NULL,
            followers INTEGER,
            following INTEGER,
            total_likes INTEGER,
            raw_json TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS video_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT NOT NULL,
            collected_at TEXT NOT NULL,
            title TEXT,
            published_at TEXT,
            duration_sec INTEGER,
            views INTEGER,
            likes INTEGER,
            comments INTEGER,
            saves INTEGER,
            shares INTEGER,
            new_followers INTEGER,
            profile_visits INTEGER,
            bounce_2s REAL,
            complete_5s REAL,
            complete_full REAL,
            avg_watch_sec REAL,
            retention_2m REAL,
            work_status TEXT,
            has_hard_cta INTEGER DEFAULT 0,
            raw_json TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_video_snapshots_vid_time
            ON video_snapshots (video_id, collected_at DESC);

        CREATE TABLE IF NOT EXISTS decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            collected_at TEXT NOT NULL,
            video_id TEXT NOT NULL,
            action TEXT NOT NULL,
            score INTEGER NOT NULL,
            budget_rmb INTEGER NOT NULL,
            target_goal TEXT,
            launch_window TEXT,
            reason TEXT NOT NULL,
            raw_json TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def safe_div(num: float | int | None, den: float | int | None) -> float | None:
    if num is None or den is None or den <= 0:
        return None
    return float(num) / float(den)


def parse_iso(ts: str | None, tz: ZoneInfo) -> datetime | None:
    if not ts:
        return None
    s = ts.strip().replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.fromisoformat(s) if fmt is None else datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=tz)
            return dt.astimezone(tz)
        except ValueError:
            continue
    return None


def pct(val: float | None, digits: int = 2) -> str:
    if val is None:
        return "暂无"
    return f"{val * 100:.{digits}f}%"


def parse_windows(windows: list[str]) -> list[tuple[int, int]]:
    parsed: list[tuple[int, int]] = []
    for w in windows:
        if "-" not in w:
            continue
        left, right = w.split("-", 1)
        lh, lm = [int(x) for x in left.strip().split(":")]
        rh, rm = [int(x) for x in right.strip().split(":")]
        parsed.append((lh * 60 + lm, rh * 60 + rm))
    return sorted(parsed) or [(11 * 60 + 30, 13 * 60), (18 * 60, 20 * 60 + 30), (21 * 60, 22 * 60 + 30)]


def recommend_launch_window(now: datetime, windows_raw: list[str]) -> str:
    """Return concrete Beijing-time launch recommendation for a 24h DOU+ order."""
    windows = parse_windows(windows_raw)
    cur_min = now.hour * 60 + now.minute

    # Inside an active prime window
    for start, end in windows:
        if start <= cur_min <= end:
            return f"现在即可开投（处于黄金窗口 {start // 60:02d}:{start % 60:02d}-{end // 60:02d}:{end % 60:02d}，时长固定选 24 小时）"

    # Next window today
    for start, end in windows:
        if cur_min < start:
            lead = max(start - 20, 0)
            return (
                f"今日 {lead // 60:02d}:{lead % 60:02d}-{start // 60:02d}:{start % 60:02d} 开投"
                f"（提前预热吃 {start // 60:02d}:{start % 60:02d}-{end // 60:02d}:{end % 60:02d} 高峰，时长选 24 小时）"
            )

    # Otherwise tomorrow's first window
    start, end = windows[0]
    lead = max(start - 20, 0)
    tomorrow = (now + timedelta(days=1)).strftime("%m-%d")
    return (
        f"避开深夜低活跃时段，建议明日({tomorrow}) {lead // 60:02d}:{lead % 60:02d}-{start // 60:02d}:{start % 60:02d} 开投"
        f"（时长选 24 小时）"
    )


def get_prev_account(conn: sqlite3.Connection, collected_at: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT * FROM account_snapshots
        WHERE status = 'ok' AND collected_at < ?
        ORDER BY collected_at DESC LIMIT 1
        """,
        (collected_at,),
    ).fetchone()


def get_prev_video(conn: sqlite3.Connection, video_id: str, collected_at: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT * FROM video_snapshots
        WHERE video_id = ? AND collected_at < ?
        ORDER BY collected_at DESC LIMIT 1
        """,
        (video_id, collected_at),
    ).fetchone()


def detect_hard_cta(video: dict[str, Any], cfg: dict[str, Any]) -> bool:
    if video.get("hasHardCta"):
        return True
    text = f"{video.get('title', '')} {video.get('description', '')} {video.get('captionNote', '')}"
    keywords = cfg.get("safety", {}).get("hardCtaKeywords", [])
    return any(kw and kw.lower() in text.lower() for kw in keywords)


def evaluate_video(
    video: dict[str, Any],
    prev: sqlite3.Row | None,
    now: datetime,
    cfg: dict[str, Any],
    remaining_budget: int,
    tz: ZoneInfo,
) -> dict[str, Any]:
    th = cfg.get("thresholds", {})
    bcfg = cfg.get("budget", {})
    scfg = cfg.get("schedule", {})
    tcfg = cfg.get("targeting", {})

    title = str(video.get("title") or "未命名视频").strip()
    video_id = str(video.get("videoId") or title).strip()
    pub_dt = parse_iso(video.get("publishedAt"), tz)
    age_hours = (now - pub_dt).total_seconds() / 3600.0 if pub_dt else None

    views = int(video.get("views") or 0)
    likes = int(video.get("likes") or 0)
    comments = int(video.get("comments") or 0)
    saves = int(video.get("saves") or 0)
    shares = int(video.get("shares") or 0)
    new_followers = int(video.get("newFollowers") or 0)
    profile_visits = video.get("profileVisits")
    profile_visits = int(profile_visits) if profile_visits is not None else None

    bounce_2s = video.get("bounce2s")
    complete_5s = video.get("complete5s")
    complete_full = video.get("completeFull")
    avg_watch_sec = video.get("avgWatchSec")
    retention_2m = video.get("retention2m")
    work_status = str(video.get("workStatus") or "正常")
    has_hard_cta = detect_hard_cta(video, cfg)

    # Derived rates
    like_rate = safe_div(likes, views)
    comment_rate = safe_div(comments, views)
    save_rate = safe_div(saves, views)
    share_rate = safe_div(shares, views)
    follow_rate = safe_div(new_followers, views)
    profile_visit_rate = safe_div(profile_visits, views)
    profile_to_follow = safe_div(new_followers, profile_visits)
    save_to_like = safe_div(saves, likes)

    # 12h deltas
    views_delta = None
    followers_delta = None
    comments_delta = None
    hours_between = None
    velocity_per_hour = None
    if prev is not None:
        prev_dt = parse_iso(prev["collected_at"], tz)
        if prev_dt:
            hours_between = max((now - prev_dt).total_seconds() / 3600.0, 0.1)
        views_delta = views - int(prev["views"] or 0)
        followers_delta = new_followers - int(prev["new_followers"] or 0)
        comments_delta = comments - int(prev["comments"] or 0)
        if hours_between:
            velocity_per_hour = round(views_delta / hours_between, 1)

    # Composite quality score (0-100)
    score = 0
    reasons: list[str] = []
    warnings: list[str] = []

    if bounce_2s is not None:
        if bounce_2s <= th.get("bounce2sPromote", 0.36):
            score += 30
            reasons.append(f"2秒跳出率优秀({pct(bounce_2s)})")
        elif bounce_2s <= th.get("bounce2sWatch", 0.43):
            score += 18
            reasons.append(f"2秒跳出率中位({pct(bounce_2s)})")
        else:
            score += 4
            warnings.append(f"2秒跳出率偏高({pct(bounce_2s)}，易锁初级池)")
    else:
        warnings.append("缺失2秒跳出率字段，建议补充详情页采集")

    if complete_5s is not None:
        if complete_5s >= th.get("complete5sPromote", 0.38):
            score += 25
            reasons.append(f"5秒完播率达标({pct(complete_5s)})")
        elif complete_5s >= th.get("complete5sWatch", 0.32):
            score += 14
            reasons.append(f"5秒完播率接近门槛({pct(complete_5s)})")
        else:
            score += 3
            warnings.append(f"5秒完播率偏低({pct(complete_5s)})")

    if save_rate is not None and save_rate >= th.get("saveRateGood", 0.012):
        score += 15
        reasons.append(f"收藏率高({pct(save_rate)})")
    elif like_rate is not None and like_rate >= th.get("likeRateGood", 0.025):
        score += 9
        reasons.append(f"点赞率健康({pct(like_rate)})")

    if share_rate is not None and share_rate >= th.get("shareRateGood", 0.0025):
        score += 10
        reasons.append(f"分享率强({pct(share_rate)})")

    if comment_rate is not None:
        if comment_rate >= th.get("commentRateHealthy", 0.005):
            score += 10
            reasons.append(f"评论率活跃({pct(comment_rate)})")
        elif comment_rate < 0.001:
            warnings.append(f"评论率偏低({pct(comment_rate)}，需置顶首评撬讨论)")

    if follow_rate is not None:
        if follow_rate >= th.get("followRateBreakout", 0.005):
            score += 10
            reasons.append(f"吸粉率出色({pct(follow_rate)})")
        elif follow_rate >= th.get("followRateStrong", 0.003):
            score += 6
            reasons.append(f"吸粉率不错({pct(follow_rate)})")
        elif follow_rate < 0.0015 and views >= 1000:
            warnings.append(f"吸粉率偏低({pct(follow_rate)}，直接买流量单粉成本高)")

    if views_delta is not None and views_delta >= 500:
        reasons.append(f"近周期新增播放 +{views_delta:,}")

    score = max(0, min(100, score))

    # Decision state machine
    min_obs_h = float(scfg.get("minObserveHours", 2))
    min_views_eval = int(th.get("minViewsToEvaluate", 200))
    min_views_promote = int(th.get("minViewsToPromote", 450))
    test_amt = int(bcfg.get("testOrderAmount", 100))
    boost_amt = int(bcfg.get("boostOrderAmount", 200))
    stop_loss = int(bcfg.get("stopLossSpend", 40))
    duration_h = int(bcfg.get("durationHours", 24))
    skip_cta = bool(cfg.get("safety", {}).get("skipHardExternalCtaVideos", True))
    strong_2m = float(th.get("retention2mStrong", 0.035))

    action = "观望"
    budget_rmb = 0
    target_goal = "暂不投放"
    launch_window = "暂不开投"
    decision_note = ""

    if any(bad in work_status for bad in ("违规", "限流", "不适宜", "审核中", "私密")):
        action = "不投（作品状态异常）"
        decision_note = f"当前状态为「{work_status}」，先排查申诉或等审核通过。"
    elif age_hours is not None and age_hours < min_obs_h:
        action = "暂缓观察（未满观测期）"
        wait_min = max(15, int(math.ceil((min_obs_h - age_hours) * 60)))
        decision_note = f"发布仅 {age_hours:.1f} 小时，先自然跑满 {min_obs_h:.0f} 小时（约 {wait_min} 分钟后复查）。"
    elif views < min_views_eval:
        action = "暂缓观察（样本太小）"
        decision_note = f"当前播放仅 {views}，等进入初级池（>= {min_views_eval}）后再判定。"
    elif skip_cta and has_hard_cta:
        action = "不投（强导流风险）"
        decision_note = "检测到站外/硬导流关键词，易拒审或拉高竞价，建议保留自然流，不砸 DOU+。"
    elif (
        bounce_2s is not None
        and bounce_2s > th.get("bounce2sReject", 0.45)
        and (complete_5s is None or complete_5s < th.get("complete5sWatch", 0.32))
    ):
        action = "不投（改前5秒重发）"
        if retention_2m is not None and retention_2m >= strong_2m:
            decision_note = (
                f"前 5 秒失守（2s 跳出 {pct(bounce_2s)}），但 2 分钟留存高达 {pct(retention_2m)}！"
                "中后段干货极强，别花钱救原片，直接重拍前 5 秒钩子重发。"
            )
        else:
            decision_note = f"前 5 秒生死线未过（2s 跳出 {pct(bounce_2s)}），投钱大概率打水漂，先复盘开头钩子。"
    elif remaining_budget < test_amt:
        action = "观望（本月预算已满）"
        decision_note = f"内容分 {score} 分达标，但本月剩余预算仅 {remaining_budget} 元，低于最小单笔 {test_amt} 元。"
    elif (
        score >= 65
        and views >= min_views_promote
        and (bounce_2s is None or bounce_2s <= th.get("bounce2sPromote", 0.36))
        and (complete_5s is None or complete_5s >= th.get("complete5sPromote", 0.38))
    ):
        action = "建议投放"
        budget_rmb = min(boost_amt if (score >= 80 and remaining_budget >= boost_amt) else test_amt, remaining_budget)
        launch_window = recommend_launch_window(now, scfg.get("optimalLaunchWindows", []))

        # Pick optimal DOU+ goal
        if comment_rate is not None and comment_rate < th.get("commentRateHealthy", 0.005):
            target_goal = "点赞评论量（首选，先补互动撬自然大盘）"
        elif (
            follow_rate is not None
            and follow_rate >= th.get("followRateBreakout", 0.005)
            and (comment_rate is None or comment_rate >= th.get("commentRateHealthy", 0.005))
        ):
            target_goal = "主页浏览（主推）或小额测试粉丝量"
        else:
            target_goal = "主页浏览（洗精准粉并承接主页置顶）"

        creators = [c for c in tcfg.get("similarCreators", []) if c and "填写" not in c]
        creator_hint = "、".join(creators[:5]) if creators else "待补3-5个垂直腰部对标达人"
        decision_note = (
            f"综合评分 {score}/100，过前5秒生死线。建议通过网页版 doujia.douyin.com 投 {budget_rmb} 元"
            f"（避开iOS 30%苹果税），时长选 {duration_h} 小时，定向「相似达人：{creator_hint}」。"
            f"止损线：消耗 {stop_loss} 元若 5s 完播大幅下滑且 0 评论 0 涨粉立即关停。"
        )
    elif score >= 45 and views >= min_views_eval:
        action = "小额测投"
        budget_rmb = min(test_amt, remaining_budget)
        launch_window = recommend_launch_window(now, scfg.get("optimalLaunchWindows", []))
        if comment_rate is None or comment_rate < th.get("commentRateHealthy", 0.005):
            target_goal = "点赞评论量（100元测款）"
        else:
            target_goal = "主页浏览（100元测转粉）"
        decision_note = (
            f"处于边缘潜力区（{score}/100），可先用 {budget_rmb} 元小额测试 24 小时，"
            f"消耗 {stop_loss} 元复查一次；单粉综合成本 > {th.get('stopLossCpaFollowRmb', 8.0):.0f} 元立刻止损。"
        )
    else:
        action = "不投（继续观望）"
        decision_note = f"当前综合分 {score}/100，互动或留存尚未跑出破圈信号，暂省下预算。"

    return {
        "videoId": video_id,
        "title": title,
        "publishedAt": video.get("publishedAt"),
        "ageHours": round(age_hours, 1) if age_hours is not None else None,
        "durationSec": video.get("durationSec"),
        "workStatus": work_status,
        "views": views,
        "viewsDelta": views_delta,
        "velocityPerHour": velocity_per_hour,
        "likes": likes,
        "comments": comments,
        "commentsDelta": comments_delta,
        "saves": saves,
        "shares": shares,
        "newFollowers": new_followers,
        "followersDelta": followers_delta,
        "profileVisits": profile_visits,
        "bounce2s": bounce_2s,
        "complete5s": complete_5s,
        "completeFull": complete_full,
        "avgWatchSec": avg_watch_sec,
        "retention2m": retention_2m,
        "likeRate": like_rate,
        "commentRate": comment_rate,
        "saveRate": save_rate,
        "shareRate": share_rate,
        "followRate": follow_rate,
        "profileVisitRate": profile_visit_rate,
        "profileToFollowRate": profile_to_follow,
        "saveToLike": save_to_like,
        "hasHardCta": has_hard_cta,
        "score": score,
        "action": action,
        "budgetRmb": budget_rmb,
        "durationHours": duration_h if budget_rmb > 0 else 0,
        "targetGoal": target_goal,
        "launchWindow": launch_window,
        "stopLossSpend": stop_loss if budget_rmb > 0 else 0,
        "reasons": reasons,
        "warnings": warnings,
        "decisionNote": decision_note,
    }


def save_snapshot_and_decisions(
    conn: sqlite3.Connection,
    snapshot: dict[str, Any],
    collected_at: str,
    evaluations: list[dict[str, Any]],
) -> None:
    acct = snapshot.get("account", {})
    conn.execute(
        """
        INSERT INTO account_snapshots (collected_at, status, followers, following, total_likes, raw_json)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            collected_at,
            snapshot.get("status", "ok"),
            acct.get("followers"),
            acct.get("following"),
            acct.get("totalLikes"),
            json.dumps(snapshot, ensure_ascii=False),
        ),
    )

    for v, ev in zip(snapshot.get("videos", []), evaluations):
        conn.execute(
            """
            INSERT INTO video_snapshots (
                video_id, collected_at, title, published_at, duration_sec,
                views, likes, comments, saves, shares, new_followers, profile_visits,
                bounce_2s, complete_5s, complete_full, avg_watch_sec, retention_2m,
                work_status, has_hard_cta, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ev["videoId"],
                collected_at,
                ev["title"],
                ev["publishedAt"],
                ev["durationSec"],
                ev["views"],
                ev["likes"],
                ev["comments"],
                ev["saves"],
                ev["shares"],
                ev["newFollowers"],
                ev["profileVisits"],
                ev["bounce2s"],
                ev["complete5s"],
                ev["completeFull"],
                ev["avgWatchSec"],
                ev["retention2m"],
                ev["workStatus"],
                1 if ev["hasHardCta"] else 0,
                json.dumps(v, ensure_ascii=False),
            ),
        )
        conn.execute(
            """
            INSERT INTO decisions (
                collected_at, video_id, action, score, budget_rmb,
                target_goal, launch_window, reason, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                collected_at,
                ev["videoId"],
                ev["action"],
                ev["score"],
                ev["budgetRmb"],
                ev["targetGoal"],
                ev["launchWindow"],
                ev["decisionNote"],
                json.dumps(ev, ensure_ascii=False),
            ),
        )
    conn.commit()


def format_mobile_report(
    snapshot: dict[str, Any],
    evaluations: list[dict[str, Any]],
    prev_acct: sqlite3.Row | None,
    cfg: dict[str, Any],
    now: datetime,
) -> str:
    status = snapshot.get("status", "ok")
    display = cfg.get("account", {}).get("displayName", "我的抖音号")
    stamp = now.strftime("%m-%d %H:%M")

    if status == "login_expired":
        return (
            f"【抖音监测提醒 · {stamp}】\n"
            f"账号：{display}\n"
            "状态：创作者中心登录已过期，本次未采集到新数据。\n"
            "处理：回电脑打开 OpenClaw 浏览器访问 https://creator.douyin.com 扫码登录一次，即可自动恢复 12h 监测。"
        )
    if status != "ok":
        err = snapshot.get("error", "未知采集异常")
        return (
            f"【抖音监测异常 · {stamp}】\n"
            f"账号：{display}\n"
            f"原因：{err}\n"
            "建议：检查创作者中心页面状态或重新执行采集脚本。"
        )

    acct = snapshot.get("account", {})
    followers = acct.get("followers")
    following = acct.get("following")
    total_likes = acct.get("totalLikes")
    f_delta_str = ""
    if prev_acct is not None and followers is not None and prev_acct["followers"] is not None:
        df = int(followers) - int(prev_acct["followers"])
        sign = "+" if df >= 0 else ""
        f_delta_str = f"（较上次 {sign}{df}）"

    monthly_cap = int(cfg.get("budget", {}).get("monthlyCap", 1000))
    spent = int(cfg.get("budget", {}).get("spentThisMonth", 0))
    remaining = max(0, monthly_cap - spent)

    lines = [
        f"【抖音监测日报 · {stamp}】",
        f"账号：{display}",
        f"粉丝：{followers if followers is not None else '暂无'}{f_delta_str}｜关注：{following if following is not None else '暂无'}｜获赞：{total_likes if total_likes is not None else '暂无'}",
        f"本月DOU+预算：已用 {spent} / 上限 {monthly_cap} 元（余 {remaining} 元）",
        "----------------",
    ]

    if not evaluations:
        lines.append("暂无可评估的最新视频。")
    else:
        for idx, ev in enumerate(evaluations[:5], 1):
            vd = f"（+{ev['viewsDelta']:,}）" if ev["viewsDelta"] is not None and ev["viewsDelta"] >= 0 else ""
            title_short = ev["title"][:22] + ("…" if len(ev["title"]) > 22 else "")
            lines.append(f"{idx}. 《{title_short}》｜{ev['action']}（{ev['score']}分）")
            lines.append(
                f"   播放 {ev['views']:,}{vd}｜2s跳出 {pct(ev['bounce2s'], 1)}｜5s完播 {pct(ev['complete5s'], 1)}"
            )
            lines.append(
                f"   赞 {ev['likes']} / 评 {ev['comments']} / 藏 {ev['saves']} / 转 {ev['shares']}｜涨粉 +{ev['newFollowers']}（{pct(ev['followRate'])}）"
            )
            if ev["budgetRmb"] > 0:
                lines.append(
                    f"   • 预算：{ev['budgetRmb']}元（{ev['durationHours']}h，耗至{ev['stopLossSpend']}元复查止损）"
                )
                lines.append(f"   • 目标：{ev['targetGoal']}")
                lines.append(f"   • 时间：{ev['launchWindow']}")
                creators = [c for c in cfg.get("targeting", {}).get("similarCreators", []) if c and "填写" not in c]
                if creators:
                    lines.append(f"   • 定向：相似达人（{'、'.join(creators[:5])}）")
                if ev["warnings"]:
                    lines.append(f"   • 提醒：{'；'.join(ev['warnings'][:2])}")
            else:
                lines.append(f"   • 结论：{ev['decisionNote']}")

    lines.append("----------------")
    lines.append("安全提醒：本助手仅做只读监测与决策，不自动扣款；若需投放请用浏览器打开 https://doujia.douyin.com（避开iOS 30%苹果税）手动确认。")
    return "\n".join(lines)


def format_markdown_report(
    snapshot: dict[str, Any],
    evaluations: list[dict[str, Any]],
    prev_acct: sqlite3.Row | None,
    cfg: dict[str, Any],
    now: datetime,
    mobile_text: str,
) -> str:
    header = f"# 抖音监测与 DOU+ 投放决策报告（{now.strftime('%Y-%m-%d %H:%M')}）\n\n"
    if snapshot.get("status", "ok") != "ok":
        return header + mobile_text + "\n"

    table = [
        "| 视频 | 播放（增量） | 2s跳出 | 5s完播 | 评论率 | 收藏率 | 吸粉率 | 综合分 | 决策 | 建议预算 | 目标 | 开投时间 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---|",
    ]
    for ev in evaluations:
        vd = f"+{ev['viewsDelta']:,}" if ev["viewsDelta"] is not None else "-"
        table.append(
            f"| {ev['title']} | {ev['views']:,} ({vd}) | {pct(ev['bounce2s'], 1)} | "
            f"{pct(ev['complete5s'], 1)} | {pct(ev['commentRate'])} | {pct(ev['saveRate'])} | "
            f"{pct(ev['followRate'])} | {ev['score']} | {ev['action']} | {ev['budgetRmb']} 元 | "
            f"{ev['targetGoal']} | {ev['launchWindow']} |"
        )
    return header + "\n".join(table) + "\n\n## 手机端推送预览\n\n```text\n" + mobile_text + "\n```\n"


def build_demo_snapshot(now: datetime) -> dict[str, Any]:
    """Synthetic demo payload containing zero personal data."""
    return {
        "status": "ok",
        "collectedAt": now.isoformat(),
        "account": {"followers": 1200, "following": 180, "totalLikes": 15400},
        "videos": [
            {
                "videoId": "demo_v1",
                "title": "示例视频A：高前5秒留存 + 强收藏破圈稿",
                "publishedAt": (now - timedelta(hours=8)).isoformat(),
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
            },
            {
                "videoId": "demo_v2",
                "title": "示例视频B：前5秒跳出高但2分钟留存很强",
                "publishedAt": (now - timedelta(hours=18)).isoformat(),
                "durationSec": 360,
                "views": 620,
                "likes": 22,
                "comments": 0,
                "saves": 10,
                "shares": 3,
                "newFollowers": 2,
                "profileVisits": 11,
                "bounce2s": 0.49,
                "complete5s": 0.24,
                "completeFull": 0.02,
                "avgWatchSec": 18.0,
                "retention2m": 0.041,
                "workStatus": "正常",
            },
            {
                "videoId": "demo_v3",
                "title": "示例视频C：含硬导流关键词（评论区扣字领资料）",
                "publishedAt": (now - timedelta(hours=10)).isoformat(),
                "durationSec": 180,
                "views": 1800,
                "likes": 60,
                "comments": 14,
                "saves": 35,
                "shares": 8,
                "newFollowers": 12,
                "profileVisits": 45,
                "bounce2s": 0.33,
                "complete5s": 0.41,
                "workStatus": "正常",
            },
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate creator analytics snapshot & emit DOU+ decisions.")
    parser.add_argument("--config", type=Path, default=None, help="Path to config JSON (defaults to config.local.json).")
    parser.add_argument("--snapshot", type=Path, default=None, help="Path to normalized snapshot JSON.")
    parser.add_argument("--demo", action="store_true", help="Run with synthetic demo data (no personal info).")
    parser.add_argument("--no-save", action="store_true", help="Do not write snapshot to SQLite or markdown archive.")
    parser.add_argument("--format", choices=("mobile", "markdown", "json"), default="mobile", help="Output format.")
    args = parser.parse_args()

    cfg = load_config(args.config)
    tz_name = cfg.get("schedule", {}).get("timezone", "Asia/Shanghai")
    tz = ZoneInfo(tz_name)
    now = datetime.now(tz)

    if args.demo:
        snapshot = build_demo_snapshot(now)
    elif args.snapshot is not None:
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    else:
        raw = sys.stdin.read().strip()
        if not raw:
            parser.error("Provide --snapshot <file>, --demo, or JSON via stdin.")
        snapshot = json.loads(raw)

    collected_at = snapshot.get("collectedAt") or now.isoformat()
    collected_dt = parse_iso(collected_at, tz) or now

    data_dir = resolve_data_dir(cfg)
    db_path = data_dir / "douyin_monitor.sqlite"
    conn = init_db(db_path)

    prev_acct = get_prev_account(conn, collected_dt.isoformat())
    monthly_cap = int(cfg.get("budget", {}).get("monthlyCap", 1000))
    spent = int(cfg.get("budget", {}).get("spentThisMonth", 0))
    remaining_budget = max(0, monthly_cap - spent)

    evaluations: list[dict[str, Any]] = []
    if snapshot.get("status", "ok") == "ok":
        for v in snapshot.get("videos", []):
            vid = str(v.get("videoId") or v.get("title") or "unknown")
            prev_v = get_prev_video(conn, vid, collected_dt.isoformat())
            evaluations.append(evaluate_video(v, prev_v, collected_dt, cfg, remaining_budget, tz))

    if not args.no_save and not args.demo:
        save_snapshot_and_decisions(conn, snapshot, collected_dt.isoformat(), evaluations)

    mobile_text = format_mobile_report(snapshot, evaluations, prev_acct, cfg, collected_dt)
    md_text = format_markdown_report(snapshot, evaluations, prev_acct, cfg, collected_dt, mobile_text)

    if not args.no_save and not args.demo:
        reports_dir = data_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        out_md = reports_dir / f"{collected_dt.strftime('%Y-%m-%d_%H%M')}_抖音数据与投放决策.md"
        out_md.write_text(md_text, encoding="utf-8")
        latest_txt = data_dir / "latest_mobile_report.txt"
        latest_txt.write_text(mobile_text, encoding="utf-8")

    if args.format == "mobile":
        print(mobile_text)
    elif args.format == "markdown":
        print(md_text)
    else:
        print(
            json.dumps(
                {
                    "collectedAt": collected_dt.isoformat(),
                    "status": snapshot.get("status", "ok"),
                    "remainingBudgetRmb": remaining_budget,
                    "evaluations": evaluations,
                    "mobileReport": mobile_text,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
