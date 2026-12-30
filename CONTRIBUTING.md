# Contributing

Thank you for contributing to the E-Commerce Conversion & Customer Funnel Analysis project.

## Development Setup

```bash
make setup
source .venv/bin/activate
```

## Workflow

1. Create a feature branch from `master`.
2. Make focused, well-tested changes.
3. Run quality checks before opening a pull request:
   ```bash
   make test
   make lint
   ```
4. Never commit raw datasets (`data/raw/`), processed CSVs (`data/processed/`), or secrets (`.env`).
5. Update documentation (`README.md`, `docs/data_dictionary.md`, or `docs/adr/`) when changing pipeline contracts or methodology.

## Testing Expectations

- Unit tests for funnel logic, edge cases, and pipeline modules.
- Contract tests verifying `reports/` schemas remain backward-compatible with `app.py`.
- Integration tests covering end-to-end DAG execution on synthetic fixtures.
