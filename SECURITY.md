# Security policy

## Supported versions

Only the latest release (and `main` before the first release) receives fixes.

## Reporting a vulnerability

Please do not open a public issue for security problems. Report them privately through GitHub's **Report a vulnerability** button on this repository (private vulnerability reporting). If that is not available, contact the maintainers through the address on carvach.com, with "security" in the subject.

Include what you found, how to reproduce it with synthetic input, and the impact you expect. We aim to acknowledge reports within five working days.

## Scope notes

* The tools parse untrusted files (logs, DBC files, YAML). Crashes, hangs or excessive memory use on crafted input are in scope.
* The tools are designed to make no network connections. Any network activity is a bug; please report it.
* Never send real vehicle logs or customer data with a report.
