# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately through this repository's
GitHub Security Advisory interface. Do not include credentials, access tokens,
or personal data in a public issue.

## Development security baseline

- Real secrets belong only in ignored `.env` files or a deployment secret manager.
- The API refuses known development database, JWT, and cookie defaults in production.
- Local services bind to the loopback interface unless explicitly reconfigured.
- Backend dependencies are scanned with `pip-audit`.
- Frontend dependencies are scanned with `npm audit` in CI.

## Dependency maintenance

GitHub Actions runs `npm audit` and `pip-audit`, and Dependabot checks npm,
Python, Actions, Compose, and both Dockerfiles each month. The previously
tracked picomatch advisory
([GHSA-fc5q-39xc-vjpf](https://github.com/advisories/GHSA-fc5q-39xc-vjpf))
was withdrawn on 2026-11-18 because the reported behavior was not a security
issue. Keep the lockfile and base images updated through reviewed dependency
pull requests.
