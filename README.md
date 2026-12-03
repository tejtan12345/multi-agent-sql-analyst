# Multi-Agent SQL Analyst with Independent Verification

Ask a business question about a relational retail database. A planner identifies relevant joins and aggregations, an analyst writes and executes SQL, and an independently prompted verifier proposes its own query. If their answer tables differ or execution fails, a repair agent receives both traces, attempts a correction, and either returns a result that agrees with the verifier or requests human review.

The report contains the executed rows, a chart for suitable two-column results, and an expandable trace of the actual agent responses.

## Live benchmark results

All three configurations ran the actual local Qwen2.5-Coder model at temperature zero. A correct result must match the reference SQL on both populated databases.

| Configuration | Correct / 12 | Incorrect responses | Abstentions | Median runtime | Model calls |
|---|---:|---:|---:|---:|---:|
| Single analyst | **11** | 1 | 0 | 3.05 s | 12 |
| Planner and analyst | 9 | 0 | 3 | 7.98 s | 24 |
| Planner, analyst, verifier and repair | 9 | 1 | 2 | 10.99 s | 39 |

The multi-agent workflow did not improve execution accuracy on this small benchmark. The planner sometimes introduced inappropriate SQL; verification and repair reduced abstentions relative to the two-agent run, but the recovered response was incorrect against the reference. The single-agent and verified modes both disagreed with the reference for a question phrased as "product types": the reference counts product IDs, while interpreting types as categories is plausible. The comparison illustrates correlated model errors and ambiguity, even when two queries agree on multiple data instances.

[Full results with agent traces](results.json) · [Reference questions](benchmark.json) · [Example report](example-report.html)

This is a small development benchmark on synthetic retail data, with no claim of generalization to production databases. The latency measurements include local model process startup, generation and SQL execution.

## Architecture

```mermaid
flowchart LR
  Q[Business question] --> P[Planner]
  P --> A[SQL analyst]
  Q --> V[Independent verifier]
  A --> X[Read-only SQLite execution]
  V --> X
  X --> C{Results agree on both databases?}
  C -->|Yes| R[Report and chart]
  C -->|No| F[Repair agent]
  F --> J{Agrees with verifier?}
  J -->|Yes| R
  J -->|No| H[Human review]
```

The same local Qwen2.5-Coder-1.5B-Instruct Q4_K_M model is used for every role. Each role receives its own instructions and the verifier never receives the initial analyst plan or SQL. Model-generated statements are executed with a SQLite read-only authorizer, restricted statement types, a progress budget and a 500-row limit. The application does not run generated Python or shell code. Agreement across two independently populated database instances is treated as a supporting check, not a proof of SQL equivalence.

## Reproduce

Use Python 3.12 or later and obtain the Windows CPU tools from [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases). This experiment used llama.cpp build 12756, commit 94a1e4b72. Download the official [Qwen2.5-Coder-1.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF) file named qwen2.5-coder-1.5b-instruct-q4_k_m.gguf. The verified SHA-256 of the file used in this run is cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046. Model weights and runtime binaries are linked rather than bundled.

```sh
python -m unittest discover -v
python evaluate.py --exe PATH_TO_LLAMA_COMPLETION --model PATH_TO_GGUF
python analyst.py "Show category and total revenue by category." --exe PATH_TO_LLAMA_COMPLETION --model PATH_TO_GGUF
python report.py results.json --mode verified --case 1 --output report.html
```

Open report.html in your browser to inspect the query trace. A small synthetic four-table retail database is generated from two reproducible seeds. The benchmark includes 12 hand-authored questions and reference SQL covering row counts, grouping, joins, dates, and revenue. All workflows receive the same questions and model; result comparisons preserve duplicate rows and ignore row order. The reference SQL is never included in the model prompt.
