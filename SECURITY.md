# Security Policy

## Supported Versions

Only the latest commit on the default branch (`master`) receives security fixes.

## Privacy & PII Handling

- The public Retailrocket dataset is anonymized; however, `visitorid` / `user_id` values are treated as **pseudonymous identifiers** and are never exposed in the public dashboard.
- Only pre-computed, aggregated report artifacts under `reports/` are committed to Git and served by Streamlit Community Cloud.
- Raw event logs (`data/raw/`), processed datasets (`data/processed/`), and environment files (`.env`) are excluded via `.gitignore` and `.dockerignore`.

## Authentication & Deployment Posture

- **Public demo:** Aggregate metrics only; no authentication required.
- **Internal deployments:** Place the Docker container behind an SSO/OAuth reverse proxy (OAuth2 Proxy, nginx + OIDC, or Cloudflare Access) before exposing segment-level or monetary data.

## Supply Chain & Security Checks

- Automated CI runs `pip-audit`, `bandit`, `Trivy` filesystem scans, `pip-licenses`, and CycloneDX SBOM generation.
- `.pre-commit-config.yaml` includes `gitleaks` to prevent secret commits.
- `.github/dependabot.yml` keeps Python dependencies and GitHub Actions updated.

## Reporting a Vulnerability

Please do not open public issues for security vulnerabilities. Report them privately via GitHub Security Advisories for this repository.
