from datetime import date
from typing import Annotated, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SKILLS_LIMIT = 250
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NonNegative = Annotated[int, Field(strict=True, ge=0)]
Score = Annotated[float, Field(ge=0, le=1)]
SkillsText = Annotated[str, Field(max_length=SKILLS_LIMIT)]
ReportDays = Literal[7, 14, 30, 90]
Metric = Literal[
    "search_appearances",
    "profile_views",
    "resume_downloads",
    "contact_details_views",
    "recruiter_actions",
    "interested_recruiters",
    "recruiter_invites",
    "profile_bookmarks",
    "recruiter_contacts",
    "relevant_recruiter_contacts",
    "interviews",
]
METRICS = get_args(Metric)


def normalize(value: str) -> str:
    return " ".join(value.casefold().split())


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReportingPeriod(Input):
    start: date
    end: date

    @model_validator(mode="after")
    def ordered_dates(self) -> Self:
        if self.end < self.start:
            raise ValueError("end must be on or after start")
        return self


class AnalyticsObservation(ReportingPeriod):
    metric: Metric
    value: NonNegative
    source: NonEmpty = "naukri"
    observed_on: date | None = None

    @model_validator(mode="after")
    def valid_capture_date(self) -> Self:
        if self.observed_on is not None and self.observed_on < self.end:
            raise ValueError("observed_on must be on or after the reporting end")
        return self


class Job(Input):
    job_id: NonEmpty
    title: NonEmpty
    role: NonEmpty
    posted_on: date
    description: NonEmpty
    company: NonEmpty | None = None
    source: NonEmpty = "naukri"


class VerifiedSkill(Input):
    name: NonEmpty
    aliases: list[NonEmpty] = Field(default_factory=list)
    evidence: NonEmpty
    experience_relevance: Score = 0.7
    mandatory: bool = False

    @model_validator(mode="after")
    def valid_name(self) -> Self:
        if any(char in self.name for char in (",", "\n", "\r")):
            raise ValueError("skill names must fit a comma-separated list on one line")
        if len(self.name) > SKILLS_LIMIT:
            raise ValueError(f"skill names must fit within {SKILLS_LIMIT} characters")
        return self


class RecruiterSearchEvidence(ReportingPeriod):
    role: NonEmpty
    total_searches: Annotated[int, Field(strict=True, gt=0)]
    counts: dict[NonEmpty, NonNegative]

    @model_validator(mode="after")
    def valid_counts(self) -> Self:
        if any(count > self.total_searches for count in self.counts.values()):
            raise ValueError("each keyword count must be at most total_searches")
        return self


class ProfileSearchTerms(Input):
    observed_on: date
    counts: dict[NonEmpty, NonNegative] = Field(min_length=1)
    source: NonEmpty = "naukri"


class ImportBatch(Input):
    analytics: list[AnalyticsObservation] = Field(default_factory=list)
    jobs: list[Job] = Field(default_factory=list)
    verified_skills: list[VerifiedSkill] = Field(default_factory=list)
    recruiter_search_evidence: list[RecruiterSearchEvidence] = Field(default_factory=list)
    profile_search_terms: list[ProfileSearchTerms] = Field(default_factory=list)

    @model_validator(mode="after")
    def nonempty_batch(self) -> Self:
        if not (self.analytics or self.jobs or self.verified_skills or self.recruiter_search_evidence
                or self.profile_search_terms):
            raise ValueError("include at least one analytics item, job, skill, or search terms row")
        return self


class ProfileChange(Input):
    applied_on: date
    skills_text: SkillsText
    note: NonEmpty | None = None

    @model_validator(mode="after")
    def one_line(self) -> Self:
        if "\n" in self.skills_text or "\r" in self.skills_text:
            raise ValueError("skills_text must be a single line")
        return self
