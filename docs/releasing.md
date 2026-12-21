# Releasing

Every release needs Ashish's explicit yes. Packages are published from GitHub Actions with [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/), so no API token is stored anywhere.

## One-time setup

1. On pypi.org, signed in as the CarVach account: **Your projects > Publishing > Add a new pending publisher** (GitHub), twice, once per project:

    | Field | Value |
    |---|---|
    | PyPI project name | `carvach-synthdata`, then `carvach-log-analyser` |
    | Owner | the GitHub account or organisation that owns the repository |
    | Repository name | `carvach-tools` |
    | Workflow name | `publish.yml` |
    | Environment name | `pypi` |

2. On GitHub: **Settings > Environments > New environment** named `pypi`, with Ashish as a required reviewer.

## Each release

1. Set the same version in both `__init__.py` files, date the CHANGELOG section, and merge to `main`.
2. **Actions > Publish to PyPI > Run workflow** on `main`, entering the version.
3. Approve the `pypi` environment when asked. The workflow tests, builds, checks and uploads both packages.
4. Tag the commit (`git tag v0.1.0 && git push origin v0.1.0`).

Versions on PyPI cannot be replaced. If a release is broken, yank it on PyPI and publish a new patch version.
