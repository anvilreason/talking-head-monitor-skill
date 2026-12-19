#!/usr/bin/env python3
"""Generate daily red/green highlighted Excel review tables for newly published videos only.

Features:
- Tracks already-reviewed videos in <dataDir>/reviewed_videos.json so previously audited videos are skipped.
- Produces the 3-column looping Excel layout (核心指标 | <视频标题> | 迭代建议) with orange headers.
- Automatically highlights severe issues in red (#F24949) and strong metrics in green (#B2D800).
- Pure local processing; zero auto-payment or private credentials embedded.
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
except ImportError:
    print("ERROR: openpyxl is required for Excel export. Install with: pip3 install openpyxl", file=sys.stderr)
    sys.exit(1)


DEFAULT_RED_GREEN_RULES = {
    "bounce2sRed": 0.43,
    "bounce2sGreen": 0.35,
    "complete5sRed": 0.35,
    "complete5sGreen": 0.42,
    "avgWatchLongRedSec": 20.0,
    "avgWatchLongGreenSec": 40.0,
    "completeShortRed": 0.10,
    "completeShortGreen": 0.15,
    "commentRateRed": 0.0015,
    "commentRateGreen": 0.0025,
    "saveRateRed": 0.005,
    "saveRateGreen": 0.012,
    "shareRateRed": 0.0015,
    "shareRateGreen": 0.004,
    "followRateRed": 0.002,
    "followRateGreen": 0.005,
    "profileVisitRateGreen": 0.015,
    "profileToFollowGreen": 0.12,
    "audience2440Red": 0.45,
    "audience2440Green": 0.60,
}


def load_config(skill_dir: Path, config_path: Optional[str]) -> Dict[str, Any]:
    candidates = []
    if config_path:
        candidates.append(Path(config_path))
    candidates.append(skill_dir / "config.local.json")
    candidates.append(skill_dir / "config.example.json")
    for p in candidates:
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                return json.load(f)
    return {}


def get_data_dir(skill_dir: Path, cfg: Dict[str, Any]) -> Path:
    raw = cfg.get("storage", {}).get("dataDir", "./data")
    p = Path(raw)
    if not p.is_absolute():
        p = (skill_dir / p).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_reviewed_registry(registry_path: Path) -> Dict[str, Any]:
    if not registry_path.exists():
        return {"updatedAt": None, "reviewedVideos": []}
    with registry_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_reviewed_registry(registry_path: Path, registry: Dict[str, Any]) -> None:
    registry["updatedAt"] = datetime.now().isoformat(timespec="seconds")
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    with registry_path.open("w", encoding="utf-8") as f:
        json.dump(registry, f, ensure_ascii=False, indent=2)


def video_key(v: Dict[str, Any]) -> str:
    vid = str(v.get("videoId") or "").strip()
    if vid:
        return f"id:{vid}"
    title = str(v.get("title") or "").strip()
    pub = str(v.get("publishedAt") or "").strip()
    return f"tp:{title}|{pub}"


def pct(val: Optional[float]) -> str:
    if val is None:
        return "后台未展示"
    return f"{val * 100:.2f}%"


def safe_div(num: Optional[float], den: Optional[float]) -> Optional[float]:
    if num is None or den is None or den <= 0:
        return None
    return num / den


def evaluate_video_rows(v: Dict[str, Any], rules: Dict[str, float]) -> List[Tuple[str, str, str, Optional[str]]]:
    views = v.get("views") or 0
    duration_sec = v.get("durationSec") or 0
    is_short = 0 < duration_sec < 120

    bounce2s = v.get("bounce2sRate")
    complete5s = v.get("complete5sRate")
    avg_watch = v.get("avgWatchSec")
    complete_rate = v.get("completeRate")

    comments = v.get("comments")
    saves = v.get("saves")
    shares = v.get("shares")
    net_followers = v.get("netFollowers")

    comment_rate = v.get("commentRate") if v.get("commentRate") is not None else safe_div(comments, views)
    save_rate = v.get("saveRate") if v.get("saveRate") is not None else safe_div(saves, views)
    share_rate = v.get("shareRate") if v.get("shareRate") is not None else safe_div(shares, views)
    follow_rate = v.get("followRate") if v.get("followRate") is not None else safe_div(net_followers, views)

    profile_visit_rate = v.get("profileVisitRate")
    profile_to_follow = v.get("profileToFollowRate")
    profile_source_share = v.get("profileSourceShare")

    aud_24_40 = v.get("audience24To40Rate")
    region_note = v.get("regionSummary") or "城市层级后台未展示"

    custom_advice = v.get("advice") or {}

    rows: List[Tuple[str, str, str, Optional[str]]] = []

    # 1. 2秒跳出率
    st_2s = None
    if bounce2s is not None:
        if bounce2s >= rules["bounce2sRed"]:
            st_2s = "red"
        elif bounce2s <= rules["bounce2sGreen"]:
            st_2s = "green"
    val_2s = pct(bounce2s) if bounce2s is not None else "后台未展示"
    adv_2s = custom_advice.get("bounce2s") or (
        "前 2 秒跳出偏高：删掉铺垫与学术开场，0 - 4 秒直接上强冲突金句 + 高信息密度视觉画面。"
        if st_2s == "red"
        else ("前 2 秒留存优秀，继续沿用该开场句式与画面节奏。" if st_2s == "green" else "处于观察区间，可继续打磨第一句冲突感。")
    )
    rows.append(("2 秒跳出率", val_2s, adv_2s, st_2s))

    # 2. 5秒完播率
    st_5s = None
    if complete5s is not None:
        if complete5s < rules["complete5sRed"]:
            st_5s = "red"
        elif complete5s >= rules["complete5sGreen"]:
            st_5s = "green"
    val_5s = pct(complete5s) if complete5s is not None else "后台未展示"
    adv_5s = custom_advice.get("complete5s") or (
        "跌破 35% 生死线：第 3 - 5 秒必须立刻抛切身利益或反常识结论，且自然 5 秒完播低于 35% 严禁投 DOU+。"
        if st_5s == "red"
        else ("前 5 秒承接极佳，具备破池潜力。" if st_5s == "green" else "接近优质线，检查 3 - 5 秒是否有多余过渡词。")
    )
    rows.append(("5 秒完播率", val_5s, adv_5s, st_5s))

    # 3. 平均停留 / 完播
    st_stay = None
    if is_short and complete_rate is not None:
        if complete_rate < rules["completeShortRed"]:
            st_stay = "red"
        elif complete_rate >= rules["completeShortGreen"]:
            st_stay = "green"
    elif avg_watch is not None:
        if avg_watch < rules["avgWatchLongRedSec"]:
            st_stay = "red"
        elif avg_watch >= rules["avgWatchLongGreenSec"]:
            st_stay = "green"
    val_stay = f"{avg_watch:.2f} 秒 / {pct(complete_rate)}" if avg_watch is not None else f"后台未展示 / {pct(complete_rate)}"
    adv_stay = custom_advice.get("avgWatch") or (
        "中前段流失过快：压缩开场铺垫，每 15 - 20 秒加一次视觉切换/背后大字或具体算账数字。"
        if st_stay == "red"
        else ("停留与完播表现优秀，可作为同类型结构模板复用。" if st_stay == "green" else "留存处于中段观察区，可适度精简冗长段落。")
    )
    rows.append(("平均停留 / 完播", val_stay, adv_stay, st_stay))

    # 4. 评论率
    st_cmt = None
    if comment_rate is not None:
        if comment_rate < rules["commentRateRed"]:
            st_cmt = "red"
        elif comment_rate >= rules["commentRateGreen"]:
            st_cmt = "green"
    val_cmt = f"{pct(comment_rate)}（{comments if comments is not None else 0} 条评论）"
    adv_cmt = custom_advice.get("commentRate") or (
        "评论率偏低：结尾强制留 1 个只需打 1 - 3 字的低门槛互动题，并于发片 5 分钟内主号置顶自曝首评。"
        if st_cmt == "red"
        else ("评论互动活跃，发片 30 分钟内及时回复评论进一步助推破池。" if st_cmt == "green" else "可微调首评引导话术，进一步降低评论门槛。")
    )
    rows.append(("评论率（你当前最大短板）", val_cmt, adv_cmt, st_cmt))

    # 5. 收藏率 & 转发率
    st_ss = None
    if save_rate is not None or share_rate is not None:
        if (save_rate is not None and save_rate >= rules["saveRateGreen"]) or (
            share_rate is not None and share_rate >= rules["shareRateGreen"]
        ):
            st_ss = "green"
        elif (save_rate is not None and save_rate < rules["saveRateRed"]) and (
            share_rate is not None and share_rate < rules["shareRateRed"]
        ):
            st_ss = "red"
    val_ss = f"收藏 {pct(save_rate)}（{saves if saves is not None else 0} 次） / 转发 {pct(share_rate)}（{shares if shares is not None else 0} 次）"
    adv_ss = custom_advice.get("saveShare") or (
        "干货含金量与可复用性极强，属于核心王牌母题，建议围绕同主题做系列连载。"
        if st_ss == "green"
        else (
            "缺少可抄清单与社交货币：中段补 1 张 3 步实操清单卡，并自然带 1 句普世转发触发。"
            if st_ss == "red"
            else "中规中矩，可增加结构化清单卡片进一步拉升收藏。"
        )
    )
    rows.append(("收藏率 & 转发率", val_ss, adv_ss, st_ss))

    # 6. 综合吸粉率
    st_flw = None
    if follow_rate is not None:
        if follow_rate < rules["followRateRed"]:
            st_flw = "red"
        elif follow_rate >= rules["followRateGreen"]:
            st_flw = "green"
    val_flw = f"{pct(follow_rate)}（净增 {net_followers if net_followers is not None else 0} 粉）"
    adv_flw = custom_advice.get("followRate") or (
        "吸粉率过低：在 00:25 - 00:40 植入 1 句真实投入轻身份锚点 + 1.8 秒极简无声铭牌，结尾给明确下期实操预期。"
        if st_flw == "red"
        else ("吸粉转化达标！可结合 DOU+「主页浏览」目标小额放大精准人群。" if st_flw == "green" else "具备一定转粉潜质，强化下期合集预期可冲 0.5%+。")
    )
    rows.append(("综合吸粉率（头号北极星）", val_flw, adv_flw, st_flw))

    # 7. 主页访问率 × 转粉率
    st_prof = None
    if profile_visit_rate is not None and profile_to_follow is not None:
        val_prof = f"主页访问 {pct(profile_visit_rate)} × 转粉 {pct(profile_to_follow)}"
        if profile_visit_rate >= rules["profileVisitRateGreen"] and profile_to_follow >= rules["profileToFollowGreen"]:
            st_prof = "green"
    else:
        src_note = f"（该视频流量来源中个人主页占 {pct(profile_source_share)}）" if profile_source_share is not None else ""
        val_prof = f"单作品后台未展示{src_note}"
    adv_prof = custom_advice.get("profile") or "持续优化主页四件套（简介利他承诺 + 3 条分工置顶 + 3 个追更合集）并在首评做纯站内合集指路。"
    rows.append(("主页访问率 × 转粉率", val_prof, adv_prof, st_prof))

    # 8. 24 - 40 岁一二线占比
    st_aud = None
    if aud_24_40 is not None:
        if aud_24_40 < rules["audience2440Red"]:
            st_aud = "red"
        elif aud_24_40 >= rules["audience2440Green"]:
            st_aud = "green"
    val_aud = f"24 - 40 岁：{pct(aud_24_40)}\n{region_note}" if aud_24_40 is not None else f"后台未展示（{region_note}）"
    adv_aud = custom_advice.get("audience") or (
        "目标客群纯度优秀！严守发片间隔 >= 24 小时与黄金发布档期，持续巩固该标签。"
        if st_aud == "green"
        else (
            "人群偏年轻或偏泛：把标题与案例痛点上移至 24 - 40 岁职场人效、商业算账与管理决策。"
            if st_aud == "red"
            else "持续追踪观众画像，保持 24 - 40 岁核心占比 >= 60%。"
        )
    )
    rows.append(("24 - 40 岁一二线占比", val_aud, adv_aud, st_aud))

    return rows


def export_excel(videos: List[Dict[str, Any]], out_path: Path, rules: Dict[str, float]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "新增视频数据复盘表"

    header_fill = PatternFill(start_color="FF8000", end_color="FF8000", fill_type="solid")
    red_fill = PatternFill(start_color="F24949", end_color="F24949", fill_type="solid")
    green_fill = PatternFill(start_color="B2D800", end_color="B2D800", fill_type="solid")

    header_font = Font(name="PingFang SC", size=12, bold=True, color="000000")
    metric_font = Font(name="PingFang SC", size=11, bold=True, color="000000")
    data_font = Font(name="PingFang SC", size=11, bold=False, color="111111")
    advice_font = Font(name="PingFang SC", size=11, bold=False, color="1F1F1F")

    thin_side = Side(border_style="thin", color="000000")
    gray_side = Side(border_style="thin", color="CCCCCC")
    header_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    metric_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    data_border = Border(left=thin_side, right=gray_side, top=gray_side, bottom=gray_side)
    advice_border = Border(left=gray_side, right=thin_side, top=gray_side, bottom=gray_side)

    row_idx = 1
    for v in videos:
        title = v.get("title", "未命名视频")
        meta_parts = []
        if v.get("publishedAt"):
            meta_parts.append(str(v["publishedAt"]))
        if v.get("durationText"):
            meta_parts.append(str(v["durationText"]))
        if v.get("views") is not None:
            meta_parts.append(f"播放 {v['views']}")
        if v.get("likes") is not None:
            meta_parts.append(f"赞 {v['likes']}")
        header_title = f"{title}（{'｜'.join(meta_parts)}）" if meta_parts else title

        ws.row_dimensions[row_idx].height = 34
        for col_idx, text in enumerate(["核心指标", header_title, "迭代建议"], start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=text)
            cell.fill = header_fill
            cell.font = header_font
            cell.border = header_border
            cell.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)
        row_idx += 1

        for metric, val, advice, status in evaluate_video_rows(v, rules):
            c1 = ws.cell(row=row_idx, column=1, value=metric)
            c2 = ws.cell(row=row_idx, column=2, value=val)
            c3 = ws.cell(row=row_idx, column=3, value=advice)

            c1.font = metric_font
            c2.font = data_font
            c3.font = advice_font

            if status == "red":
                c2.fill = red_fill
            elif status == "green":
                c2.fill = green_fill

            c1.border = metric_border
            c2.border = data_border
            c3.border = advice_border

            c1.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)
            c2.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)
            c3.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)

            lines_val = max(1, val.count("\n") + 1, int(len(val) / 26) + 1)
            lines_adv = max(1, advice.count("\n") + 1, int(len(advice) / 36) + 1)
            ws.row_dimensions[row_idx].height = max(28, max(lines_val, lines_adv) * 19 + 8)
            row_idx += 1

        ws.row_dimensions[row_idx].height = 18
        row_idx += 1

    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 48
    ws.column_dimensions["C"].width = 68

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Export red/green Excel review table for unreviewed videos only.")
    parser.add_argument("--snapshot", required=True, help="Path to collected snapshot JSON.")
    parser.add_argument("--config", default=None, help="Optional path to config.local.json.")
    parser.add_argument("--out", default=None, help="Optional output .xlsx path.")
    parser.add_argument("--include-reviewed", action="store_true", help="Include previously reviewed videos.")
    parser.add_argument("--dry-run", action="store_true", help="Do not update reviewed_videos.json.")
    args = parser.parse_args()

    skill_dir = Path(__file__).resolve().parent.parent
    cfg = load_config(skill_dir, args.config)
    data_dir = get_data_dir(skill_dir, cfg)
    registry_path = data_dir / "reviewed_videos.json"

    with open(args.snapshot, "r", encoding="utf-8") as f:
        snapshot = json.load(f)

    if snapshot.get("status") == "login_expired":
        print(json.dumps({"status": "login_expired", "message": "创作者中心登录已失效，请扫码恢复。"}, ensure_ascii=False))
        return

    all_videos = snapshot.get("videos") or []
    registry = load_reviewed_registry(registry_path)
    seen_keys = {item.get("key") for item in registry.get("reviewedVideos", [])}

    if args.include_reviewed:
        target_videos = all_videos
    else:
        target_videos = [v for v in all_videos if video_key(v) not in seen_keys]

    if not target_videos:
        print(
            json.dumps(
                {
                    "status": "no_new_videos",
                    "reviewedCountTotal": len(seen_keys),
                    "message": "本次巡检无未复盘的新发布视频，已自动跳过旧视频。",
                },
                ensure_ascii=False,
            )
        )
        return

    today_str = datetime.now().strftime("%Y-%m-%d")
    out_path = Path(args.out) if args.out else (data_dir / "reports" / f"{today_str}_新增视频复盘表.xlsx")
    export_excel(target_videos, out_path, DEFAULT_RED_GREEN_RULES)

    if not args.dry_run:
        now_iso = datetime.now().isoformat(timespec="seconds")
        for v in target_videos:
            k = video_key(v)
            if k not in seen_keys:
                registry.setdefault("reviewedVideos", []).append(
                    {
                        "key": k,
                        "videoId": v.get("videoId"),
                        "title": v.get("title"),
                        "publishedAt": v.get("publishedAt"),
                        "firstReviewedAt": now_iso,
                    }
                )
                seen_keys.add(k)
        save_reviewed_registry(registry_path, registry)

    print(
        json.dumps(
            {
                "status": "ok",
                "newVideosExported": len(target_videos),
                "outputPath": str(out_path),
                "registryPath": str(registry_path),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
