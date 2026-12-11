from datetime import date, timedelta
import re

from .models import Job, SKILLS_LIMIT, VerifiedSkill, normalize
from .store import Store, skill_names

SEPARATOR = ", "
WEIGHTS = {
    "market_demand": 30,
    "experience_relevance": 25,
    "target_role_relevance": 20,
    "recruiter_search_evidence": 15,
    "demand_growth": 10,
}


def distinct_jobs(jobs: list[Job]) -> list[Job]:
    by_content = {}
    for job in jobs:
        identity = (normalize(job.title), normalize(job.company or ""), normalize(job.description))
        by_content.setdefault(identity, job)
    return list(by_content.values())


def mention_count(pattern: re.Pattern, jobs: list[Job]) -> int:
    return sum(bool(pattern.search(normalize(f"{job.title} {job.description}"))) for job in jobs)


def rank_skill(skill: VerifiedSkill, current, target, prior_target, search_evidence, min_jobs):
    aliases = {normalize(value) for value in (skill.name, *skill.aliases)}
    words = "|".join(re.escape(alias) for alias in sorted(aliases, key=lambda item: (-len(item), item)))
    pattern = re.compile(r"(?<![\w+#])(?:" + words + r")(?![\w+#])")
    hits = mention_count(pattern, target)
    target_share = hits / len(target)
    prior_share = mention_count(pattern, prior_target) / len(prior_target) if len(prior_target) >= min_jobs else None
    recruiter_hits = [
        count for term, count in search_evidence.counts.items() if normalize(term) in aliases
    ] if search_evidence else []
    signals = {
        "market_demand": mention_count(pattern, current) / len(current),
        "experience_relevance": skill.experience_relevance,
        "target_role_relevance": target_share,
        "recruiter_search_evidence": max(recruiter_hits) / search_evidence.total_searches if recruiter_hits else None,
        "demand_growth": (1 + target_share - prior_share) / 2 if prior_share is not None else None,
    }
    available_weight = sum(WEIGHTS[signal] for signal in signals if signals[signal] is not None)
    score = sum(WEIGHTS[signal] * value for signal, value in signals.items() if value is not None)
    return {
        "skill": skill.name,
        "evidence": skill.evidence,
        "mandatory": skill.mandatory,
        "score": round(100 * score / available_weight, 3),
        "target_job_mentions": hits,
        "signals": {key: round(value, 4) if value is not None else None for key, value in signals.items()},
        "effective_weights_percent": {
            signal: round(100 * WEIGHTS[signal] / available_weight, 2) if value is not None else 0
            for signal, value in signals.items()
        },
    }


def select_skills(ranked: list[dict], budget: int = SKILLS_LIMIT) -> list[dict]:
    # Charge each item for a separator, then credit back the one at the start.
    separator_length = len(SEPARATOR)
    mandatory = [item for item in ranked if item["mandatory"]]
    remaining = budget + separator_length - sum(len(item["skill"]) + separator_length for item in mandatory)
    if remaining < 0:
        raise ValueError(f"Mandatory skills require more than {budget} characters")

    best_by_cost = {0: (0, ())}
    for index, item in enumerate(ranked):
        if item["mandatory"]:
            continue
        cost = len(item["skill"]) + separator_length
        points = round(item["score"] * 1000)
        for spent, (score, chosen) in list(best_by_cost.items()):
            new_cost = spent + cost
            if new_cost > remaining:
                continue
            new_score = score + points
            if new_score > best_by_cost.get(new_cost, (-1, ()))[0]:
                best_by_cost[new_cost] = (new_score, (*chosen, index))

    _, (_, chosen) = max(best_by_cost.items(), key=lambda item: (item[1][0], -item[0]))
    return mandatory + [ranked[index] for index in chosen]


def recommend_skills(store: Store, role: str, as_of: date, days: int, min_jobs: int, min_gain: float) -> dict:
    first = as_of - timedelta(days=days - 1)
    prior_start = first - timedelta(days=days)
    role_key = normalize(role)
    with store.connect() as connection:
        connection.execute("BEGIN")
        jobs = store.read_jobs(connection, prior_start, as_of)
        inventory = store.read_skills(connection)
        search_evidence = store.read_search_evidence(connection, role, first, as_of)
        previous_versions = store.read_versions(connection, as_of, limit=1)

    current_jobs = distinct_jobs([job for job in jobs if job.posted_on >= first])
    target_jobs = [job for job in current_jobs if normalize(job.role) == role_key]
    prior_target = distinct_jobs([
        job for job in jobs if job.posted_on < first and normalize(job.role) == role_key
    ])
    baseline = previous_versions[0]["skills_text"] if previous_versions else None
    sample = {
        "start": first.isoformat(),
        "end": as_of.isoformat(),
        "all_jobs": len(current_jobs),
        "target_jobs": len(target_jobs),
        "prior_target_jobs": len(prior_target),
    }
    output = {"role": role, "character_limit": SKILLS_LIMIT, "sample": sample, "current_skills_text": baseline}
    if not inventory or len(target_jobs) < min_jobs:
        return {
            **output,
            "status": "insufficient_data",
            "reason": "Add verified skills and enough distinct job descriptions for the target role",
            "minimum_target_jobs": min_jobs,
            "recommend_change": False,
        }

    names = skill_names(inventory)
    baseline_parts = [part.strip() for part in (baseline or "").split(",") if part.strip()]
    baseline_keys = {names[normalize(part)] for part in baseline_parts if normalize(part) in names}
    ranked = sorted(
        (rank_skill(skill, current_jobs, target_jobs, prior_target, search_evidence, min_jobs) for skill in inventory),
        key=lambda row: (-row["score"], normalize(row["skill"])),
    )
    eligible = [
        row for row in ranked
        if row["mandatory"] or row["target_job_mentions"] or normalize(row["skill"]) in baseline_keys
    ]
    chosen = select_skills(eligible)
    selected_keys = {normalize(row["skill"]) for row in chosen}
    skills_text = SEPARATOR.join(row["skill"] for row in chosen)
    baseline_score = sum(row["score"] for row in ranked if normalize(row["skill"]) in baseline_keys)
    gain = round(sum(row["score"] for row in chosen) - baseline_score, 3) if baseline is not None else None
    unknown = [part for part in baseline_parts if normalize(part) not in names]
    added = [row["skill"] for row in chosen if normalize(row["skill"]) not in baseline_keys]
    removed = [
        part for part in baseline_parts
        if normalize(part) in names and names[normalize(part)] not in selected_keys
    ]
    adds_mandatory = any(row["mandatory"] and row["skill"] in added for row in chosen)
    if baseline is None:
        status = "baseline_missing"
    elif unknown:
        status = "verify_current_skills"
    elif (added or removed) and (adds_mandatory or gain >= min_gain):
        status = "change_recommended"
    else:
        status = "keep_current"
    return {
        **output,
        "status": status,
        "recommend_change": status == "change_recommended",
        "proposed_skills_text": skills_text,
        "characters_used": len(skills_text),
        "score_gain": gain,
        "minimum_score_gain": min_gain,
        "added": added,
        "removed": removed,
        "current_skills_needing_verification": unknown,
        "selected_skills": chosen,
    }
