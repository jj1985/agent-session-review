# Review GitHub Copilot sessions

For the complete terminal workflow, see the [Copilot CLI commands and prompts](cli-runbook.md). Use the source checks below to investigate missing history or to narrow a review.

For a work-agent review, open the reviewer and use the [transcript review prompt](agent-review.md#review-the-transcripts). It includes an optional paragraph for cloud logs. To run a local scan yourself, follow the [uv setup steps](setup-uv.md) and run `uv run --offline --no-sync python -m session_review scan`. The scanner needs no network access, GitHub sign-in, session sync, reindexing or third-party extension. Keep exports and reports outside your repository. A transcript can contain code, credentials, private prompts and tool output.

## Check coverage first

| Source | How to check it |
| --- | --- |
| Copilot CLI and desktop app | Compare a known older session with the files under `~/.copilot/session-state/<id>/events.jsonl`. Check [COPILOT_HOME](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference) if your profile lives elsewhere. The [app shares history with CLI](https://docs.github.com/en/copilot/how-tos/github-copilot-app/agent-sessions). |
| Chronicle | Close the clients to let pending writes finish. Add `--chronicle` to scan and lookup commands to include `session-store.db`. The scanner skips a database with pending journal data. The database holds a subset and can retain rows after someone manually removes transcript files. Treat database-only results as partial. |
| VS Code | Check one chat per profile or machine. In an open conversation, run **Chat: Export Chat...** in the Command Palette to save a [standalone JSON file](https://code.visualstudio.com/docs/agents/run/sessions/session-history#export-a-chat-session-as-a-json-file). Newer [agent-host sessions can also produce CLI-style event logs](https://github.com/microsoft/vscode/issues/344920). A file format alone cannot identify the editor used. |
| Other computers, WSL, SSH or backups | Run the scanner where the history lives, or point `--input` at a private copy. Record unexamined sources as unknown. Overlapping exports can cover the same work. |

To check just one exported conversation, replace the path below. Explicit inputs restrict the local search. Specify standalone exports by filename. Directory scans look for recognized session filenames and folders.

```sh
uv run --offline --no-sync python -m session_review scan --input "/path/to/exported-chat.json"
```

For CLI, use the original event file. [CLI sharing commands](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/chronicle) produce Markdown, HTML or a shared link. A shared copy lacks the structured events the scanner expects.

**Retention and sync.** Archiving hides a session from active lists while preserving it. Deleted or never-recorded history can leave gaps. [GitHub's storage guide](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/session-data) describes default CLI and app sync, subject to account and organization settings. CLI `/chronicle reindex` can sync data. [VS Code sync](https://code.visualstudio.com/docs/agents/run/sessions/session-history#what-syncs-for-local-copilot-sessions) defaults off and covers eligible new main chats. Turning it on does not backfill old chats. Turning off sync leaves previously uploaded data in place.

## Optional cloud inventory

With an authenticated [GitHub CLI](https://cli.github.com/manual/gh_agent-task_list), this Windows PowerShell example explicitly contacts GitHub and saves task metadata outside the checkout. Keep the file private because it contains repository identifiers. The last command adds the snapshot to local coverage.

```powershell
$snapshot = Join-Path $env:LOCALAPPDATA ("copilot-tasks-" + [guid]::NewGuid() + ".json")
$tasks = gh agent-task list --limit 200 --json id,createdAt,state,repository
if ($LASTEXITCODE -ne 0) { throw "GitHub task listing failed" }
$tasks | Set-Content -LiteralPath $snapshot -Encoding utf8
uv run --offline --no-sync python -m session_review scan --cloud-list $snapshot
```

The preview command defaults to 30 tasks. If you reach the requested limit, increase it and check again. These are inventory rows only. The scanner cannot infer failures, prompts or outcomes from them. Inspect an individual log separately with [`gh agent-task view --repo OWNER/REPO 123 --log`](https://cli.github.com/manual/gh_agent-task_view), replacing the example pull request number. For broader discovery, [GitHub's Agents tab](https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/manage-and-track-agents#query-past-sessions) can query eligible synced sessions you started.

When authorized to read cloud session logs, use the work account and a session ID for an individual task. The following command displays the available log in the terminal. Keep it within your approved work environment. If a session is unavailable, record the gap. Count overlapping local and cloud work once.

```powershell
$taskId = Read-Host 'GitHub agent task session ID'
gh agent-task view "$taskId" --log
```

The displayed log is separate evidence for the agent. Do not feed this rendered text to the local JSONL reader. The [GitHub CLI reference](https://cli.github.com/manual/gh_agent-task_view) lists the supported identifiers.

## Verify one finding

Pick a repeated issue and a similar success. Check the original request, the first questionable action and the actual verification result. If the user already specified the right test command, improve the agent's check. If scope was genuinely ambiguous, try a narrower request. Compare one change at a time on the next similar task.

Copy a local `s-` alias from the dashboard and use the matching source options. For example, to review the first 20 events of an authorized VS Code export, run these commands in the reviewer checkout.

```powershell
$source = Read-Host 'Path to the original private VS Code export'
$ref = Read-Host 'Session alias from the report'
uv run --offline --no-sync python -m session_review transcript "$ref" --input "$source" --to-event 20
```

The result contains recovered messages and normalized tool outcomes. Use `trace` for labels only. See [reading conversation text](method.md#reading-conversation-text) for paging, partial records and evidence limits.

For model-assisted coaching, use the [authorized transcript review](agent-review.md#review-the-transcripts) to check exact wording or the [summary workflow](agent-review.md#prepare-one-evidence-set) for aggregate trends. Even with sync off, Copilot can send context to the model. Invoke the [project skill](../.github/skills/session-review/SKILL.md) with `/session-review` from this checkout. In CLI, use [`/skills reload` and `/skills get session-review`](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) to check discovery.

| Goal | [CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/chronicle) and [app](https://docs.github.com/en/copilot/reference/github-copilot-app-reference/slash-commands) | [VS Code](https://code.visualstudio.com/docs/agents/run/sessions/session-history) |
| --- | --- | --- |
| Find a recurring error | `/chronicle search <query>` | `/chronicle:search <query>` |
| Improve requests | `/chronicle tips` | `/chronicle:tips` |
| Investigate token use | `/chronicle cost-tips` | `/chronicle:cost-tips` |

For targeted CLI feedback, try `/chronicle tips for better prompting`. Inside a single project, `/chronicle improve` proposes edits to `.github/copilot-instructions.md` based on that repository or working directory. Review the evidence before accepting a change.

## Optional independent checks

- **[AI Engineer Coach](https://github.com/microsoft/AI-Engineering-Coach#installation)** provides a second view in VS Code. Build the VSIX from reviewed source, open **AI Engineer Coach: Open Dashboard**, then compare Anti-Patterns and Context Health for the same project. [Optional AI features](https://github.com/microsoft/AI-Engineering-Coach#privacy) can send examples to a model.
- **[CASS](https://github.com/Dicklesworthstone/coding_agent_session_search)** can search an existing index across projects. Check `cass health --json` and review the index scope before collecting any history. An index can copy sensitive data from several tools. With [cass-improve-system](https://github.com/LucioB16/cass-improve-system#compatibility), request a report-only review limited to Copilot CLI sessions in the same period. Verify any sampling and check VS Code coverage separately.
