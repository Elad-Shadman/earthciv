#!/usr/bin/env bash
# Pack data/raw/<country>/ into <90 MB chunks on the orphan branch raw-<country>, for cloud agents that cannot reach
# the publishers. Usage: scripts/stage_raw.sh australia|srilanka   (restore steps: docs/PORTS_PLAN.md)
set -euo pipefail
country="$1"
root="$(git rev-parse --show-toplevel)"
src="$root/data/raw/$country"
[ -d "$src" ] || { echo "no $src"; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
tar -C "$root/data/raw" -czf - "$country" | split -b 89m -a 3 - "$work/raw.tar.gz.part-"
(cd "$work" && shasum -a 256 raw.tar.gz.part-* > SHA256SUMS && ls -la)
git -C "$work" init -q -b "raw-$country"
url="$(git -C "$root" remote get-url origin)"
id=(-c user.name="$(git config user.name)" -c user.email="$(git config user.email)" -c http.postBuffer=524288000)
git -C "$work" "${id[@]}" commit -q --allow-empty -m "Raw inputs for the $country edition ($(date -u +%F))"
git -C "$work" "${id[@]}" push -qf "$url" "raw-$country:raw-$country"
# one chunk per commit and push: a single ~0.5 GB push times out on GitHub (HTTP 408)
for f in "$work"/raw.tar.gz.part-* "$work/SHA256SUMS"; do
  git -C "$work" add "$(basename "$f")"
  git -C "$work" "${id[@]}" commit -qm "Add $(basename "$f")"
  git -C "$work" "${id[@]}" push -q "$url" "raw-$country:raw-$country"
  echo "pushed $(basename "$f")"
done
echo "pushed raw-$country"
