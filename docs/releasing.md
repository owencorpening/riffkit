# Releasing to PyPI

Pushing a version tag starts `.github/workflows/release.yml`. It checks that the
tag matches the version in `pyproject.toml`, runs the tests, builds the wheel and
the source package, and publishes them to PyPI. There is no API token: PyPI
trusts this workflow in this repository (trusted publishing).

`bin/release` does what comes before the tag: version, changelog, checks and the
merge. See "Releasing" in the README. 0.1.0 is already set, so it needs only the
two steps below.

## 1. Tell PyPI about the workflow (once)

Sign in at <https://pypi.org/manage/account/publishing/>. Under "Add a new
pending publisher", choose GitHub and enter:

| Field | Value |
| --- | --- |
| PyPI Project Name | `riffkit` |
| Owner | `owencorpening` |
| Repository name | `riffkit` |
| Workflow name | `release.yml` |
| Environment name | `pypi` |

A pending publisher doesn't reserve the name. The first release does, so do
step 2 soon after.

## 2. Push the tag

On an up-to-date `main`:

```bash
git tag v0.1.0 && git push origin v0.1.0
```

Watch it with `gh run watch`, or in the repository's Actions tab. The version is
then at <https://pypi.org/project/riffkit/>.

- **A published version is final.** PyPI never accepts the same version twice,
  even after a delete. A mistake means a new version number.
- **If the run fails before "Publish to PyPI"**, nothing was published. If the
  cause is on PyPI's side, such as a wrong field in step 1, fix that and re-run
  the job. If it is in the code, release a higher version with `bin/release`.
