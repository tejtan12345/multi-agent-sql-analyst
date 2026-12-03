import argparse
import html
import json
from pathlib import Path
from analyst import report


def render(question, run):
    data = report(run)
    esc = lambda value: html.escape(str(value), quote=True)
    sections = []
    if data["table"]:
        table = data["table"]
        header = "".join(f"<th>{esc(item)}</th>" for item in table["columns"])
        rows = "".join("<tr>" + "".join(f"<td>{esc(item)}</td>" for item in row) + "</tr>"
                       for row in table["rows"])
        sections.append(f"<table><thead><tr>{header}</tr></thead><tbody>{rows}</tbody></table>")
    if data["chart"] and all(value >= 0 for value in data["chart"]["values"]):
        chart = data["chart"]
        largest = max(chart["values"]) or 1
        bars = "".join(f'<div class="bar"><span>{esc(label)}</span><progress max="{largest}" '
                       f'value="{value}"></progress><strong>{esc(value)}</strong></div>'
                       for label,value in zip(chart["labels"],chart["values"]))
        sections.append(f'<section class="chart"><h2>Result chart</h2>{bars}</section>')
    traces = []
    for step in data["trace"]:
        label = esc(step["role"])
        state = " · Error" if "error" in step else ""
        traces.append(f'<details><summary>{label}{state}</summary><pre>'
                      f'{esc(json.dumps(step,indent=2,ensure_ascii=False))}</pre></details>')
    return f'''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>SQL Analyst Report</title>
<style>
body{{font:16px/1.6 system-ui,sans-serif;margin:0;color:#203047;background:#f4f7fb}}
main{{max-width:750px;margin:5vh auto;padding:32px;background:white;border:1px solid #dce3eb;border-radius:12px}}
h1{{font-size:28px;line-height:1.2}}h2{{font-size:19px}}.status{{font-weight:600;color:#176c6d}}
table{{width:100%;border-collapse:collapse}}th,td{{padding:8px;border-bottom:1px solid #dce3eb;text-align:left}}
details{{padding:10px 0;border-bottom:1px solid #dce3eb}}summary{{cursor:pointer;font-weight:600}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f0f4f9;padding:12px}}
.bar{{display:grid;grid-template-columns:8em 1fr 5em;gap:12px;margin:8px 0;align-items:center}}
progress{{width:100%;accent-color:#168577}}@media(max-width:600px){{main{{margin:0;padding:18px}}}}
</style>
<main><h1>{esc(question)}</h1><p class="status">{esc(data["status"])}</p>
{"".join(sections)}<h2>Agent execution trace</h2>{"".join(traces)}</main></html>'''


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results",type=Path)
    parser.add_argument("--mode",choices=["single","team","verified"],default="verified")
    parser.add_argument("--case",type=int,default=1,help="One-based question number")
    parser.add_argument("--output",type=Path,default=Path("report.html"))
    args = parser.parse_args()
    data = json.loads(args.results.read_text(encoding="utf-8"))[args.mode]["runs"]
    if not 1 <= args.case <= len(data):
        parser.error("Case is outside the benchmark")
    item = data[args.case-1]
    args.output.write_text(render(item["question"],item["actual"]),encoding="utf-8")
