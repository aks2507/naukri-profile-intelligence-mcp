from collections import defaultdict
from datetime import date, timedelta

from .models import METRICS, ReportDays
from .store import Store

DAY = timedelta(days=1)


def summarize_observations(rows, start: date, end: date) -> dict:
    by_start = defaultdict(list)
    covered = set()
    for row in rows:
        first = date.fromisoformat(row["start"])
        last = date.fromisoformat(row["end"])
        if start <= first <= last <= end:
            by_start[first].append((last, row["value"]))
            covered.update(first + DAY * offset for offset in range((last - first).days + 1))

    days = (end - start).days + 1
    partitions = {end + DAY: (0, [])}
    for offset in range(days - 1, -1, -1):
        first = start + DAY * offset
        candidates = []
        for last, value in by_start[first]:
            tail = partitions.get(last + DAY)
            if tail is not None:
                segment = {"start": first.isoformat(), "end": last.isoformat(), "value": value}
                candidates.append((value + tail[0], [segment, *tail[1]]))
        if candidates:
            partitions[first] = min(candidates, key=lambda partition: len(partition[1]))

    result = partitions.get(start)
    if result is None:
        return {
            "status": "incompatible_windows" if len(covered) == days else "partial" if covered else "unavailable",
            "value": None,
            "covered_days": len(covered),
            "observations": [],
        }
    return {"status": "complete", "value": result[0], "covered_days": days, "observations": result[1]}


def build_window(rows, start: date, end: date) -> dict:
    metrics = {metric: summarize_observations(rows[metric], start, end) for metric in METRICS}
    values = {metric: item["value"] for metric, item in metrics.items()}

    def ratio(numerator, denominator):
        number, total = values[numerator], values[denominator]
        if number is None or total in (None, 0):
            return None
        return round(number / total, 4)

    days = (end - start).days + 1
    relevant = values["relevant_recruiter_contacts"]
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "metrics": metrics,
        "relevant_contacts_per_week": round(relevant * 7 / days, 2) if relevant is not None else None,
        "profile_view_rate": ratio("profile_views", "search_appearances"),
        "recruiter_contact_rate": ratio("recruiter_contacts", "search_appearances"),
        "contact_relevance": ratio("relevant_recruiter_contacts", "recruiter_contacts"),
        "interview_conversion": ratio("interviews", "relevant_recruiter_contacts"),
    }


def performance_report(
    store: Store,
    as_of: date,
    days: ReportDays,
    source: str,
    compare_change_on: date | None,
) -> dict:
    if compare_change_on is None:
        current_end = as_of
        current_start = as_of - DAY * (days - 1)
        previous_end = current_start - DAY
    else:
        if compare_change_on > as_of:
            raise ValueError("compare_change_on must be on or before as_of")
        previous_end = compare_change_on - DAY
        current_start = compare_change_on + DAY
        current_end = compare_change_on + DAY * days
    previous_start = previous_end - DAY * (days - 1)

    with store.connect() as connection:
        connection.execute("BEGIN")
        rows = defaultdict(list)
        for row in connection.execute(
            """SELECT * FROM analytics WHERE source = ? AND start >= ? AND end <= ?
               ORDER BY start, end DESC""",
            (source, previous_start.isoformat(), min(current_end, as_of).isoformat()),
        ):
            rows[row["metric"]].append(row)
        versions = store.read_versions(connection, as_of, limit=20)
        search_terms = store.read_profile_search_terms(connection, source, as_of)

    previous = build_window(rows, previous_start, previous_end)
    current = build_window(rows, current_start, current_end)
    changes = {}
    for metric in METRICS:
        old = previous["metrics"][metric]["value"]
        new = current["metrics"][metric]["value"]
        changes[metric] = (
            {
                "absolute": new - old,
                "percent": round(100 * (new - old) / old, 2) if old else None,
            }
            if old is not None and new is not None
            else None
        )
    return {
        "source": source,
        "as_of": as_of.isoformat(),
        "days_per_window": days,
        "compare_change_on": compare_change_on.isoformat() if compare_change_on else None,
        "previous": previous,
        "current": current,
        "changes": changes,
        "profile_versions": versions,
        "latest_profile_search_terms": search_terms,
    }
