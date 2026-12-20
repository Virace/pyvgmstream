#!/usr/bin/env bash
# 标签构建沿用发布检查选出的上一版。手动构建用同一产品已发布的最高正式版本。
set -euo pipefail
case "$1" in
  python) prefix=v; pattern='pyvgmstream-*-cp315-cp315-manylinux*x86_64.whl' ;;
  web) prefix=web-v; pattern='vgmstream-lite-*.tgz' ;;
  *) exit 2 ;;
esac

tag="$PREVIOUS_TAG"
if [[ "$GITHUB_EVENT_NAME" == workflow_dispatch ]]; then
  tag="$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases" \
    --jq '.[] | select(.draft == false and .prerelease == false) | .tag_name' |
    sed -nE "/^${prefix}[0-9]+[.][0-9]+[.][0-9]+$/p" | sort -V | tail -1)"
fi
if [[ -z "$tag" && "$1" == web ]]; then
  echo "No earlier Web release. Checking indexed seeks against linear seeks."
  exit 0
fi
[[ "$tag" =~ ^${prefix}[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Missing or invalid baseline: $tag" >&2; exit 1; }
echo "Benchmark baseline: $tag"
gh release download "$tag" --repo "$GITHUB_REPOSITORY" --pattern "$pattern" --dir "$RUNNER_TEMP/baseline"
