#!/usr/bin/env python3
"""Monitor Maoyan cinema showtimes for IMAX GT screenings and send WeChat alerts."""

from __future__ import annotations

import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

CINEMA_ID = os.getenv("CINEMA_ID", "12261").strip()
MOVIE_ID = os.getenv("MOVIE_ID", "1474442").strip()
START_DATE = os.getenv("START_DATE", "2026-12-21").strip()
STATE_FILE = os.getenv("STATE_FILE", "state.json").strip()
PUSHPLUS_TOKEN = os.getenv("PUSHPLUS_TOKEN", "").strip()
SERVERCHAN_KEY = os.getenv("SERVERCHAN_KEY", "").strip()
TEST_NOTIFY = os.getenv("TEST_NOTIFY", "").strip().lower() in ("1", "true", "yes")
DRY_RUN = os.getenv("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
BUY_URL = f"https://m.maoyan.com/shows/{CINEMA_ID}?movieId={MOVIE_ID}"

ENDPOINTS = (
    f"https://m.maoyan.com/ajax/cinemaDetail?cinemaId={CINEMA_ID}&movieId={MOVIE_ID}",
    f"https://i.maoyan.com/ajax/cinemaDetail?cinemaId={CINEMA_ID}&movieId={MOVIE_ID}",
)

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": "https://m.maoyan.com/",
}


def now_beijing_iso() -> str:
    """Return current Beijing time formatted as ISO-8601 string."""
    tz_bj = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.now(tz_bj).strftime("%Y-%m-%d %H:%M:%S+08:00")


def is_imax_gt(hall_name: str) -> bool:
    """Return True iff hall_name refers to an IMAX GT hall."""
    lower = hall_name.lower()
    return "imax" in lower and "gt" in lower


def fetch_cinema_data() -> dict[str, Any]:
    """Fetch Maoyan cinemaDetail JSON with fallback endpoint and retries."""
    errors: list[str] = []
    for url in ENDPOINTS:
        for attempt in range(1, 3):
            req = urllib.request.Request(url, headers=REQUEST_HEADERS)
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    status = resp.status
                    body = resp.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as exc:
                snippet = exc.read().decode("utf-8", errors="replace")[:160].replace("\n", " ")
                errors.append(f"{url} (attempt {attempt}): HTTP {exc.code} - {snippet}")
            except Exception as exc:
                errors.append(f"{url} (attempt {attempt}): {exc}")
            else:
                try:
                    data = json.loads(body)
                except json.JSONDecodeError as exc:
                    snippet = body[:160].replace("\n", " ")
                    errors.append(
                        f"{url} (attempt {attempt}): HTTP {status} non-JSON ({exc}) - {snippet}"
                    )
                else:
                    if isinstance(data, dict) and isinstance(data.get("showData"), dict):
                        return data
                    snippet = body[:160].replace("\n", " ")
                    errors.append(
                        f"{url} (attempt {attempt}): HTTP {status} missing showData - {snippet}"
                    )
            time.sleep(1.5)

    raise RuntimeError("Failed to fetch Maoyan cinema data:\n" + "\n".join(errors))


def extract_gt_shows(
    data: dict[str, Any],
) -> tuple[str, str, list[str], dict[str, list[dict[str, str]]]]:
    """Extract cinema/movie names, all show dates, and IMAX GT shows >= START_DATE."""
    show_data = data.get("showData", {})
    cinema_name = str(show_data.get("cinemaName") or f"Cinema {CINEMA_ID}")
    movies = show_data.get("movies") or []

    target_movie: dict[str, Any] | None = None
    for movie in movies:
        if str(movie.get("id")) == MOVIE_ID:
            target_movie = movie
            break

    if target_movie is None:
        return cinema_name, f"Movie {MOVIE_ID}", [], {}

    movie_name = str(target_movie.get("nm") or f"Movie {MOVIE_ID}")
    all_dates_set: set[str] = set()
    matched_gt_by_date: dict[str, list[dict[str, str]]] = {}

    for show in target_movie.get("shows") or []:
        show_date = str(show.get("showDate") or "").strip()
        if not show_date:
            continue
        all_dates_set.add(show_date)
        if show_date < START_DATE:
            continue

        gt_list: list[dict[str, str]] = []
        for item in show.get("plist") or []:
            hall = str(item.get("th") or "")
            if not is_imax_gt(hall):
                continue
            # ticketStatus 0 is normal on-sale showtime; skip explicitly cancelled ones if any
            ticket_status = item.get("ticketStatus", 0)
            if ticket_status not in (0, None, ""):
                continue
            gt_list.append(
                {
                    "tm": str(item.get("tm") or ""),
                    "tp": str(item.get("tp") or ""),
                    "lang": str(item.get("lang") or ""),
                    "th": hall,
                    "seqNo": str(item.get("seqNo") or ""),
                }
            )

        if gt_list:
            gt_list.sort(key=lambda x: (x["tm"], x["seqNo"]))
            matched_gt_by_date[show_date] = gt_list

    return cinema_name, movie_name, sorted(all_dates_set), matched_gt_by_date


def _post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    """POST JSON payload and return parsed JSON response."""
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    return json.loads(body)


def send_wechat(title: str, markdown_body: str) -> bool:
    """Send WeChat notification via PushPlus and/or Server酱. Returns True if any succeeds."""
    if DRY_RUN:
        print(f"[DRY_RUN] TITLE: {title}")
        print("[DRY_RUN] BODY:")
        print(markdown_body)
        return True

    if not PUSHPLUS_TOKEN and not SERVERCHAN_KEY:
        print(
            "Warning: Neither PUSHPLUS_TOKEN nor SERVERCHAN_KEY is configured; cannot send WeChat notification.",
            file=sys.stderr,
        )
        return False

    any_success = False

    if PUSHPLUS_TOKEN:
        try:
            res = _post_json(
                "https://www.pushplus.plus/send",
                {
                    "token": PUSHPLUS_TOKEN,
                    "title": title,
                    "content": markdown_body,
                    "template": "markdown",
                },
            )
            if res.get("code") == 200:
                print(f"PushPlus notification sent successfully: {res.get('msg')}")
                any_success = True
            else:
                print(f"PushPlus error response: {res}", file=sys.stderr)
        except Exception as exc:
            print(f"PushPlus request failed: {exc}", file=sys.stderr)

    if SERVERCHAN_KEY:
        try:
            res = _post_json(
                f"https://sctapi.ftqq.com/{SERVERCHAN_KEY}.send",
                {
                    "title": title,
                    "desp": markdown_body,
                },
            )
            if res.get("code") == 0:
                print("Server酱 notification sent successfully.")
                any_success = True
            else:
                print(f"Server酱 error response: {res}", file=sys.stderr)
        except Exception as exc:
            print(f"Server酱 request failed: {exc}", file=sys.stderr)

    return any_success


def load_state(path: str) -> dict[str, Any]:
    """Load persisted state JSON or return defaults."""
    default: dict[str, Any] = {
        "notified_dates": {},
        "consecutive_failures": 0,
        "failure_notified": False,
        "last_checked": None,
    }
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if not isinstance(loaded, dict):
            return default
        return {
            "notified_dates": loaded.get("notified_dates")
            if isinstance(loaded.get("notified_dates"), dict)
            else {},
            "consecutive_failures": int(loaded.get("consecutive_failures") or 0),
            "failure_notified": bool(loaded.get("failure_notified") or False),
            "last_checked": loaded.get("last_checked"),
        }
    except Exception as exc:
        print(f"Warning: failed to read {path}, using default state: {exc}", file=sys.stderr)
        return default


def save_state(path: str, state: dict[str, Any]) -> None:
    """Persist state JSON cleanly."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")


def format_shows_markdown(
    cinema_name: str,
    movie_name: str,
    dates_to_show: list[str],
    matched_gt_by_date: dict[str, list[dict[str, str]]],
) -> str:
    """Format new IMAX GT dates and showtimes as Markdown."""
    lines = [
        f"**影院**：{cinema_name}",
        f"**影片**：{movie_name}",
        f"**筛选条件**：`{START_DATE}` 及以后 · 仅限 IMAX GT 厅",
        "",
    ]
    for show_date in dates_to_show:
        shows = matched_gt_by_date[show_date]
        lines.append(f"### {show_date}（共 {len(shows)} 场 IMAX GT）")
        for s in shows:
            meta = " / ".join(part for part in (s["tp"], s["lang"]) if part)
            lines.append(f"- **{s['tm']}** ({meta}) - {s['th']}")
        lines.append("")

    lines.append(f"[点击直达猫眼购票页]({BUY_URL})")
    return "\n".join(lines)


def main() -> int:
    state = load_state(STATE_FILE)
    prev_snapshot = json.dumps(state, sort_keys=True, ensure_ascii=False)

    try:
        data = fetch_cinema_data()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
        if state["consecutive_failures"] >= 3 and not state.get("failure_notified", False):
            warn_title = "猫眼排片监控连续抓取失败提醒"
            warn_body = (
                f"连续 **{state['consecutive_failures']}** 次抓取猫眼接口失败，"
                "云端 IP 可能触发了风控拦截。\n\n"
                f"**最后报错摘要**：\n```\n{str(exc)[:600]}\n```\n\n"
                f"可手动打开确认：[猫眼页面]({BUY_URL})"
            )
            if send_wechat(warn_title, warn_body):
                state["failure_notified"] = True
        state["last_checked"] = now_beijing_iso()
        if not DRY_RUN:
            save_state(STATE_FILE, state)
        return 1

    # Fetch succeeded; reset failure counters if needed
    state["consecutive_failures"] = 0
    state["failure_notified"] = False

    cinema_name, movie_name, all_dates, matched_gt_by_date = extract_gt_shows(data)
    print(f"Cinema: {cinema_name}")
    print(f"Movie: {movie_name} (ID {MOVIE_ID})")
    print(f"All current dates: {all_dates}")
    print(f"Matched IMAX GT dates (>= {START_DATE}): {sorted(matched_gt_by_date)}")

    if TEST_NOTIFY:
        title = f"[测试] 猫眼排片监控正常 - {movie_name}"
        dates_text = "、".join(all_dates) if all_dates else "暂无排片"
        matched_text = (
            "、".join(sorted(matched_gt_by_date)) if matched_gt_by_date else "暂未放出"
        )
        body = (
            f"云端抓取与微信推送链路测试成功！\n\n"
            f"- **影院**：{cinema_name}\n"
            f"- **影片**：{movie_name}\n"
            f"- **当前已有排片日期**：{dates_text}\n"
            f"- **目标条件（{START_DATE} 起 IMAX GT）**：{matched_text}\n"
            f"- **检测时间**：{now_beijing_iso()}\n\n"
            f"[打开猫眼影院页面]({BUY_URL})"
        )
        if not send_wechat(title, body):
            return 1
        print("Test notification completed without modifying notified_dates.")
        return 0

    notified_dates: dict[str, Any] = state["notified_dates"]
    new_dates = [d for d in sorted(matched_gt_by_date) if d not in notified_dates]

    if new_dates:
        title = f"新排片提醒：{movie_name} IMAX GT 已开 ({', '.join(new_dates)})"
        body = format_shows_markdown(cinema_name, movie_name, new_dates, matched_gt_by_date)
        if not send_wechat(title, body):
            print("Failed to deliver notification; keeping state unchanged.", file=sys.stderr)
            return 1
        for d in new_dates:
            notified_dates[d] = [s["tm"] for s in matched_gt_by_date[d]]
        print(f"Recorded newly notified dates: {new_dates}")
    else:
        print(f"No new IMAX GT dates >= {START_DATE} found.")

    # Only update last_checked and write state.json when meaningful state fields changed
    # so no-op 5-minute runs do not generate empty git commits.
    curr_snapshot = json.dumps(state, sort_keys=True, ensure_ascii=False)
    if curr_snapshot != prev_snapshot and not DRY_RUN:
        state["last_checked"] = now_beijing_iso()
        save_state(STATE_FILE, state)
        print(f"Updated {STATE_FILE}.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
