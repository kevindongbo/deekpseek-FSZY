"""任务完成度统计：在代码里算准，别让模型对着 76 条记录数人头。

口径：
  逾期未完成 = 截止时间 < 现在 且 任务完成状态 = false
  超期完成   = 有完成时间 且 完成时间 > 截止时间
  未完成人员 = 负责人 - 任务已完成人员（会签任务尤其需要这个）
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))

F_TITLE = "任务标题"
F_OWNERS = "负责人"
F_DONE_BY = "任务已完成人员"
F_DUE = "截止时间"
F_DONE_AT = "完成时间"
F_STATUS = "任务完成状态"
F_MODE = "任务完成方式"
F_DESC = "任务描述"


def _ts(value) -> float | None:
    """飞书日期字段是毫秒时间戳；兼容字符串/秒。"""
    if isinstance(value, (int, float)):
        v = float(value)
        return v / 1000 if v > 1e11 else v
    if isinstance(value, str) and value.strip().isdigit():
        v = float(value)
        return v / 1000 if v > 1e11 else v
    return None


def _fmt(ts: float | None) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d %H:%M")


def _day(ts: float) -> str:
    """取日期部分，用于按天比较。"""
    return datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d")


def _names(value) -> list[str]:
    """人员字段 -> 姓名列表；兼容 [{id,name}] / [{text}] / 字符串。"""
    out: list[str] = []
    if not value:
        return out
    if isinstance(value, str):
        return [value]
    for v in value if isinstance(value, list) else [value]:
        if isinstance(v, dict):
            name = v.get("name") or v.get("en_name") or v.get("text") or v.get("id")
            if name:
                out.append(str(name))
        elif v:
            out.append(str(v))
    return out


def _title(value) -> str:
    """任务标题是超链接字段 {link, text}。"""
    if isinstance(value, dict):
        return str(value.get("text") or value.get("link") or "")
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return str(value[0].get("text") or "")
    return str(value or "")


def analyze(records: list[dict], now: datetime | None = None, max_detail: int = 40) -> dict:
    now = now or datetime.now(TZ)
    now_ts = now.timestamp()

    total = len(records)
    done_cnt = 0
    overdue_open: list[dict] = []      # 逾期未完成
    late_done: list[dict] = []         # 超期完成
    per_person: dict[str, dict] = {}

    def bump(name: str, key: str) -> None:
        p = per_person.setdefault(
            name, {"姓名": name, "负责任务": 0, "已完成": 0, "逾期未完成": 0, "超期完成": 0}
        )
        p[key] += 1

    for r in records:
        f = r.get("fields") or {}
        title = _title(f.get(F_TITLE))
        owners = _names(f.get(F_OWNERS))
        done_by = _names(f.get(F_DONE_BY))
        due = _ts(f.get(F_DUE))
        done_at = _ts(f.get(F_DONE_AT))
        finished = bool(f.get(F_STATUS))
        mode = ""
        mv = f.get(F_MODE)
        mode = mv if isinstance(mv, str) else (mv[0] if isinstance(mv, list) and mv else "")

        if finished:
            done_cnt += 1
        for n in owners:
            bump(n, "负责任务")

        # 超期完成：按天比较（完成日期晚于截止日期才算超期，同一天算按时）
        if done_at and due and _day(done_at) > _day(due):
            late_done.append(
                {
                    "任务": title,
                    "负责人": owners,
                    "截止": _fmt(due),
                    "完成": _fmt(done_at),
                    "晚了": _days_late(done_at, due),
                }
            )
            for n in done_by or owners:
                bump(n, "超期完成")

        # 逾期未完成：还没完成、且已过截止时间
        if not finished and due and due < now_ts:
            pending = [n for n in owners if n not in done_by] or owners
            overdue_open.append(
                {
                    "任务": title,
                    "未完成的人": pending,
                    "截止": _fmt(due),
                    "已逾期": _days_late(now_ts, due),
                    "方式": mode,
                }
            )
            for n in pending:
                bump(n, "逾期未完成")

        for n in done_by:
            if finished or n in owners:
                bump(n, "已完成")

    overdue_open.sort(key=lambda x: x["已逾期"], reverse=True)
    people = sorted(per_person.values(), key=lambda p: (p["逾期未完成"], p["负责任务"]), reverse=True)

    # 表里自带的"是否已逾期"公式作为交叉核对（口径可能和我们不同，如实列出）
    formula = {}
    for r in records:
        v = (r.get("fields") or {}).get("是否已逾期")
        text = _title(v) if isinstance(v, list) and v else (v if isinstance(v, str) else "")
        if text:
            formula[text] = formula.get(text, 0) + 1

    return {
        "统计时间": now.strftime("%Y-%m-%d %H:%M"),
        "口径": "逾期未完成=已过截止且任务未完成；超期完成=完成时间晚于截止时间",
        "任务总数": total,
        "已完成": done_cnt,
        "未完成": total - done_cnt,
        "逾期未完成任务数": len(overdue_open),
        "超期完成任务数": len(late_done),
        "按人汇总": people,
        "表内公式口径": formula,
        "口径差异说明": (
            "「表内公式口径」是表自己的『是否已逾期』字段统计；"
            "和上面的数字不一致时，说明两边判定规则不同，回答时要把差异讲清楚，不要二选一。"
        ),
        "逾期未完成明细": overdue_open[:max_detail],
        "超期完成明细": late_done[:max_detail],
        "明细是否被截断": len(overdue_open) > max_detail or len(late_done) > max_detail,
    }


def _days_late(later: float, earlier: float) -> str:
    seconds = max(0.0, later - earlier)
    days = seconds / 86400
    if days >= 1:
        return f"{days:.1f} 天"
    hours = seconds / 3600
    if hours >= 1:
        return f"{hours:.1f} 小时"
    return f"{int(seconds // 60)} 分钟"
