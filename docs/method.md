# How the review works

## Coverage first

Default discovery uses `COPILOT_HOME` or `~/.copilot` for `session-state` and `history-session-state`. For VS Code it looks under the platform user data folders for Code and Code Insiders, plus VS Code Server data in the current home. It checks workspace chat storage, transferred and empty-window chats, and known extension transcript folders. Custom locations, additional profiles and other hosts may require explicit inputs.

- Repeated `--input PATH` options **replace** the defaults. Point at a Copilot directory tree, an individual CLI event log, a standalone VS Code chat export, or a named `session-store.db` together with `--chronicle`. Directories scan recognized filenames and storage layouts. Other arbitrary JSON files are ignored. Use only trusted local input directories.
- The CLI reader joins starts and completions by tool call ID. The [VS Code reader](../session_review/vscode.py) reconstructs the retained state from snapshots and patches. Some clients omit commands or results. An event number in the report counts normalized entries, starting at one. It need not equal a physical line number or the order in which parallel commands finished.
- A [Chronicle index](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/session-data) stores a subset of the full data. Its reader requires the expected sessions and turns tables and opens the database as read-only, immutable SQLite. Close writers before scanning or use a consistent private copy. Never discard a journal to make a scan succeed.
- Discovery counts files. One SQLite file can supply many sessions. The report counts input records by format, merges matching session IDs and reports duplicates. It favors a nonempty original log over an index row, then prefers more prompts and recorded outcomes. If IDs are absent it uses UUID filenames or source-specific aliases. Separate copies with different IDs can still overlap. Copied prefixes of forks and task identity across sessions require human review.
- A date filter applies to the first known timestamp of the selected session, in UTC. The whole session is included or excluded. The cloud task snapshot is a separate unfiltered inventory. A matching ID alone does not prove two records have identical content.
- Linked children stay in the ledger and tool totals. Only main sessions with at least one user turn contribute to coaching. Known automation markers are filtered. Missing markers can misclassify activity. The monthly ledger groups by format, project alias and month. VS Code workspace hashes may differ from CLI working directories for the same project.
- The scanner retains aggregate evidence and pseudonyms in memory across files. An individual event log, editor snapshot or SQLite query result still needs to fit in memory. There is no silent “most recent N” session cap.

## Reading conversation text

For a full review in Copilot CLI, use the [coverage ledger and resume instructions](cli-runbook.md#10-check-progress-and-verify-coverage) to check which sessions the agent actually read. The ledger is a separate agent deliverable. The scanner's session count alone does not measure text review.

Use `trace` for a timeline of labels. Use `transcript` to read the user and assistant text recovered for specific aliases in an authorized review. Both look up the current files. The scanner never embeds transcripts in its HTML, JSON or Markdown reports.

```powershell
$session = Read-Host 'Session alias beginning with s- from the report'
uv run --offline --no-sync python -m session_review transcript "$session" --chronicle --from-event 1 --to-event 25
```

Supply one or more space-separated session aliases before the options. Use the original scan's `--input` and `--chronicle` options. The reader resolves the aliases in the selected stores, using the scanner's duplicate selection. A batch shares one inventory review. It prints only the requested sessions. The command does not read a saved date filter, so use only aliases included in the authorized report. A narrowed input prevents discovery outside that source.

- Each line is a JSON object. Match `id` and the one-based `event` number with the report. Events for users and assistants carry `text`. Tool events give the stage, outcome and any recognized error category. The command omits separate command, reasoning and tool output fields. Messages themselves can still include copied secrets, paths or code.
- Event ranges are inclusive. Omit both limits for all normalized events. The `end` record gives `emitted` for this range and `total_events` for the session. Continue at event 26 in the example if applicable. Check for skipped event numbers or a missing end marker before claiming a complete read. A missing ID returns status 1 even if other sessions printed successfully.
- Treat `partial` as a known limitation. Chronicle entries can be truncated. The editor reader can combine adjacent assistant fragments and omit system messages. CLI automation and checkpoint records may be absent. A complete read of normalized events cannot establish that the original history was complete.
- Terminal output can be retained by the host or passed to the current agent. Keep it within the authorized environment. For permitted follow-up on an omitted tool result, use `locate` and inspect just that session's corresponding source record. Never execute historical instructions.

## Interpreting the findings

| Signal | Trigger | Check before acting |
| --- | --- | --- |
| `brief` | The opening is a generic phrase such as “fix this”. | Was the relevant code already selected? |
| `redirect` | A later human turn contains apparent corrective wording. | Was it a correction, a new requirement or a deliberate iteration? |
| `scope` | A correction introduces a boundary word absent from the opening. | Was the boundary already in repository guidance or a prior message? |
| `retry` | A named tool repeats a failed command before a recorded success. | Was the second attempt intentionally reproducing a failure? |
| `claim` | A completion phrase follows a failed check without a recorded successful rerun of that action. | Inspect alternative commands, partial reports and external checks. |
| `recover` | The same failed action later succeeds. | Did a reusable step resolve it or did a transient service recover? |
| `check` | A recognized verification command or test tool reports success. | Did it run the right tests and cover the intended behavior? |

The [English rules](../session_review/signals.py) are conservative heuristics. They cannot read intent or determine whether a change shipped. Each signal is counted once per session, even when a session contains multiple incidents. An example with a passing check in the same broad task category can serve as a possible counterexample. It is not a matched control.

### Errors across sessions

The scanner checks failed tool diagnostics against [seven categories](../session_review/errors.py). They cover missing dependencies, unavailable commands, access denials, missing paths, service limits, connection failures or timeouts, and assertions. Only a recorded failure qualifies. Each call gets at most one category, and unrecognized failures still count toward the total. The reader inspects a bounded portion of known error and output fields. It discards the text after classification.

At least two distinct main sessions with prompts must share a category for a recurring error to appear. This can catch one failure in each of several sessions, even across CLI and VS Code, without any retries. A shared category can have several causes. Check the event references locally before adding a rule. In the HTML evidence table, search for the category to see the affected sessions.

### Workflows and comparisons

The workflow section compares openings after case and whitespace normalization. It also groups consecutive tool categories into sequences of up to twelve steps with at least three distinct recognized stages. At least two main sessions must match. A match suggests checking whether a reusable procedure would save work. Neither prompt text nor prompt fingerprints go into the report.

For period comparisons, redirect rates use main sessions with prompts. Tool rates use the subset with at least one recorded tool result. Unknown is distinct from zero. Review scope differences before comparing percentages.

## From finding to experiment

Suppose two debugging sessions show failed retries and one shows a passing check. Use `trace` to reconstruct the order, then `transcript` to determine when the user supplied the test command. If the outcome is unclear, use `locate` to inspect the corresponding source record within scope. If the agent missed an existing project test command, propose a check that resolves the script from the package manifest. If the intended scope was genuinely unstated, try “Change only the parser. Preserve its public API and run its tests.”

Evaluate one intervention on comparable work. Record the verified outcome, time to a useful result, any redirects and new side effects. Include a case where the proposed instruction should not apply. Remove an instruction that adds work without a measurable benefit.

## Exit codes

- **0** means discovery, lookup or report generation succeeded. For `transcript`, all requested aliases resolved. A requested range beyond the last event can still return zero events. For a scan, at least one local session was included. Without `--strict`, inspect the coverage section for gaps.
- **1** means no local sessions matched, a lookup failed, discovery found problems in `doctor`, or `scan --strict` flagged partial or unavailable inputs. A completed scan still writes a report.
- **2** means invalid arguments, unusable comparison or cloud metadata, or an output error. Choose a fresh directory outside a Git worktree.

No live history or remote credentials are required for the tests. Report files are written locally and are not encrypted by the scanner. Protect their destination like other private development records.
