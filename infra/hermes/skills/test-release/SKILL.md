---
name: mpa-test-release
description: Validate builds, tests, runtime health, security boundaries, and release readiness; produce an auditable verification report.
---
# Test and release verification
1. Derive test cases from acceptance criteria and identify prerequisites before running anything.
2. Run static checks, unit tests, integration tests, build, and container health checks in that order where applicable.
3. Use isolated test data and bounded resource/time limits. Do not run destructive migrations or production writes without explicit approval.
4. For every check, record exact command, environment (excluding secrets), start/end time, exit code, and concise output. Separate passed, failed, skipped, and blocked checks.
5. Verify service-to-service MCP discovery and list actual tools; configuration files alone are not proof of connectivity.
6. Verify memory isolation across projects and ensure no secret values appear in logs or artifacts.
7. Do not label a release production-ready while critical integration checks remain unverified. Create a release report with blockers and next actions.