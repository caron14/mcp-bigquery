# Prompt Cookbook

Two ways to drive mcp-bigquery: **slash prompts** (structured, offered by
hosts that support MCP Prompts) and **plain questions** (the LLM picks tools).
Both end at the same safe dry-run workflow.

## Built-in slash prompts

| Prompt | Arguments | What happens |
|---|---|---|
| `/bq-check-cost` | `sql` | one dry-run for validation and cost (with cheaper alternatives if expensive) |
| `/bq-explain-table` | `table` | describe → schema table + partitioning/cost notes |
| `/bq-find-table` | `keyword`, `dataset?` | datasets → tables → best match described |
| `/bq-review-query` | `sql` | offline analysis and one dry-run for validation and cost |

## Say-it-like-you-would examples (English)

- “What datasets are in my BigQuery project?”
- “Show me the tables in the `analytics` dataset — which ones look like facts vs dimensions?”
- “Explain the `analytics.users` table: columns, types, and whether it's partitioned.”
- “How much would this query cost? `SELECT * FROM \`my-proj.raw.events\` WHERE event_date = '2024-01-01'`”
- “This query is expensive — how do I make it cheaper?” (paste the SQL; the
  assistant will dry-run variants and compare estimates)
- “What does this query depend on?” (paste SQL → dependency extraction)
- “I wrote this SQL, is it valid?” (paste SQL → validation with line/column)

## 日本語の例

- 「私の BigQuery プロジェクトにあるデータセットを教えて」
- 「`analytics` データセットのテーブルを一覧して、ファクトとディメンションらしきものを教えて」
- 「`analytics.users` テーブルのスキーマを説明して。パーティションはある？」
- 「このクエリを実行したらいくらかかる？ `SELECT * FROM \`my-proj.raw.events\` WHERE event_date = '2024-01-01'`」
- 「この SQL 合っている？」（SQL を貼る → 行・列つきで検証）
- 「このクエリ高そうなんだけど、安くする方法ある？」（SQL を貼る → dry-run で比較）
- 「`orders` っぽいテーブルを探して」（→ データセット→テーブルを探索）

## Choosing a tool

Ask for `bq_dry_run_sql` to validate and estimate a query in one call.
Use `bq_validate_sql` when you only need validation. Demo results cannot
establish that a query will run in BigQuery.
