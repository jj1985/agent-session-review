"""Offline HTML and Markdown views of the same fixed-schema, text-free metrics."""

import json
from html import escape
from pathlib import Path


def _coverage(data):
    c = data["coverage"]
    start, end = c["earliest"] or "unknown", c["latest"] or "unknown"
    formats = ", ".join(f"{name} {count}" for name, count in sorted(c["by_format_before_dedup"].items()))
    lines = [
        (
            f"{c['readable_files']} of {c['candidate_files']} candidate files readable. "
            f"{len(data['problems'])} input issues. {c['missing_default_paths']} optional locations absent."
        ),
        (
            f"Records before deduplication by ID ({formats or 'none'}). "
            f"{c['duplicates']} duplicate records removed. {c['distinct']} distinct local sessions."
        ),
        (
            f"{c['included']} included, {c['excluded']} excluded by start date. "
            f"{c['undated']} undated before filtering. Observed dates {start} to {end} UTC."
        ),
        (
            f"{c['roots_with_prompts']} main sessions with prompts used for coaching. "
            f"{c['workers']} linked children. {c['partial']} partial records, "
            f"{c['malformed_records']} malformed events."
        ),
        (
            f"{c['tools']} tool calls including child activity, {c['failed_tools']} failed, "
            f"{c['unknown_results']} missing results."
        ),
    ]
    cloud = c["cloud_inventory"]
    if cloud is not None:
        lines.append(
            f"{cloud['listed']} distinct cloud IDs supplied, {cloud['same_id_local']} matching "
            "local IDs before filtering. No cloud conversation text analyzed."
        )
    else:
        lines.append("Cloud coverage unknown. No task inventory supplied.")
    return lines


def _rate(pair):
    n, total = pair
    return f"{n}/{total} ({n / total:.0%})" if total else "No evidence"


def _rates(data):
    for label, pair in data["rates"].items():
        previous = data["previous"]
        yield [label, _rate(pair), _rate(previous[label]) if previous else "Not supplied"]


def _reference(item):
    return item["id"] + " · " + ", ".join(f"#{n}" for n in item["events"])


def markdown(data):
    out = ["# Copilot session review", "", data["generated"], "", "## Coverage", ""]
    if data.get("demo"):
        out += ["Synthetic demo. References are illustrative and cannot be located in your history.", ""]
    out += ["- " + line for line in _coverage(data)]
    out += [
        "",
        (
            "Only mechanical signals were counted. No manual or model review is implied. "
            "Evidence numbers refer to normalized events. A task may span several sessions. "
            "A successful command does not prove completion."
        ),
        "",
        "## Compare periods",
        "",
        "| Indicator | Current | Earlier |",
        "| --- | --- | --- |",
    ]
    out += ["| " + " | ".join(row) + " |" for row in _rates(data)]
    if data["recurring_errors"]:
        out += [
            "",
            "## Errors across sessions",
            "",
            "Check whether the same cause explains these failed calls. Labels can cover different incidents.",
        ]
        for error in data["recurring_errors"]:
            out += [
                "",
                f"**{error['category']}** in {error['affected']} sessions. {error['action']}",
                "",
                "Evidence examples  " + " · ".join(_reference(e) for e in error["evidence"][:3]),
            ]
    out += ["", "## Workflows", ""]
    for w in data["workflows"]:
        out.append(
            f"- {w['task']} ({w['sessions']} total), {w['redirected']} with redirects, "
            f"{w['retries']} with repeated failures, {w['checks']} with passing checks."
        )
    if not data["workflows"]:
        out.append("No eligible sessions.")
    for candidate in data["candidates"]:
        out += [
            "",
            (
                f"**{candidate['task']} / {candidate['pattern']}** in {candidate['sessions']} sessions. "
                f"{candidate['action']}"
            ),
            "Examples  " + ", ".join(candidate["evidence"][:3]),
        ]
    out += ["", "## Candidates to verify", ""]
    for f in data["findings"]:
        out.extend(
            [
                f"### {f['owner']} / {f['title']} ({f['affected']} flagged)",
                "",
                f["observation"],
                "",
                f["action"],
                "",
                f"Measure {f['metric'].lower()}",
                "",
                "Evidence examples  " + " · ".join(_reference(e) for e in f["evidence"][:3]),
                "",
            ]
        )
        if f["comparison"]:
            out.extend([f"Check a possible counterexample in {f['comparison']}.", ""])
    if not data["findings"] and not data["recurring_errors"]:
        out.extend(["No matching signals. This does not establish that the work succeeded.", ""])
    if not data.get("demo"):
        out.extend(
            [
                "## Check the evidence",
                "",
                (
                    "In the reviewer checkout, run `uv run --offline --no-sync python -m session_review trace ID` "
                    "for event labels. For an authorized text review, replace `trace` with `transcript`. "
                    "It prints sensitive messages in the terminal. Replace ID with a session alias "
                    "and repeat the original source options. The report itself contains no transcript text."
                ),
                "",
            ]
        )
    out.extend(
        [
            "## Next experiment",
            "",
            (
                "Compare a flagged case against a similar success. "
                "Change one request or project instruction at a time. Check the next five similar tasks "
                "for verified success, avoidable corrections and new side effects. "
                "Use summary.json for all evidence references and the monthly ledger."
            ),
        ]
    )
    return "\n".join(out) + "\n"


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f5f6f3;color:#192f34;font:16px/1.55 system-ui,sans-serif}
main,header>div{max-width:1120px;padding:0 5%;margin:auto}header{background:#123337;color:#fff;padding:46px 0 42px}
h1,h2,h3,p{margin:0 0 12px}h1,h2{line-height:1.16;letter-spacing:-.035em}h1{font-size:clamp(32px,5vw,56px)}
h2{font-size:28px;margin:34px 0 16px}h3{font-size:19px;line-height:1.25}
small,.meta{font-size:13px;color:#456167}header small{color:#a9d6ce}header p{color:#d4e6e2}
.tag{font:700 12px/1.5 system-ui;letter-spacing:.12em;text-transform:uppercase;color:#086859}
header .tag{color:#9ee1ce;margin-bottom:16px}nav{display:flex;gap:19px;flex-wrap:wrap;font-weight:600;margin-top:18px}
a{color:#075e55;text-underline-offset:4px}header a{color:#cff5e8}section{scroll-margin-top:22px}
.stats,.grid{display:grid;gap:14px}.stats{grid-template-columns:repeat(4,1fr);margin-top:24px}
.grid{grid-template-columns:repeat(2,minmax(0,1fr))}article,.box,.stat{background:white;border:1px solid #d5dfdc;border-radius:12px;padding:21px}
.stat strong{display:block;font-size:32px;font-weight:650;line-height:1.2}.stat span{font-size:14px;color:#456167}
article .tag{margin-bottom:10px}article p{font-size:15px}.box{margin-bottom:16px}
.note{padding:13px 17px;background:#e1efea;border-left:4px solid #177d66;margin:16px 0}.warn{background:#fff1da;border-color:#ad6924}
.bar{height:6px;background:#edf0ef;border-radius:3px;margin:12px 0 16px}.bar div{height:100%;background:#17806e;border-radius:3px}
summary{cursor:pointer;font-weight:600}code{font:14px/1.5 ui-monospace,monospace;overflow-wrap:anywhere}
.scroll{overflow:auto;background:#fff;border-radius:10px;border:1px solid #d5dfdc}
table{border-collapse:collapse;width:100%;text-align:left;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:12px 14px;border-bottom:1px solid #e4e9e7;white-space:nowrap}th{background:#e7edeb}
tr:last-child td{border-bottom:0}input{width:min(480px,100%);padding:12px;border:1px solid #8da7a0;border-radius:8px;font:inherit}
footer{margin:36px 0 60px;color:#456167;font-size:14px}.rows{max-height:520px}.refs{max-height:150px;overflow:auto}
@media(max-width:730px){.grid{grid-template-columns:1fr}.stats{grid-template-columns:1fr 1fr}.stat{padding:13px}}
@media print{.scroll,.rows,.refs{max-height:none;overflow:visible}nav,input{display:none}article,tr,.stat{break-inside:avoid}header{background:white;color:#123337}header p,header .tag,header small{color:#123337}.rows table{font-size:9px}td,th{padding:6px}}
"""


def _table(headings, rows, ident=""):
    head = "".join(f'<th scope="col">{escape(h)}</th>' for h in headings)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows)
    if not body:
        return "<p>No matching records.</p>"
    return (
        f'<div class="scroll rows"><table id="{ident}"><thead><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def html(data):
    c = data["coverage"]
    out = [
        '<!doctype html><html lang="en"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">""",
        f"<title>Copilot session review</title><style>{STYLE}</style><body>",
        '<header><div><div class="tag">Agent session review &nbsp; / &nbsp; GitHub Copilot</div>',
        "<h1>What happened across sessions?</h1>",
        "<p>Inspect repeated work, improve requests and check how Copilot recovered.</p>",
        f"<small>Local report &nbsp; · &nbsp; {data['generated']}</small>",
        (
            '<nav><a href="#findings">Findings</a><a href="#workflows">Workflows</a>'
            '<a href="#coverage">Coverage</a><a href="#sessions">Evidence</a></nav></div></header><main>'
        ),
        '<div class="stats">',
    ]
    for key, label in [
        ("included", "Sessions included"),
        ("prompts", "User prompts"),
        ("failed_tools", "Failed tool calls"),
        ("partial", "Partial sessions"),
    ]:
        out.append(f'<div class="stat"><strong>{c[key]:,}</strong><span>{label}</span></div>')
    out.append("</div>")
    if data.get("demo"):
        out.append(
            '<div class="note">Synthetic demo. References are illustrative and cannot be located in your history.</div>'
        )
    if data["problems"] or not c["roots_with_prompts"]:
        out.append(
            '<div class="note warn">Check <a href="#coverage">coverage</a> before drawing conclusions. '
            "Some inputs are unavailable or there are no eligible main sessions.</div>"
        )
    out += [
        '<section id="findings"><h2>Findings to verify</h2>',
        (
            "<p>Signals use main sessions with prompts. A single session can trigger several. "
            'Repeated wording can reflect normal iteration or a change in requirements.</p><div class="grid">'
        ),
    ]
    for f in data["findings"]:
        n, count = f["affected"], c["roots_with_prompts"]
        out.extend(
            [
                f'<article><div class="tag">{escape(f["owner"])} &nbsp; · &nbsp; {n} of {count} sessions</div>',
                f'<h3>{escape(f["title"])}</h3><div class="bar"><div style="width:{n / count:.3%}"></div></div>',
                f"<p>{escape(f['observation'])}</p><p>{escape(f['action'])}</p>",
                f'<p class="meta">Measure {escape(f["metric"].lower())}</p>',
            ]
        )
        if f["comparison"]:
            out.append(f'<p class="meta">Possible counterexample <code>{f["comparison"]}</code></p>')
        out.append('<details><summary>Evidence references</summary><div class="refs">')
        out.extend(f"<div><code>{_reference(e)}</code></div>" for e in f["evidence"])
        out.append("</div></details></article>")
    out += ["</div>"]
    if not data["findings"] and not data["recurring_errors"]:
        out.append("<p>No signals detected. Verify source coverage and results separately.</p>")
    if data["recurring_errors"]:
        out.extend(
            [
                "<h2>Errors across sessions</h2>",
                "<p>These labels come from failed tool results. Check whether the same cause explains each incident.</p>",
            ]
        )
        for error in data["recurring_errors"]:
            out.extend(
                [
                    '<article class="box">',
                    f"<h3>{escape(error['category'])} · {error['affected']} sessions</h3>",
                    f"<p>{escape(error['action'])}</p>",
                    '<details><summary>Evidence references</summary><div class="refs">',
                ]
            )
            out.extend(f"<div><code>{_reference(e)}</code></div>" for e in error["evidence"])
            out.append("</div></details></article>")
    out += ['</section><section id="workflows"><h2>Workflows</h2>']
    for item in data["candidates"]:
        out.extend(
            [
                '<details class="box"><summary>',
                f"{item['task']} · {item['pattern']} ({item['sessions']} sessions)</summary>",
                f'<p>{item["action"]}</p><div class="refs"><code>',
                ", ".join(item["evidence"]),
                "</code></div></details>",
            ]
        )
    out += [
        (
            "<p>First-prompt categories group related tasks. Validate repeated steps across distinct jobs "
            "before creating a skill.</p>"
        ),
        _table(
            ["Task", "Sessions", "Redirects", "Repeated failures", "Check passed"],
            (
                [w["task"], w["sessions"], w["redirected"], w["retries"], w["checks"]]
                for w in data["workflows"]
            ),
        ),
        "<h2>Compare patterns</h2>",
        _table(["Signal", "Current", "Earlier"], _rates(data)),
        (
            '<div class="note">Compare similar tasks and change one thing at a time. Tool rates use sessions '
            "with recorded outcomes. A passing command alone cannot prove that work succeeded.</div></section>"
        ),
        '<section id="coverage"><h2>Coverage</h2><div class="box">',
    ]
    out.extend(f"<p>{escape(line)}</p>" for line in _coverage(data))
    out += [
        (
            '<p class="meta">No session received manual or model review here. Other devices, lost history '
            "and unprovided exports remain unknown.</p></div>"
        )
    ]
    if data["problems"]:
        out.append(_table(["Input reference", "Issue"], ([p["ref"], p["reason"]] for p in data["problems"])))
    out += [
        '<details class="box"><summary>Monthly ledger by source and project</summary>',
        _table(
            ["Month", "Source", "Project", "Sessions", "Children", "Partial", "Prompts", "Tools"],
            (
                [
                    r[k]
                    for k in (
                        "month",
                        "source",
                        "project",
                        "sessions",
                        "workers",
                        "partial",
                        "prompts",
                        "tools",
                    )
                ]
                for r in data["ledger"]
            ),
        ),
        "</details></section>",
        '<section id="sessions"><h2>Session evidence</h2>',
        "<p>Numbers after # refer to normalized events.</p>",
    ]
    if not data.get("demo"):
        out.append(
            "<p>Use <code>uv run --offline --no-sync python -m session_review trace ID</code> for event "
            "labels. Replace <code>trace</code> with <code>transcript</code> to display sensitive message "
            "text in an authorized review, or <code>locate</code> for the private path. "
            "Replace ID with a session alias and repeat the original source options.</p>"
        )
    if data["sessions"]:
        out += [
            (
                '<p><input type="search" id="q" aria-label="Filter sessions" placeholder="Filter by ID, month, project, signal, error or task"> '
                '<span id="count" aria-live="polite"></span></p>'
            ),
            _table(
                [
                    "Session",
                    "UTC date",
                    "Source",
                    "Project",
                    "Task",
                    "Signals",
                    "Prompts",
                    "Failed / tools",
                    "Limits",
                ],
                (
                    [
                        s["id"],
                        s["date"] or "Unknown",
                        s["source"],
                        s["project"],
                        s["task"],
                        ", ".join([*s["signals"], *s["errors"]]) or "-",
                        s["prompts"],
                        f"{s['failures']} / {s['tools']}",
                        ("Child " if s["parent"] else "") + ("Partial" if s["partial"] else ""),
                    ]
                    for s in data["sessions"]
                ),
                "evidence",
            ),
            """<script>
const input = document.getElementById('q'), rows = Array.from(document.querySelectorAll('#evidence tbody tr'));
function filterRows() {
  const query = input.value.toLowerCase().trim();
  let found = 0;
  rows.forEach(row => { row.hidden = !row.textContent.toLowerCase().includes(query); if (!row.hidden) found++; });
  document.getElementById('count').textContent = found + ' of ' + rows.length;
}
input.addEventListener('input',filterRows); filterRows();
</script>""",
        ]
    out += [
        (
            "</section><footer>Local analysis only. Stable IDs and activity patterns may still be sensitive. "
            "Keep this report private.</footer></main></body></html>"
        )
    ]
    return "\n".join(out)


def write_reports(data: dict, destination: Path) -> None:
    target = destination.expanduser().resolve()
    if any((parent / ".git").exists() for parent in [target, *target.parents]):
        raise ValueError("Use an output folder outside Git")
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, body in (
        ("summary.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n"),
        ("review.md", markdown(data)),
        ("report.html", html(data)),
    ):
        with (target / name).open("x", encoding="utf-8") as out:
            out.write(body)
