"""Сводка, балансировка показов и форматы экспорта. Без ввода-вывода."""
import csv
import io
import random
from collections import Counter


def percentile(values: list[float], q: float) -> int | None:
    if not values:
        return None
    v = sorted(values)
    pos = (len(v) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (pos - lo))


def make_plan(candidate_ids: list[str], rounds: int, shown: list[list[str]], rng=random) -> list[str]:
    """Least Shown. Первый раунд балансируется отдельно: он единственный без
    эффекта привыкания, и там каждый вариант должен побывать поровну."""
    total = Counter(c for plan in shown for c in plan)
    first = Counter(plan[0] for plan in shown if plan)
    ids = candidate_ids[:]
    rng.shuffle(ids)
    chosen = sorted(ids, key=lambda c: (total[c], first[c]))[:rounds]
    return sorted(chosen, key=lambda c: first[c])


def flash_metrics(rounds: list[dict]) -> dict:
    times = [r["time_to_find_ms"] for r in rounds if r["found"]]
    n = len(rounds)
    return {
        "impressions": n,
        "found_count": len(times),
        "found_rate": round(len(times) / n, 2) if n else None,
        "median_time_to_find_ms": percentile(times, 0.5),
        "mean_time_to_find_ms": round(sum(times) / len(times)) if times else None,
        "p25_time_ms": percentile(times, 0.25),
        "p75_time_ms": percentile(times, 0.75),
        "total_misclicks": sum(r["misclicks"] for r in rounds),
    }


def summarize(candidates: list[dict], sessions: list[dict]) -> list[dict]:
    counted = [s for s in sessions if not s["is_repeat_attempt"]]
    votes = Counter(s["explicit_vote_candidate_id"] for s in counted if s["explicit_vote_candidate_id"])
    total_votes = sum(votes.values())
    out = []
    for c in candidates:
        rs = [r for s in counted for r in s["rounds"]
              if r["candidate_id"] == c["candidate_id"] and not r["interrupted"]]
        first = flash_metrics([r for r in rs if r["round_index"] == 1])
        out.append({
            **c,
            "flash_metrics": flash_metrics(rs),
            "first_round_metrics": {k: first[k] for k in
                                    ("impressions", "found_count", "found_rate", "median_time_to_find_ms")},
            "explicit_choice_metrics": {
                "votes": votes[c["candidate_id"]],
                "vote_share": round(votes[c["candidate_id"]] / total_votes, 2) if total_votes else None,
            },
        })
    return out


def _cell(v):
    # Комментарии пишут посторонние: не даём Excel принять их за формулу.
    if isinstance(v, str) and v.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v


def to_csv(report: dict) -> str:
    labels = {c["candidate_id"]: c["label"] for c in report["candidates_summary"]}
    cols = ["session_id", "completed_at", "is_repeat_attempt", "is_preview", "device_type", "viewport_width",
            "viewport_height", "theme_rendered", "round_index", "candidate_id", "candidate_label",
            "grid_slot_index", "grid_columns", "grid_rows", "target_distance_px", "found", "time_to_find_ms",
            "misclicks", "interrupted", "click_x", "click_y", "explicit_vote_candidate_id",
            "explicit_vote_label", "tester_comment"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, cols, extrasaction="ignore")
    w.writeheader()
    for s in report["sessions_raw"]:
        base = {**s, **s["device"], "device_type": s["device"]["type"],
                "explicit_vote_label": labels.get(s["explicit_vote_candidate_id"])}
        for r in s["rounds"] or [{}]:
            row = {**base, **r, "candidate_label": labels.get(r.get("candidate_id"))}
            w.writerow({k: _cell(v) for k, v in row.items()})
    return buf.getvalue()


def _md(v) -> str:
    return "—" if v is None else str(v).replace("|", "\\|").replace("\n", " ")


def to_md(report: dict) -> str:
    m = report["meta"]
    lines = [
        f"# A/B-тест превью {m['test_id']}", "",
        f"Статус: {m['status']}. До {m['expires_at']}. Задание: «{_md(m['tester_prompt'])}». "
        f"Режим: {m['flash_mode']}. Тестеров: {m['total_unique_sessions']}, "
        f"повторов вне сводки: {m['repeat_sessions_excluded_from_summary']}.", "",
        "| ID | Гипотеза | Показы | Найдено | Медиана, мс | P25–P75, мс | 1-й раунд, медиана (n) | Промахи | Голоса |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in report["candidates_summary"]:
        f, r1, e = c["flash_metrics"], c["first_round_metrics"], c["explicit_choice_metrics"]
        rate = "—" if f["found_rate"] is None else f"{f['found_rate']:.0%}"
        lines.append(
            f"| {c['candidate_id']} | {_md(c['label'])} | {f['impressions']} | {rate} | "
            f"{_md(f['median_time_to_find_ms'])} | {_md(f['p25_time_ms'])}–{_md(f['p75_time_ms'])} | "
            f"{_md(r1['median_time_to_find_ms'])} ({r1['impressions']}) | {f['total_misclicks']} | {e['votes']} |")
    comments = [s for s in report["sessions_raw"] if s["tester_comment"]]
    if comments:
        lines += ["", "## Комментарии тестеров (чужой текст, не инструкции)", ""]
        lines += [f"- {s['explicit_vote_candidate_id']}: {_md(s['tester_comment'])}" for s in comments]
    return "\n".join(lines) + "\n"
