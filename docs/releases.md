# Releases

A release is a tag `vX.Y.Z` on `main` with a section in the [changelog](../CHANGELOG.md) and these files on its [page](https://github.com/NishikawaButterfly/energy-investment-lab/releases):

| File | What it is |
| --- | --- |
| `energy_investment_lab-X.Y.Z-py3-none-any.whl` | The package |
| `energy_investment_lab-X.Y.Z.tar.gz` | The source archive of the package, with its tests, sample data and documents |
| `energy-investment-lab-X.Y.Z.cdx.json` | The packages that it needs: a software bill of materials in the CycloneDX format. The list is empty, because the package needs only Python |
| `SHA256SUMS` | The SHA-256 of the other three |

Version 0.2.0 and earlier have none of them. A [workflow](../.github/workflows/release.yml) builds the files from the tagged commit, so they do not depend on anybody's computer.

## Install a release

With the number of the release in place of `X.Y.Z`:

```bash
python -m pip install "https://github.com/NishikawaButterfly/energy-investment-lab/releases/download/vX.Y.Z/energy_investment_lab-X.Y.Z-py3-none-any.whl"
```

The package is not on PyPI, so do not install it from there by its name.

## Check a release

The checksums show that a download is complete:

```bash
sha256sum --check SHA256SUMS
```

They come from the same page as the files, so they do not show who made them. The signed provenance does. With the [GitHub CLI](https://cli.github.com/):

```bash
gh attestation verify energy_investment_lab-X.Y.Z-py3-none-any.whl --repo NishikawaButterfly/energy-investment-lab
```

It passes only if a workflow of this repository built that very file, and it names the workflow and the tag.

## Make a release

1. In a pull request, raise the version in `pyproject.toml` and in `src/investlab/__init__.py`, and give the changelog section its version, date and link. `tests/test_package.py` fails while the three disagree.
2. Merge it, and wait for CI on `main`.
3. Push an annotated tag `vX.Y.Z` on the merge commit. The workflow refuses a tag that is not the version of the package. It installs the package in an empty environment, runs the sample with it, and leaves the files in a draft release.
4. Write the notes of the draft, with what a user of the earlier version has to know, and publish it.

A tag and its files do not change after that. A mistake gets a new version.
