# Releasing to PyPI

Pushing a version tag starts `.github/workflows/release.yml`. It checks that the
tag matches the version in `pyproject.toml`, runs the tests, builds the wheel and
the source package, and publishes them to PyPI. There is no API token: PyPI
trusts this workflow in this repository (trusted publishing).

`bin/release` does what comes before the tag: version, changelog, checks and the
merge. See "Releasing" in the README. 0.1.0 is already set, so it needs only
steps 1 and 2 below.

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

## 3. Offer the short install command

Only after the version is on PyPI. Before that, someone else could take the name,
and the command would install their code. Try it first:

```bash
uv tool install --python 3.13 --torch-backend cpu riffkit
```

- **`--torch-backend cpu` is needed here** (uv 0.9.19 or newer). A package on PyPI doesn't
  carry the CPU setting that is in `pyproject.toml`, so without the flag Linux
  gets several GB of NVIDIA libraries.
- **So is `--python 3.13`.** Without it uv can pick Python 3.15, which a library
  Riffkit needs doesn't support yet.
- **To update, run it again with `--upgrade`**, not `uv tool upgrade`, which
  doesn't remember the flag and brings those libraries in.
- `riffkit doctor` already gives these commands to anyone who installed from PyPI.
- Then put it in the README's Quick start, above the `git+https` one or instead
  of it. The `git+https` command doesn't need `--torch-backend` and upgrades normally.

## If something goes wrong

- **A published version is final.** PyPI never accepts the same version twice,
  even after a delete. A mistake means a new version number.
- **If the run fails before "Publish to PyPI"**, nothing was published. If the
  cause is on PyPI's side, such as a wrong field in step 1, fix that and re-run
  the job. If it is in the code, release a higher version with `bin/release`.
