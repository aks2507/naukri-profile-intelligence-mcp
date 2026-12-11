"""Run a synthetic pilot through an actual MCP stdio client and server."""

import asyncio
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def call(session, tool_name, arguments):
    result = await session.call_tool(tool_name, arguments)
    if result.isError:
        raise RuntimeError(f"{tool_name} failed: {result.content}")
    assert isinstance(result.structuredContent, dict)
    return result.structuredContent


async def run_pilot():
    fixture = json.loads(Path(__file__).with_name("pilot-data.json").read_text(encoding="utf-8"))
    with TemporaryDirectory(prefix="naukri-mcp-pilot-") as directory:
        command = StdioServerParameters(
            command=sys.executable,
            args=["-m", "naukri_intelligence.server", "--db", str(Path(directory) / "pilot.sqlite3")],
            cwd=directory,
        )
        async with stdio_client(command) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = sorted(tool.name for tool in (await session.list_tools()).tools)
                assert tools == [
                    "get_performance_report", "import_naukri_data", "recommend_key_skills", "record_profile_change",
                ]
                imported = await call(session, "import_naukri_data", {"batch": fixture})
                retry = await call(session, "import_naukri_data", {"batch": fixture})
                assert all(value == 0 for value in retry["rows_changed"].values())
                await call(session, "record_profile_change", {"change": {
                    "applied_on": "2026-11-15", "skills_text": "Java, Python, REST APIs", "note": "Synthetic baseline",
                }})
                recommendation = await call(session, "recommend_key_skills", {
                    "role": "Java backend", "as_of": "2026-11-22",
                })
                proposed = recommendation["proposed_skills_text"]
                assert recommendation["recommend_change"]
                assert recommendation["sample"]["target_jobs"] == 6
                assert recommendation["characters_used"] == len(proposed) <= 250
                assert len(", ".join(skill["name"] for skill in fixture["verified_skills"])) > 250
                assert len(recommendation["selected_skills"]) < len(fixture["verified_skills"])
                assert "Java" in proposed.split(", ") and "VLSI" not in proposed
                change = {"change": {
                    "applied_on": "2026-11-23", "skills_text": proposed, "note": "Synthetic pilot profile version",
                }}
                recorded = await call(session, "record_profile_change", change)
                same_version = await call(session, "record_profile_change", change)
                assert recorded["created"] and not same_version["created"]
                assert recorded["version"]["id"] == same_version["version"]["id"]

                report = await call(session, "get_performance_report", {
                    "days": 7, "as_of": "2026-11-30", "compare_change_on": "2026-11-23",
                })
                assert report["previous"]["relevant_contacts_per_week"] == 3
                assert report["current"]["relevant_contacts_per_week"] == 5
                assert report["current"]["metrics"]["search_appearances"]["value"] == 146
                assert report["previous"]["metrics"]["interviews"]["value"] == 0
                assert report["current"]["metrics"]["resume_downloads"]["value"] is None
                assert [row["skills_text"] for row in report["profile_versions"]] == [proposed, "Java, Python, REST APIs"]

    print(json.dumps({
        "pilot": "Synthetic data only",
        "tools": tools,
        "imported": imported["rows_changed"],
        "retry": retry["rows_changed"],
        "distinct_target_jobs": recommendation["sample"]["target_jobs"],
        "proposed_skills_text": proposed,
        "characters_used": recommendation["characters_used"],
        "score_gain": recommendation["score_gain"],
        "search_appearances": [
            report["previous"]["metrics"]["search_appearances"]["value"],
            report["current"]["metrics"]["search_appearances"]["value"],
        ],
        "weekly_relevant_recruiter_contacts": [3, 5],
        "profile_versions": len(report["profile_versions"]),
    }, indent=2))


if __name__ == "__main__":
    asyncio.run(run_pilot())
