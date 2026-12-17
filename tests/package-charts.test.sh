#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
first=$(mktemp -d)
second=$(mktemp -d)
cleanup() { rm -rf "$first" "$second"; }
trap cleanup EXIT HUP INT TERM

# Exercise the common developer and CI umasks. The packager itself must keep
# directory modes out of the package-byte contract.
(umask 0002; "$root/scripts/package-charts.sh" "$first") >/dev/null
(umask 0022; "$root/scripts/package-charts.sh" "$second") >/dev/null
for chart in konduo konduo-postgresql; do
  version=$(awk -F': *' '$1 == "version" { print $2; exit }' "$root/charts/$chart/Chart.yaml" | tr -d '\"')
  cmp "$first/packages/$chart-$version.tgz" "$second/packages/$chart-$version.tgz"
done
cmp "$first/packages/SHA256SUMS" "$second/packages/SHA256SUMS"
app_version=$(awk -F': *' '$1 == "version" { print $2; exit }' "$root/charts/konduo/Chart.yaml")
tar -xOf "$first/packages/konduo-$app_version.tgz" konduo/scripts/prepare-secrets.sh \
  | cmp - "$root/charts/konduo/scripts/prepare-secrets.sh"
test "$(wc -l < "$first/packages/SHA256SUMS")" -eq 2
tar -xOf "$first/packages/konduo-$app_version.tgz" konduo/scripts/install.sh \
  | cmp - "$root/charts/konduo/scripts/install.sh"
printf 'deterministic chart packaging tests passed\n'
