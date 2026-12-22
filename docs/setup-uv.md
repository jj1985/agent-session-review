# Agent Session Review on a Windows work PC

This guide covers [Agent Session Review](../README.md) v0.1.0. Run the commands in PowerShell on your work PC under the Windows account that uses Copilot. The scanner reads retained files on that machine. Signing in elsewhere does not give the scanner access to this PC.

## 1. Check what you need

| Component | When you need it |
| --- | --- |
| PowerShell, uv, an approved Python 3.11+ interpreter, project files | Required for the steps below. Python 3.14 is the tested choice. |
| Python standard library, including `sqlite3` | Included with the regular CPython distribution. Even without Chronicle the reader imports this module. |
| A browser that can open local HTML | For the searchable dashboard. Markdown and JSON are also produced. |
| Git | For cloning and updating from GitHub. Skip if using an approved source ZIP. |
| VS Code with GitHub Copilot access, or Copilot CLI | Optional for model-assisted feedback. Existing files and exported chats can be reviewed without signing in. |
| GitHub CLI (`gh`) | Optional for a separate cloud task inventory. Local scanning never calls it. |

The [project manifest](../pyproject.toml) declares zero third-party runtime dependencies. No requirements file, package installation, separate SQLite service, Node.js, Docker, API key, MCP server, CASS, or AI Engineer Coach is needed. The package build backend uses `setuptools>=68` only if you choose to install the package. The recommended source workflow skips that build.

**Choose the scope of your review.** Local scans leave the reports on your machine. A work agent can retrieve the original conversations and supporting evidence when authorized. Text shown to the agent can be processed by its model and retained in the chat or terminal history. Keep transcripts, exports and reports in approved private storage outside Git and personal sync folders. Scanner reports omit raw prompts and commands but contain dates and stable aliases. The scanner does not encrypt them. For local-only processing, use PowerShell without Copilot Chat.

## 2. Install or verify the tools

Start in a normal PowerShell window, outside any other active Python environment. Check what is present.

```powershell
Get-Command uv, git, winget -ErrorAction SilentlyContinue
```

Use your company software portal or IT distribution when required. If WinGet is approved, run only the lines you need. Git is optional for a ZIP.

```powershell
winget install --id astral-sh.uv --exact --source winget
winget install --id Git.Git --exact --source winget
```

Reopen PowerShell to pick up PATH changes. Check [Astral's installation guide](https://docs.astral.sh/uv/getting-started/installation/) or [Git for Windows](https://git-scm.com/install/windows) if a command is unavailable.

```powershell
uv --version
uv python list --only-installed
git --version
```

Skip the Git check when using an archive. If Python downloads are permitted and the approved version is missing, install it with uv. Skip this step when using an IT-supplied interpreter.

```powershell
uv python install 3.14
uv python find --managed-python 3.14
```

If the computer has restricted network access, have IT provide uv, CPython 3.11 or newer with SQLite support, and an approved copy of the source. The remaining local review steps can run with no downloads. Never copy another machine's virtual environment. See [uv-managed interpreters](https://docs.astral.sh/uv/concepts/python-versions/).

## 3. Get the reviewer

Use **one** of these routes. The example directory is under your user profile. Adjust it to your approved development location.

**Git route** — clone the public source or your organization's approved mirror.

```powershell
git clone https://github.com/jj1985/agent-session-review.git "$HOME\src\agent-session-review"
Set-Location -LiteralPath "$HOME\src\agent-session-review"
```

**ZIP route** — download the [GitHub source archive](https://github.com/jj1985/agent-session-review/archive/refs/heads/main.zip) if permitted, or use an approved internal copy. Extract it first, open the folder containing `pyproject.toml`, then right-click in that folder and select **Open in Terminal**. Ensure you are in PowerShell.

**Existing checkout** — change to its root directory. If the checkout is on `main` and has no local changes, run `git pull --ff-only` to get the guide and workspace.

For any route, confirm that these files are present.

```powershell
Get-Item .\pyproject.toml, .\session_review\__main__.py, .\.github\skills\session-review\SKILL.md, .\session-review-uv.code-workspace
```

## 4. Create a private Python environment once

From the directory containing `pyproject.toml`, choose **one** of the commands below. If this checkout already has a working `.venv`, verify it first. Avoid overwriting an existing environment.

For Python 3.14 installed by uv, run

```powershell
uv venv --offline --managed-python --python 3.14
```

For an existing company-managed Python, use its full path. Replace the example with the path shown by `uv python list --only-installed`.

```powershell
uv venv --offline --python "C:\ApprovedTools\Python314\python.exe"
```

The new environment is `.venv` in this checkout. You can leave it unactivated. Use `uv run --offline --no-sync` for each command below. [Offline mode](https://docs.astral.sh/uv/reference/cli/#uv-run--offline) stops uv from fetching packages, and [skipping sync](https://docs.astral.sh/uv/concepts/projects/sync/) avoids the project build. Run from the source root because this workflow uses the module directly. You can keep PowerShell's execution policy unchanged.

## 5. Verify before touching any work history

```powershell
uv run --offline --no-sync python -c "import sys, sqlite3, session_review; print(sys.executable, sys.version, sqlite3.sqlite_version, session_review.__version__)"
uv run --offline --no-sync python -m unittest discover -q
uv run --offline --no-sync python -m session_review demo
```

For the tested version, look for the checkout's `.venv\Scripts\python.exe`, Python 3.11+, a SQLite version, reviewer version `0.1.0`, a passing test suite with **OK**, and **6 sessions, 0 partial, 0 input issues**. The demo runs on artificial data. Open the printed `report.html` path locally. Search the evidence table for `missing dependency` to see two matching sessions. The demo's temporary source records disappear after the run.

## 6. Inspect what is available before scanning

```powershell
uv run --offline --no-sync python -m session_review doctor --chronicle
```

This counts candidate files without opening conversations. It may return exit code 1 when no files are found. It does not determine whether a database can be read.

| History | Where to look on Windows |
| --- | --- |
| Copilot CLI and app | `$HOME\.copilot\session-state\<id>\events.jsonl`, legacy `history-session-state`, or the configured `COPILOT_HOME`. |
| VS Code | `$env:APPDATA\Code\User\workspaceStorage\<workspace>\chatSessions` and known global or extension stores. Insiders uses `Code - Insiders`. |
| Chronicle | `$HOME\.copilot\session-store.db` or the equivalent under `COPILOT_HOME`. The database contains partial information. |
| WSL, remote SSH, a container or another computer | Run the review where the records reside, or use a permitted private export on the same work system. |
| Cloud-only tasks | The offline scanner accepts a [cloud inventory](copilot.md#optional-cloud-inventory) of task IDs. The optional [work agent prompt](agent-review.md#review-the-transcripts) can separately retrieve accessible cloud logs. |

**If discovery finds zero files**, open a known work conversation in VS Code. Press **Ctrl+Shift+P**, run [Chat: Export Chat...](https://code.visualstudio.com/docs/agents/run/sessions/session-history#export-a-chat-session-as-a-json-file), and save the JSON to a private location. For CLI, select the original `events.jsonl` file. Use an explicit file path in the next step. Installing a new client does not restore missing history. No reindex, session sharing or sync change is needed.

## 7. Review history and inspect the result

Choose the scope you want. The first command reads supported retained local history across projects for this profile. No date filter means all ages. Use a narrow input if only one project or chat may be reviewed.

**All supported local logs**

```powershell
uv run --offline --no-sync python -m session_review scan
```

**Local logs plus Chronicle** — close Copilot clients first and use an independent PowerShell window. Run this command instead of the plain scan. The scanner merges duplicate session IDs and skips databases with pending journal data. Never remove a journal to force a scan.

```powershell
uv run --offline --no-sync python -m session_review scan --chronicle
```

**One file or selected folders** — enter the absolute path without surrounding quotes at the prompt. Specify a standalone exported chat by filename. A directory scan looks only for supported layouts.

```powershell
$source = Read-Host 'Absolute path to a private chat export or session folder'
uv run --offline --no-sync python -m session_review doctor --input "$source"
uv run --offline --no-sync python -m session_review scan --input "$source"
```

Repeat `--input PATH` for additional sources. Explicit inputs replace automatic discovery. They are useful for restricting the scope to an approved dataset.

**Select where reports are saved.** Each scan creates a new timestamped directory under `$HOME\.session-review\reports\` by default. To choose a private location and open the result automatically, use this example in place of the plain scan. Adjust the parent folder if needed.

```powershell
$out = Join-Path $env:LOCALAPPDATA ("SessionReview\reports\" + [guid]::NewGuid())
uv run --offline --no-sync python -m session_review scan --output "$out"
if (Test-Path -LiteralPath "$out\report.html") {
    Start-Process -FilePath "$out\report.html"
}
```

Use a new directory outside Git. The scanner refuses existing directories and Git worktrees.

- **report.html** is the interactive dashboard. Start with Coverage, then inspect common errors, findings, repeated workflows and session evidence.
- **review.md** is a shorter summary for your own review and optional approved coaching.
- **summary.json** contains machine-readable metrics, session aliases, event references and monthly counts.

A signal is a lead to investigate. English wording and recorded tool results cannot establish the user's intent or the cause of a failure. Check one matching session and a similar successful one. See [method and limitations](method.md).

## 8. Verify an example and compare periods

Use a real session alias starting with `s-` from your report. Repeat the source options from the scan, including `--chronicle` or `--input` if used.

```powershell
$ref = Read-Host 'Session ID from the report'
uv run --offline --no-sync python -m session_review trace "$ref"
uv run --offline --no-sync python -m session_review locate "$ref"
```

Trace shows normalized actions, outcomes and event numbers. Locate prints a private path. Keep that terminal output out of shared tickets and screenshots.

To check what was actually asked and answered, use the same alias with `transcript`. The example displays the first 25 events, including sensitive message text, in the terminal. Append the same source options as the scan. For example, add `--chronicle` for a database-only record.

```powershell
uv run --offline --no-sync python -m session_review transcript "$ref" --from-event 1 --to-event 25
```

Omit the event limits to read the whole recovered exchange. See [event ranges and coverage](method.md#reading-conversation-text) for the meaning of `end`, `partial` and `total_events`. The scanner files stay unchanged.

Try one change, such as including a missing acceptance test in a request or having the agent verify the test command before it retries. Compare similar tasks with the same source coverage. Replace these example dates with periods that have real history. Dates are inclusive UTC session start dates. Undated sessions are omitted when a date filter is present.

```powershell
$periods = Join-Path $env:LOCALAPPDATA ("SessionReview\periods\" + [guid]::NewGuid())
uv run --offline --no-sync python -m session_review scan --since 2026-10-01 --until 2026-10-31 --output "$periods\baseline"
uv run --offline --no-sync python -m session_review scan --since 2026-11-01 --until 2026-11-30 --previous "$periods\baseline\summary.json" --output "$periods\trial"
```

Open the trial dashboard to compare course corrections, repeated failures and successful checks. Check the number of relevant sessions behind each rate.

## 9. Optional VS Code tasks

If VS Code is approved, use your software portal or `winget install --id Microsoft.VisualStudioCode --exact --source winget`. The scanner and task runner need no Python extension.

After step 4, open the included [uv workspace](../session-review-uv.code-workspace) via **File → Open Workspace from File** or run this command from the project root.

```powershell
code .\session-review-uv.code-workspace
```

Review the source before granting workspace trust. Press **Ctrl+Shift+P**, select **Tasks: Run Task** and choose a task starting with **UV review**. The six choices cover tests, demo, discovery, local scan, local scan with Chronicle, and one export. For Chronicle, use a separate terminal outside VS Code if the database is busy.

If you open the folder directly, use **Terminal → New Terminal** to run the uv commands. The folder's **Session review** tasks invoke plain Python and can select a different interpreter.

## 10. Optional Copilot coaching

**Using Copilot CLI?** The [17-step CLI runbook](cli-runbook.md) takes you from a fresh baseline to twelve verified files. It uses its own timestamped folder. If you already completed setup, check your checkout and environment, then start with [authentication and skill discovery](cli-runbook.md#3-confirm-authentication-and-skill-discovery).

For a comprehensive report, configure your client below and use the [authorized transcript prompt](agent-review.md#review-the-transcripts). It lets the agent retrieve the original exchanges, check disputed findings and track which sessions it actually read. You can reuse the scan from step 7. For a mix of personal and work records, specify the work sources or aliases in your prompt.

The [project skill](../.github/skills/session-review/SKILL.md) is local to this checkout and requires manual invocation. No global skill, agent hook, third-party plugin or instruction file in a work repository is needed. Use your organization's approved work account and model. The Python scanner runs locally. Any material you give Copilot can be processed by the selected model. The uv offline switch applies to uv alone. See [GitHub session data](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/session-data).

**VS Code** — [sign in to Copilot](https://code.visualstudio.com/docs/setup/copilot), open this reviewer checkout, start a new chat and type `/session-review`. If it is missing, check **Chat: Open Customizations → Skills** and the workspace trust state. See [VS Code skills](https://code.visualstudio.com/docs/agent-customization/agent-skills).

**Copilot CLI** — this is separate from the GitHub CLI (`gh`). If you prefer the CLI and it is approved, use the software portal or the [official Windows installation](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli).

```powershell
winget install --id GitHub.Copilot --exact --source winget
```

Reopen PowerShell in the reviewer directory. Launching through uv puts the local Python environment on the process path.

```powershell
copilot --version
uv run --no-sync copilot skill list
uv run --no-sync copilot
```

Look for `session-review` under Project skills. In the CLI chat use `/login` when prompted, then `/skills reload` and `/skills get session-review` if needed. See [GitHub's skill instructions](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills).

First try the synthetic prompt in either client.

```text
/session-review Run only the synthetic demo. Use uv run --offline --no-sync python -m session_review demo. Explain one request improvement and one Copilot improvement. Do not read my history or edit files.
```

For a shorter review based on summaries alone, attach the approved portion of `review.md` to the work chat and ask for recommendations.

```text
/session-review Use only the attached summary. Do not scan, open transcripts or change files. Identify one recurring issue with my requests and one agent-side issue. Cite the evidence and a possible counterexample. Give me one prompt rewrite, one proposed Copilot check and a way to measure each on the next five comparable tasks.
```

## 11. Troubleshooting and updates

| Symptom | What to do |
| --- | --- |
| WinGet, GitHub, or Python downloads blocked | Obtain approved tools and source through IT. Leave the organization's proxy, certificate and security controls intact. |
| Wrong Python or missing `sqlite3` | Run the version check in step 5. Confirm the interpreter is in the local `.venv`. Use an approved full CPython distribution. |
| `No module named session_review` | Change to the folder containing both `pyproject.toml` and `session_review\`, then repeat step 5. Check that the archive is extracted. |
| `session-review` command missing | This source workflow uses `uv run --offline --no-sync python -m session_review`. It does not install a console script. |
| uv attempts to build or fetch setuptools | Use both `--offline` and `--no-sync` before `python`. Plain `uv run` can automatically sync the project. |
| `doctor` or a VS Code task exits 1 | Check the printed counts. Missing sources, zero included sessions, lookup failure, or a strict scan with partial data can return 1. Use a known export to test discovery. |
| Invalid output or exit 2 | Correct the arguments, dates or comparison file. Use a fresh writable output directory outside Git. |
| Few results | Check the work account, machine, profile and time range. A cloud session, purged record or unrecorded task cannot be recovered from a local scan. |
| `transcript` command missing | Update your checkout or extract the latest archive. Verify with `uv run --offline --no-sync python -m session_review transcript --help`. |
| Missing transcript or incomplete response | Use a real `s-` alias, repeat the scan's source options and check for changed files. Ask for smaller event ranges if output was truncated. A Chronicle row can only supply partial text. |
| CLI launcher says Copilot CLI is missing | Use VS Code chat directly or install the standalone CLI if permitted. `gh` alone is insufficient for this path. |

For updates, use an approved newer archive in a fresh directory or, on a clean Git checkout tracking the main branch, run `git pull --ff-only`. Recheck `pyproject.toml` for new dependencies and repeat the tests and synthetic demo. Follow workplace retention policy for local reports and exports.
