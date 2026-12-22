# Agent Session Review

[![Copilot review checks](https://github.com/jj1985/agent-session-review/actions/workflows/test.yml/badge.svg)](https://github.com/jj1985/agent-session-review/actions/workflows/test.yml)

Review retained GitHub Copilot sessions on your own machine. Find requests you have to clarify, errors that recur across projects, and repeated work that might deserve a skill. Every finding points to session and event references you can investigate.

**Copilot is the first supported agent.** The scanner runs offline on Python 3.11+ using only the standard library. The optional Copilot skill adds model-assisted coaching. Neither the scanner nor the skill edits your project instructions.

**Setting up a Windows work PC?** Follow the [uv installation guide](docs/setup-uv.md) to use an approved Python interpreter, run the offline demo and check which sessions are available. The included [VS Code workspace](session-review-uv.code-workspace) adds six tasks that run through uv.

**Ready to generate the full report in Copilot CLI?** Use the [17-step CLI runbook](docs/cli-runbook.md) for PowerShell commands, three copy-ready analysis prompts, checkpoint recovery and checks for all twelve output files.

## Try it with uv

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first. If your employer supplies Python, see the [work-PC setup](docs/setup-uv.md#4-create-a-private-python-environment-once) for the offline interpreter option.

```sh
git clone https://github.com/jj1985/agent-session-review.git
cd agent-session-review
uv python install 3.14
uv venv --offline --managed-python --python 3.14
uv run --offline --no-sync python -m session_review demo
```

Open the printed `report.html` path in your browser. Look for **Errors across sessions** to see how two debugging sessions point to a missing dependency. Filter the evidence table by `missing dependency` to inspect both cases. The demo creates six synthetic conversations in a temporary directory and processes them with the same readers as a real scan. It never opens your Copilot history. If you already have Python 3.11+ on your path, the module also runs directly with `python -m session_review demo`.

![Offline review of artificial Copilot sessions showing evidence, a repeated failed check and a possible corrective experiment](docs/demo.png)

## Review your history

1. **Check discovery.** Run `uv run --offline --no-sync python -m session_review doctor --chronicle`. It counts candidate files without opening transcripts. Zero means no matching files were found in these locations. Other hosts, profiles and cloud work can have separate history.
2. **Run a local review.** Run `uv run --offline --no-sync python -m session_review scan`. With no date filter, the scanner processes every supported record it can read under the default roots. Add `--chronicle` to include closed Copilot SQLite indexes. To narrow the sources, pass one or more `--input PATH` arguments.
3. **Check the evidence.** Expand a finding in the HTML report and copy its session alias. Run `uv run --offline --no-sync python -m session_review trace ID` for a numbered timeline. Replace `ID` with the alias and repeat the original input and Chronicle options. For an authorized text review, substitute `transcript` for `trace`. This displays the actual messages in the terminal. Use `locate` for the private source path. Demo sources expire when the demo exits.
4. **Try one change.** Compare a flagged case against a similar success. If you already supplied a constraint, strengthen the agent's check. If a requirement was missing, try adding a single sentence. Compare the next five similar tasks before making the change permanent.

**VS Code shortcut**  Open the [uv workspace](session-review-uv.code-workspace) and run **Tasks: Run Task** from the Command Palette. Choose a **UV review** task for the demo, discovery, a full local scan or one exported chat. Viewing message text is a separate action.

## Ask Copilot to coach you

For a full retrospective, start with [Review the transcripts](docs/agent-review.md#review-the-transcripts) in your approved work environment. The agent can compare actual requests and replies, check supporting tool records and track which sessions it read. The [three-pass guide](docs/agent-review.md) includes prompts for a GPT-5.6 Sol assessment, a Claude Opus 5.5 audit and a reconciled roadmap.

Open this checkout in GitHub Copilot CLI or VS Code. The [project skill](.github/skills/session-review/SKILL.md) is available here without a global install. From a terminal in this directory, run `copilot skill list` and look for `session-review` under **Project skills**. In an existing CLI chat, use `/skills reload` and `/skills get session-review`. Try the demo first.

```text
/session-review Run the synthetic demo and explain one pattern on each side.
```

For coaching from summaries alone, review the local report first and attach the summary you approve.

```text
/session-review Review this attached review.md. Show one request I could
improve and one problem Copilot should handle itself. Cite the evidence,
a possible counterexample and one experiment. Propose changes only.
```

Copilot may send material it reads to the selected model. For fully local analysis use the Python commands without invoking chat. See [Copilot setup and Chronicle commands](docs/copilot.md) for native coaching, VS Code exports, cloud-task inventory and optional checks with AI Engineer Coach or CASS.

## What history counts?

| Source | Behavior |
| --- | --- |
| Copilot CLI, app and editor agent host | Read `events.jsonl` from current and legacy session stores. Format alone cannot identify the original app. |
| VS Code Stable, Insiders and Server | Read chat JSON, replay supported JSONL mutations, and check known extension transcript folders. Provide standalone JSON exports by filename. |
| Chronicle | Opt in with `--chronicle`. Use partial turn summaries as a fallback. A nonempty journal causes the reader to skip that database and flag it. |
| GitHub cloud | The scanner accepts a [task snapshot](docs/copilot.md#optional-cloud-inventory) with `--cloud-list PATH` for counts. An authorized agent can separately retrieve available work logs using read-only GitHub tools. |
| Other machines or WSL | Run there or pass explicit private copies via `--input`. Deleted, unrecorded and inaccessible work stays unknown. |

## Reports and privacy

Reports land in a new directory under `~/.session-review/reports/`. Override it with `--output NEW_DIRECTORY` outside a Git worktree. Existing directories are never overwritten.

| File | Use |
| --- | --- |
| `report.html` | Offline, searchable dashboard with evidence references, coaching, workflows, trends and coverage. |
| `review.md` | Compact report for manual review or optional Copilot coaching. |
| `summary.json` | Complete set of detected signals, aliases and monthly counts, suitable for comparison. |

Scanner reports exclude raw messages, tool arguments, original IDs, repository names and paths. **Keep them private.** Dates, patterns and stable aliases may still identify your work. The `locate` command deliberately prints a private path. The separate [transcript command](docs/method.md#reading-conversation-text) prints sensitive message text to the terminal for the session aliases you supply. Do not upload logs or reports to a repository or issue.

## Compare two periods

PowerShell example for two adjacent months on the same machine. Both folders must be new.

```powershell
$base = Join-Path $HOME '.session-review/baseline'
$trial = Join-Path $HOME '.session-review/trial'
uv run --offline --no-sync python -m session_review scan --since 2026-10-01 --until 2026-10-31 --output $base
uv run --offline --no-sync python -m session_review scan --since 2026-11-01 --until 2026-11-30 --previous "$base/summary.json" --output $trial
```

Dates are inclusive UTC session start dates. An undated session appears only without a date filter. Confirm the periods, tasks and sources are comparable. The tool does not claim a causal improvement.

[How it works and known limits](docs/method.md) covers detection rules, normalization and exit codes. Use `uv run --offline --no-sync python -m session_review --help` to list commands. Add `--help` after any command for its options.

## Development

```sh
uv run --offline --no-sync python -m unittest discover -v
uv run --offline --no-sync python -m session_review demo
```

GitHub Actions runs those checks on Windows and Linux with Python 3.11 and 3.14. All test data is synthetic. To add a reader, normalize its records into `Session` and `Turn`, wire it into discovery and add fixtures for corruption, duplicate exports, tool outcomes and privacy.
