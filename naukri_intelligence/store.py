from contextlib import contextmanager
from datetime import date
from pathlib import Path
import sqlite3

from .models import (
    ImportBatch, Job, ProfileChange, ProfileSearchTerms, RecruiterSearchEvidence, VerifiedSkill, normalize,
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS analytics (
    source TEXT NOT NULL,
    metric TEXT NOT NULL,
    start TEXT NOT NULL,
    end TEXT NOT NULL,
    observed_on TEXT NOT NULL,
    value INTEGER NOT NULL,
    PRIMARY KEY (source, metric, start, end)
);
CREATE INDEX IF NOT EXISTS analytics_by_date ON analytics (source, start, end);
CREATE TABLE IF NOT EXISTS jobs (
    source TEXT NOT NULL,
    job_id TEXT NOT NULL,
    posted_on TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (source, job_id)
);
CREATE INDEX IF NOT EXISTS jobs_by_date ON jobs (posted_on);
CREATE TABLE IF NOT EXISTS skills (
    name_key TEXT PRIMARY KEY NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS search_evidence (
    role_key TEXT NOT NULL,
    start TEXT NOT NULL,
    end TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (role_key, start, end)
);
CREATE TABLE IF NOT EXISTS profile_search_terms (
    source TEXT NOT NULL,
    observed_on TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (source, observed_on)
);
CREATE TABLE IF NOT EXISTS profile_versions (
    id INTEGER PRIMARY KEY,
    applied_on TEXT NOT NULL,
    skills_text TEXT NOT NULL,
    note TEXT,
    UNIQUE (applied_on, skills_text)
);
"""


def skill_names(skills: list[VerifiedSkill]) -> dict[str, str]:
    names: dict[str, str] = {}
    for skill in skills:
        key = normalize(skill.name)
        for name in (skill.name, *skill.aliases):
            alias = normalize(name)
            if names.setdefault(alias, key) != key:
                raise ValueError(f"Skill alias {name!r} matches more than one verified skill")
    return names


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def import_batch(self, batch: ImportBatch) -> dict:
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            changed = {}
            changed["analytics"] = connection.executemany(
                """INSERT INTO analytics VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (source, metric, start, end) DO UPDATE SET
                       observed_on = excluded.observed_on, value = excluded.value
                   WHERE excluded.observed_on >= analytics.observed_on
                     AND (excluded.observed_on <> analytics.observed_on OR excluded.value <> analytics.value)""",
                (
                    (obs.source, obs.metric, obs.start.isoformat(), obs.end.isoformat(),
                     (obs.observed_on or obs.end).isoformat(), obs.value)
                    for obs in batch.analytics
                ),
            ).rowcount
            changed["jobs"] = connection.executemany(
                """INSERT INTO jobs VALUES (?, ?, ?, ?)
                   ON CONFLICT (source, job_id) DO UPDATE SET
                       posted_on = excluded.posted_on, data = excluded.data
                   WHERE jobs.data <> excluded.data""",
                (
                    (job.source, job.job_id, job.posted_on.isoformat(), job.model_dump_json())
                    for job in batch.jobs
                ),
            ).rowcount
            incoming_skills = {normalize(skill.name): skill for skill in batch.verified_skills}
            if len(incoming_skills) != len(batch.verified_skills):
                raise ValueError("Each verified skill may appear only once in an import")
            if incoming_skills:
                effective_skills = {normalize(skill.name): skill for skill in self.read_skills(connection)}
                effective_skills.update(incoming_skills)
                skill_names(list(effective_skills.values()))
            changed["verified_skills"] = connection.executemany(
                """INSERT INTO skills VALUES (?, ?)
                   ON CONFLICT (name_key) DO UPDATE SET data = excluded.data
                   WHERE skills.data <> excluded.data""",
                ((key, skill.model_dump_json()) for key, skill in incoming_skills.items()),
            ).rowcount
            changed["recruiter_search_evidence"] = connection.executemany(
                """INSERT INTO search_evidence VALUES (?, ?, ?, ?)
                   ON CONFLICT (role_key, start, end) DO UPDATE SET data = excluded.data
                   WHERE search_evidence.data <> excluded.data""",
                (
                    (normalize(item.role), item.start.isoformat(), item.end.isoformat(), item.model_dump_json())
                    for item in batch.recruiter_search_evidence
                ),
            ).rowcount
            changed["profile_search_terms"] = connection.executemany(
                """INSERT INTO profile_search_terms VALUES (?, ?, ?)
                   ON CONFLICT (source, observed_on) DO UPDATE SET data = excluded.data
                   WHERE profile_search_terms.data <> excluded.data""",
                (
                    (item.source, item.observed_on.isoformat(), item.model_dump_json())
                    for item in batch.profile_search_terms
                ),
            ).rowcount
        return {"rows_changed": changed}

    def record_change(self, change: ProfileChange) -> dict:
        with self.connect() as connection:
            cursor = connection.execute(
                """INSERT INTO profile_versions (applied_on, skills_text, note) VALUES (?, ?, ?)
                   ON CONFLICT (applied_on, skills_text) DO NOTHING""",
                (change.applied_on.isoformat(), change.skills_text, change.note),
            )
            row = connection.execute(
                "SELECT * FROM profile_versions WHERE applied_on = ? AND skills_text = ?",
                (change.applied_on.isoformat(), change.skills_text),
            ).fetchone()
        return {"created": bool(cursor.rowcount), "version": dict(row)}

    @staticmethod
    def read_versions(connection, as_of: date, limit: int) -> list[dict]:
        rows = connection.execute(
            """SELECT * FROM profile_versions WHERE applied_on <= ?
               ORDER BY applied_on DESC, id DESC LIMIT ?""",
            (as_of.isoformat(), limit),
        )
        return [dict(row) for row in rows]

    @staticmethod
    def read_skills(connection) -> list[VerifiedSkill]:
        rows = connection.execute("SELECT data FROM skills ORDER BY name_key")
        return [VerifiedSkill.model_validate_json(row["data"]) for row in rows]

    @staticmethod
    def read_jobs(connection, start: date, end: date) -> list[Job]:
        rows = connection.execute(
            "SELECT data FROM jobs WHERE posted_on BETWEEN ? AND ? ORDER BY posted_on DESC, source, job_id",
            (start.isoformat(), end.isoformat()),
        )
        return [Job.model_validate_json(row["data"]) for row in rows]

    @staticmethod
    def read_search_evidence(connection, role: str, start: date, end: date) -> RecruiterSearchEvidence | None:
        row = connection.execute(
            "SELECT data FROM search_evidence WHERE role_key = ? AND start = ? AND end = ?",
            (normalize(role), start.isoformat(), end.isoformat()),
        ).fetchone()
        return RecruiterSearchEvidence.model_validate_json(row["data"]) if row else None

    @staticmethod
    def read_profile_search_terms(connection, source: str, as_of: date) -> dict | None:
        row = connection.execute(
            """SELECT data FROM profile_search_terms WHERE source = ? AND observed_on <= ?
               ORDER BY observed_on DESC LIMIT 1""",
            (source, as_of.isoformat()),
        ).fetchone()
        return ProfileSearchTerms.model_validate_json(row["data"]).model_dump(mode="json") if row else None
