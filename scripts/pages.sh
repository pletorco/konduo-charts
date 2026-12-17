#!/usr/bin/env bash
# Rebuild the entire index from published chart releases, including older versions.
set -euo pipefail
out=${1:?Expected a new output directory}
mkdir "$out"
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
gh api --paginate 'repos/{owner}/{repo}/releases?per_page=100' \
  --jq '.[] | select(.draft == false and .prerelease == false) | .tag_name' > "$scratch/tags"
while read -r tag; do
  [[ "$tag" =~ ^(konduo|konduo-postgresql)-[0-9]+\.[0-9]+\.[0-9]+$ ]] || continue
  gh release download "$tag" -p "$tag.tgz" -p SHA256SUMS -D "$scratch/$tag"
  (cd "$scratch/$tag"; sha256sum "$tag.tgz" | cmp - SHA256SUMS)
  cp "$scratch/$tag/$tag.tgz" "$out/"
done < "$scratch/tags"
compgen -G "$out/*.tgz" >/dev/null || { echo 'No chart releases' >&2; exit 1; }
helm repo index "$out"
(cd "$out" && sha256sum *.tgz > SHA256SUMS)
cp docs/index.html "$out/"
