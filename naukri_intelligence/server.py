import argparse
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .analytics import performance_report
from .models import ImportBatch, NonEmpty, ProfileChange, ReportDays
from .skills import recommend_skills
from .store import Store


def make_server(store: Store) -> FastMCP:
    server = FastMCP(
        "naukri-profile-intelligence",
        instructions=(
            "Analyze locally imported Naukri data. Recommend profile changes for human review. "
            "Record a version only after the user confirms the exact skills text they applied."
        ),
    )

    @server.tool(structured_output=True)
    def import_naukri_data(batch: ImportBatch) -> dict[str, Any]:
        """Import analytics, jobs, verified skills, profile search terms, or role-level recruiter evidence."""
        return store.import_batch(batch)

    @server.tool(structured_output=True)
    def get_performance_report(
        days: ReportDays = 7,
        as_of: date | None = None,
        source: NonEmpty = "naukri",
        compare_change_on: date | None = None,
    ) -> dict[str, Any]:
        """Compare equal reporting windows. For a profile edit, exclude the day of the change."""
        return performance_report(store, as_of or date.today(), days, source, compare_change_on)

    @server.tool(structured_output=True)
    def recommend_key_skills(
        role: NonEmpty,
        as_of: date | None = None,
        lookback_days: Annotated[int, Field(ge=1, le=90)] = 30,
        minimum_target_jobs: Annotated[int, Field(ge=1)] = 3,
        minimum_score_gain: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 5.0,
    ) -> dict[str, Any]:
        """Recommend a verified skills string for a target role within Naukri's 250-character limit."""
        return recommend_skills(
            store, role, as_of or date.today(), lookback_days, minimum_target_jobs, minimum_score_gain
        )

    @server.tool(structured_output=True)
    def record_profile_change(change: ProfileChange) -> dict[str, Any]:
        """Record the exact skills text already applied, or the current text as a baseline."""
        return store.record_change(change)

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Naukri Profile Intelligence MCP over stdio.")
    parser.add_argument("--db", type=Path, required=True, help="Path to the local SQLite database.")
    args = parser.parse_args()
    make_server(Store(args.db)).run(transport="stdio")


if __name__ == "__main__":
    main()
