#!/usr/bin/env bash
set -euo pipefail
tag=${1:?Expected a chart release tag}
[[ "$tag" =~ ^(konduo|konduo-postgresql)-[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 2
chart=${BASH_REMATCH[1]}
version=$(awk '$1=="version:" {print $2}' "charts/$chart/Chart.yaml")
[[ "$tag" == "$chart-$version" ]] || { echo "Tag and chart version differ" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
CHART=$chart scripts/package-charts.sh "$work"
cd "$work/packages"
export GH_REPO=${GITHUB_REPOSITORY:?Missing repository}
if gh release view "$tag" >/dev/null 2>&1; then
  gh release download "$tag" -D previous
  cmp "previous/$tag.tgz" "$tag.tgz"
  cmp previous/SHA256SUMS SHA256SUMS
else
  gh release create "$tag" --verify-tag --title "$chart $version" \
    --notes "설치 방법과 변경 내역은 [릴리스 문서](https://github.com/$GH_REPO/blob/$tag/CHANGELOG.md)를 확인하세요.

See the [release notes](https://github.com/$GH_REPO/blob/$tag/CHANGELOG.md) for installation and changes." \
    "$tag.tgz" SHA256SUMS
fi
