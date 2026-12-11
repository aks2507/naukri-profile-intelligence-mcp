# Naukri Profile Intelligence MCP

This local MCP server analyzes imported visibility data and recommends a verified skills string within Naukri’s 250-character limit. It keeps the exact text of each recorded profile version in SQLite. This release uses imports and leaves edits on Naukri to the user.

## Run on Windows

Run these commands from the repository root with Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m examples.pilot
```

The pilot creates a temporary database and uses the official MCP Python client over stdio. It imports [synthetic data](examples/pilot-data.json), recommends a skills string, records the simulated change, and checks both reporting windows.

## Connect it to Cline

Add this entry to Cline’s MCP settings with absolute paths for your checkout and database.

```json
{
  "mcpServers": {
    "naukri-profile-intelligence": {
      "command": "C:/path/to/naukri-profile-intelligence-mcp/.venv/Scripts/python.exe",
      "args": [
        "-m", "naukri_intelligence.server",
        "--db", "C:/path/to/naukri-profile-intelligence-mcp/.naukri-data/profile.sqlite3"
      ],
      "autoApprove": []
    }
  }
}
```

## Tools

| Tool | Purpose |
| --- | --- |
| `import_naukri_data` | Accepts a structured `batch` of dated metrics, job descriptions, verified skills, account-level profile search terms, and optional role-level recruiter search evidence. Imports commit together and can be retried. |
| `get_performance_report` | Compares two 7-, 14-, 30-, or 90-day windows. Set `compare_change_on` to compare windows around an edit and leave out the edit date. |
| `recommend_key_skills` | Recommends a skills string by target role, gives the character count, and describes which signals contributed to each selected skill. |
| `record_profile_change` | Records the current baseline or a skills string you applied. Reports include recent versions and their exact saved text. |

## Real pilot intake

1. Supply your current Naukri skills text verbatim, plus your target roles. Include which skills you want to keep and a short evidence note per verified skill. A redacted résumé excerpt or a list of projects and responsibilities works.
2. Supply dashboard counts with their exact date range. Search appearances and profile views are enough to start. Add dated recruiter-contact totals, relevant-contact counts, and interviews where you have them. Screenshots with personal details removed or pasted counts are fine.
3. Specify your job filters for title, location, experience, and remote work so the pilot can use relevant public postings. Share job links if you already have a shortlist. A sample of 10–20 distinct postings gives the pilot more evidence.

Start by recording your baseline. Import the counts and jobs with the sample JSON structure, then ask Cline to recommend skills for one of your target roles. Review the candidate string before editing Naukri. Once you record a change, use two equal reporting windows with enough data to compare outcomes.

## How the pilot scores and reports

- The starting weights are 30% market demand across imported jobs, 25% experience relevance, 20% target-role relevance, 15% recruiter search evidence, and 10% demand growth. Experience relevance defaults to 0.7 on a 0–1 scale when omitted. The tool redistributes weight across available signals and returns the weights used. Job-description frequency is a demand proxy. Recruiter counts are optional and apply only to the exact role and reporting dates supplied.
- Import the account-level counts from Naukri’s “Top keywords you appeared for” panel as `profile_search_terms` with an observation date and a mapping of displayed terms to counts. Performance reports display the latest snapshot by source and date. The ranking tool requires role-level recruiter evidence with a known denominator.
- The optimizer retains mandatory verified skills and counts the displayed comma-space separators. An unverified skill in the current profile triggers review. The minimum sample and score gain can be adjusted when calling the tool.
- Analytics reports sum observations only when they cover the entire period without gaps or overlap. They prefer a source observation for the exact period when one exists. Missing or incompatible coverage produces a null result. A zero count stays zero.
- The database is designed for a single candidate. The server sends recommendations and aggregate data to its MCP client. Keep profile evidence concise and redact contact information before importing. No account credentials are needed for this release.

Harish Agarwal’s [Naukri MCP](https://github.com/556HarishAgarwal/naukri-mcp) was the reference for possible live reads. Live account access and scheduled collection are future integrations.
