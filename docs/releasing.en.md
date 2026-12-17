# Publishing charts

[한국어](releasing.md) · **English**

1. Bump the changed chart's `version` in `Chart.yaml` and update the [release notes](../CHANGELOG.md). Application and chart versions are independent.
2. On Linux with Helm 3.19.0, Python 3, PyYAML, ripgrep, GNU tar, gzip and Task, run `task lint` and `task package:test`. Verify a fresh install.
3. Push a protected tag such as `konduo-X.Y.Z` or `konduo-postgresql-X.Y.Z` on the tested main commit. Each chart has its own tags.
4. **Charts** uploads the package and SHA256SUMS to GitHub Releases. Never replace a published file. Release a new version for changes.
5. **Helm repository** verifies published checksums and rebuilds the GitHub Pages index. It can also be run manually on main. Use GitHub Actions as the Pages source.

Run `helm repo update konduo` and `helm search repo konduo/ --versions` to verify publication.
