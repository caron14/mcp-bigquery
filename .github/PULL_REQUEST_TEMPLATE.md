## Summary

<!-- What does this PR change and why? Link the issue: Fixes #… -->

## Safety checklist

- [ ] Dry-run invariant preserved (`dry_run=True, use_query_cache=False` on every query path)
- [ ] If `bq_preview_table` is touched: opt-in gate and 10-row cap intact
- [ ] No writes to stdout added (logs/prints go to stderr only — stdio transport)
- [ ] Tests added/updated; `pytest tests/` passes without GCP credentials

## Docs

- [ ] README / docs / CHANGELOG updated if user-visible behaviour changed
- [ ] Version bumped in both `pyproject.toml` and `src/mcp_bigquery/__init__.py` (releases only)
