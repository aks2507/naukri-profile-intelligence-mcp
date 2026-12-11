# Naukri Profile Intelligence MCP

**Choose which skills to highlight on Naukri, fit them into 250 characters, and measure whether your edits attract more relevant recruiters.**

This local Python server gives Cline four tools for bringing together job listings, evidence from your work, and Naukri profile analytics. It produces a skills draft you can review and keeps a dated record of what you actually put on your profile.

[How it works](#how-it-works) · [See the demo](#see-the-demo) · [Download and run](#download-and-run) · [Make it yours](#make-it-yours)

## The problem

A Naukri skills list has room for only **250 characters**. A phrase that gets your profile into searches can still attract recruiters for the wrong roles. And after an edit, rolling dashboard totals make it hard to see whether the change helped.

| Question | What the MCP does | What you get |
| --- | --- | --- |
| Which skills do jobs I would actually take ask for? | Looks for verified skills and their aliases in role-tagged job descriptions. Deduplicates listings before counting them. | Demand evidence for a target role, with the sample size and mentions behind each selected skill. |
| What should fit in my Key Skills field? | Scores verified skills, protects the ones you mark mandatory, and finds the highest-scoring combination that fits the character budget. | A copy-ready draft with its character count, additions, removals, and reasons to review. |
| Did the edit lead to better outreach? | Records the date and exact skills text you applied. Compares equal periods and uses observations whose reporting windows fit. | A before-and-after view of appearances, views, and relevant recruiter contacts when you have those counts. |

## How it works

```mermaid
flowchart LR
    J["Target job listings<br/>Role, date and skills"] --> I["Import and validate"]
    S["Your skill evidence<br/>Projects, aliases and must-keep skills"] --> I
    A["Naukri observations<br/>Dashboard counts and profile search terms"] --> I
    I --> D[("Local SQLite")]
    D --> O["Recommend key skills<br/>Draft within 250 characters"]
    D --> R["Performance report<br/>Compare equal periods"]
    O --> H["You review and apply an edit"]
    H --> V["Record the date and exact text"]
    V --> D
    classDef input fill:#E0F2FE,stroke:#0284C7,color:#0F172A
    classDef store fill:#F3E8FF,stroke:#9333EA,color:#0F172A
    classDef result fill:#DCFCE7,stroke:#16A34A,color:#0F172A
    class J,S,A input
    class D store
    class O,R,H result
```

### From job tags to a skills draft

```mermaid
flowchart TD
    A["Choose a target role and lookback"] --> B{"Enough distinct jobs<br/>and verified skills?"}
    B -->|No| C["Report insufficient data"]
    B -->|Yes| D["Score eligible skills<br/>using the available evidence"]
    D --> E["Reserve space for mandatory skills"]
    E --> F["Fit the highest-scoring combination<br/>including commas and spaces"]
    F --> G["Compare with the recorded profile<br/>Return the draft, reasons and review status"]
    classDef decision fill:#FEF3C7,stroke:#D97706,color:#0F172A
    classDef output fill:#DCFCE7,stroke:#16A34A,color:#0F172A
    class B decision
    class C,G output
```

| Scoring signal | Starting weight | Evidence |
| --- | ---: | --- |
| Market demand | 30% | Share of imported listings mentioning the skill |
| Experience relevance | 25% | Your skill rating backed by a work or project note |
| Target-role relevance | 20% | Share of listings for the selected role mentioning it |
| Recruiter search evidence | 15% | Optional role-level keyword counts with a known total |
| Demand growth | 10% | Change in the skill’s share across comparable posting windows |

The tool rescales the weights when a signal is missing. Naukri's **“Top keywords you appeared for”** panel is account-level evidence, so the performance report displays it with its capture date. Listing mentions estimate demand for the sampled jobs. A saved profile edit and comparable contact counts are how you measure outcomes.

## See the demo

The included [synthetic pilot](examples/pilot-data.json) uses five pieces of information: dated dashboard counts, job listings, verified skills, a starting skills list, and the date of a simulated change.

| Pilot check | Result |
| --- | --- |
| Shortlist for Java backend | 6 distinct target listings after deduplication |
| Skills draft | **249 of 250 characters**, with Java kept as a mandatory skill |
| Import retry | 0 duplicate rows written |
| Relevant contacts | Reads **3 before → 5 after** from the fixture’s reporting windows |

The contact counts are fixtures used to verify the comparison. In real use, track how many invites and direct contacts fit your target role, experience, and location. Compare equal periods around the edit. The report leaves a metric empty when comparable observations are missing.

## Download and run

Use **Python 3.11 or newer** and a local MCP client such as Cline. On GitHub, open **Code** and copy the HTTPS clone URL, or choose **Download ZIP** and extract it. For a Git checkout, substitute the copied URL in the command below.

```bash
git clone "YOUR-COPIED-HTTPS-URL" naukri-profile-intelligence-mcp
cd naukri-profile-intelligence-mcp
```

### Windows PowerShell

Run the setup from the checkout or extracted directory.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m examples.pilot
```

### macOS or Linux

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -e .
./.venv/bin/python -m examples.pilot
```

The pilot runs through the official MCP Python client over stdio and uses a temporary SQLite database.

### Connect it to Cline

In Cline, open **MCP Servers → Configure → Configure MCP Servers**. Add the server under the existing `mcpServers` object. Use absolute paths for the Python executable and SQLite database. On macOS or Linux, use `.venv/bin/python` in place of `.venv/Scripts/python.exe`. [Cline’s MCP setup guide](https://docs.cline.bot/mcp/mcp-overview)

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

### Run a real profile review

1. **Record your baseline.** Enter your current Key Skills text and the date you observed it. The MCP preserves the exact string.
2. **Import evidence.** Use the [sample batch](examples/pilot-data.json) as a model. Bring dated dashboard metrics, recent job descriptions tagged with a consistent role, and skills supported by your work or projects. Import rolling totals with the dates of the full period they cover.
3. **Ask for a draft.** Try “Recommend a Key Skills list for Java backend. Show me the job sample, character count, and reasons for the proposed changes.”
4. **Measure an edit.** Apply your chosen list in Naukri, record the applied text and date, and collect comparable observations on both sides of the edit.

| MCP tool | Use it to |
| --- | --- |
| `import_naukri_data` | Import a batch of jobs, verified skills, metrics, and search terms. You can retry the same import safely. |
| `recommend_key_skills` | Get a role-specific draft, sample size, matched skills, weights used, and review status. |
| `record_profile_change` | Save the exact current or newly applied skills list with its date. |
| `get_performance_report` | Compare 7-, 14-, 30-, or 90-day periods. Pass `compare_change_on` to compare periods around an edit and exclude the edit day. |

## Make it yours

| If you want to change… | Start here |
| --- | --- |
| **Role, location, or experience band** | Filter which listings you import. Give rows in the same cohort a consistent `role` label and use that label in `recommend_key_skills`. |
| **Which skills count as relevant experience** | Set each skill’s `evidence`, `aliases`, `mandatory` flag, and optional `experience_relevance` score from 0 to 1. |
| **How much evidence to require** | Pass `lookback_days`, `minimum_target_jobs`, or `minimum_score_gain` to the recommendation tool. Defaults are 30 days, 3 distinct target jobs, and 5 combined score points. |
| **The scoring mix** | Adjust `WEIGHTS` in [skills.py](naukri_intelligence/skills.py) and rerun the synthetic pilot. |
| **Which dashboard fields to store** | Start with the supported `Metric` values in [models.py](naukri_intelligence/models.py). Keep each observation’s source and date range. |

The full import schema lives in [models.py](naukri_intelligence/models.py). An account-level keyword snapshot uses `profile_search_terms` with an `observed_on` date and a `counts` map such as `{"Python": 12, "Java": 4}`.

The server is designed for one profile per SQLite database. Keep your real inputs and database in the ignored `.naukri-data/` directory. Use short, redacted evidence notes if your MCP client sends tool results to a model provider. This release works from imported data and the user applies any changes in Naukri.

Harish Agarwal’s [Naukri MCP](https://github.com/556HarishAgarwal/naukri-mcp) informed the initial exploration of Naukri integrations.
