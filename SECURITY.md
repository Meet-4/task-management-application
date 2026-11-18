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
- Production frontend dependencies are scanned with `npm audit --omit=dev`.

## Tracked upstream development-tool advisory

As of 2026-11-18, current Vite and Vitest releases transitively use
`picomatch` 4.0.7, for which GitHub reports an unpatched ReDoS advisory
([GHSA-fc5q-39xc-vjpf](https://github.com/advisories/GHSA-fc5q-39xc-vjpf)).
The package is development-only, is not included in the static production
bundle, and the Vite server is bound to loopback. The lockfile should be
updated as soon as a patched upstream release is available.
