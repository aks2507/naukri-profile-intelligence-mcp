from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pydantic import ValidationError

from naukri_intelligence.analytics import performance_report
from naukri_intelligence.models import ImportBatch, ProfileChange
from naukri_intelligence.skills import recommend_skills, select_skills
from naukri_intelligence.store import Store


def observation(metric, start, end, value, **kwargs):
    return {"metric": metric, "start": start, "end": end, "value": value, **kwargs}


class MvpTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(Path(self.temporary.name) / "test.sqlite3")

    def import_data(self, **data):
        return self.store.import_batch(ImportBatch.model_validate(data))

    def test_overlapping_rolling_windows_are_never_summed(self):
        self.import_data(analytics=[
            observation("search_appearances", "2026-11-02", "2026-11-08", 120),
            observation("search_appearances", "2026-11-03", "2026-11-09", 132),
        ])
        report = performance_report(self.store, date(2026, 11, 9), 7, "naukri", None)
        self.assertEqual(report["current"]["metrics"]["search_appearances"]["value"], 132)
        self.assertIsNone(report["previous"]["metrics"]["search_appearances"]["value"])

    def test_daily_windows_fill_total_and_missing_is_not_zero(self):
        start = date(2026, 11, 2)
        self.import_data(analytics=[
            observation("profile_views", start + timedelta(days=i), start + timedelta(days=i), i)
            for i in range(7)
        ] + [
            observation("interviews", start, start + timedelta(days=6), 0),
        ])
        report = performance_report(self.store, start + timedelta(days=6), 7, "naukri", None)
        self.assertEqual(report["current"]["metrics"]["profile_views"]["value"], 21)
        self.assertEqual(report["current"]["metrics"]["interviews"]["value"], 0)
        self.assertIsNone(report["current"]["metrics"]["search_appearances"]["value"])
        self.assertIsNone(report["current"]["profile_view_rate"])

    def test_old_snapshot_does_not_override_newer_capture(self):
        field = "search_appearances"
        self.import_data(analytics=[observation(field, "2026-11-02", "2026-11-08", 41, observed_on="2026-11-10")])
        result = self.import_data(analytics=[observation(field, "2026-11-02", "2026-11-08", 40)])
        self.assertEqual(result["rows_changed"]["analytics"], 0)
        report = performance_report(self.store, date(2026, 11, 8), 7, "naukri", None)
        self.assertEqual(report["current"]["metrics"][field]["value"], 41)

    def test_90_day_dashboard_totals_keep_invites_and_contacts_separate(self):
        start, end = date(2026, 8, 11), date(2026, 11, 8)
        self.import_data(analytics=[
            observation("search_appearances", start, end, 190),
            observation("recruiter_actions", start, end, 12),
            observation("recruiter_invites", start, end, 6),
            observation("profile_bookmarks", start, end, 2),
        ])
        metrics = performance_report(self.store, end, 90, "naukri", None)["current"]["metrics"]
        self.assertEqual(metrics["search_appearances"]["value"], 190)
        self.assertEqual(metrics["recruiter_actions"]["value"], 12)
        self.assertEqual(metrics["recruiter_invites"]["value"], 6)
        self.assertEqual(metrics["profile_bookmarks"]["value"], 2)
        self.assertIsNone(metrics["recruiter_contacts"]["value"])
        self.assertIsNone(metrics["relevant_recruiter_contacts"]["value"])

    def test_bad_alias_rolls_back_entire_batch(self):
        self.import_data(verified_skills=[{"name": "Apache Kafka", "aliases": ["Kafka"], "evidence": "Maintained consumers"}])
        with self.assertRaisesRegex(ValueError, "more than one"):
            self.import_data(
                verified_skills=[{"name": "Kafka", "evidence": "Reviewed code"}],
                analytics=[observation("interviews", "2026-11-02", "2026-11-08", 2)],
            )
        report = performance_report(self.store, date(2026, 11, 8), 7, "naukri", None)
        self.assertIsNone(report["current"]["metrics"]["interviews"]["value"])

    def test_exact_budget_and_mandatory_skills(self):
        mandatory = {"skill": "Java", "score": 5, "mandatory": True}
        exact = {"skill": "a" * 244, "score": 10, "mandatory": False}
        over = {"skill": "b" * 245, "score": 100, "mandatory": False}
        chosen = select_skills([mandatory, exact, over])
        self.assertEqual(chosen, [mandatory, exact])
        self.assertEqual(len(", ".join(item["skill"] for item in chosen)), 250)
        self.assertEqual(select_skills([mandatory, over]), [mandatory])
        with self.assertRaisesRegex(ValueError, "Mandatory skills"):
            select_skills([mandatory, {**over, "mandatory": True}])

    def test_optimizer_excludes_unverified_skills_and_avoids_substring_matches(self):
        self.import_data(
            jobs=[
                {"job_id": "a", "posted_on": "2026-11-07", "role": "Backend", "title": "Backend Engineer",
                 "description": "JavaScript, C++, VLSI and Kafka."},
            ],
            verified_skills=[
                {"name": "Java", "evidence": "Java API in production"},
                {"name": "C++", "evidence": "Maintained tool in C++"},
                {"name": "Apache Kafka", "aliases": ["Kafka"], "evidence": "Built Kafka consumer"},
            ],
            recruiter_search_evidence=[{
                "role": "Backend", "start": "2026-11-02", "end": "2026-11-08",
                "total_searches": 10, "counts": {"Kafka": 0},
            }],
            profile_search_terms=[{"observed_on": "2026-11-08", "counts": {"C++": 17}}],
        )
        result = recommend_skills(self.store, " backend ", date(2026, 11, 8), 7, 1, 0)
        by_skill = {item["skill"]: item for item in result["selected_skills"]}
        self.assertEqual(set(by_skill), {"C++", "Apache Kafka"})
        self.assertEqual(by_skill["Apache Kafka"]["signals"]["recruiter_search_evidence"], 0)
        self.assertIsNone(by_skill["C++"]["signals"]["recruiter_search_evidence"])
        self.assertFalse(result["recommend_change"])

    def test_profile_terms_are_reported_as_of_capture_date_without_market_totals(self):
        snapshot = {"observed_on": "2026-11-08", "counts": {"Python": 8, "Backend Developer": 2}}
        self.assertEqual(self.import_data(profile_search_terms=[snapshot])["rows_changed"]["profile_search_terms"], 1)
        self.assertEqual(self.import_data(profile_search_terms=[snapshot])["rows_changed"]["profile_search_terms"], 0)
        report = performance_report(self.store, date(2026, 11, 8), 7, "naukri", None)
        self.assertEqual(report["latest_profile_search_terms"]["counts"], snapshot["counts"])
        self.assertIsNone(report["current"]["metrics"]["search_appearances"]["value"])
        report = performance_report(self.store, date(2026, 11, 7), 7, "naukri", None)
        self.assertIsNone(report["latest_profile_search_terms"])

    def test_unverified_current_skill_requires_review(self):
        self.import_data(
            jobs=[{"job_id": "one", "posted_on": "2026-11-07", "role": "Backend", "title": "Java Developer",
                   "description": "Java and REST APIs"}],
            verified_skills=[{"name": "Java", "evidence": "Candidate-confirmed Java experience"}],
        )
        self.store.record_change(ProfileChange(applied_on=date(2026, 11, 1), skills_text="Unknown skill"))
        result = recommend_skills(self.store, "Backend", date(2026, 11, 8), 7, 1, 0)
        self.assertEqual(result["status"], "verify_current_skills")
        self.assertEqual(result["current_skills_needing_verification"], ["Unknown skill"])
        self.assertFalse(result["recommend_change"])

    def test_recorded_text_preserved_and_invalid_values_rejected(self):
        text = "  Java, Spring Boot  "
        change = ProfileChange(applied_on=date(2026, 11, 8), skills_text=text)
        self.assertEqual(self.store.record_change(change)["version"]["skills_text"], text)
        self.assertFalse(self.store.record_change(change)["created"])
        with self.assertRaises(ValidationError):
            ProfileChange(applied_on=date(2026, 11, 8), skills_text="a" * 251)
        with self.assertRaises(ValidationError):
            self.import_data(analytics=[observation("interviews", "2026-11-02", "2026-11-08", -1)])


if __name__ == "__main__":
    unittest.main()
