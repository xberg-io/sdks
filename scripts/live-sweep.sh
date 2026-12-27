#!/usr/bin/env bash
# Delete the saved presets one census run left behind, matched by that run's marker prefix.
set -euo pipefail

: "${XBERG_LIVE_BASE_URL:?is required}"
: "${XBERG_API_KEY:?is required}"
: "${XBERG_LIVE_SWEEP_PREFIX:?is required}"

# An unexpectedly broad prefix would delete other runs' presets.
if [[ ! "$XBERG_LIVE_SWEEP_PREFIX" =~ ^sdk-ci-[A-Za-z0-9]+-[0-9]+-(python|typescript|go)-$ ]]; then
  echo "refusing to sweep with prefix '$XBERG_LIVE_SWEEP_PREFIX'" >&2
  exit 1
fi

base="${XBERG_LIVE_BASE_URL%/}/v1/saved_presets"
page_size=100

# The key goes through stdin so it never appears in a process argument list.
request() {
  printf 'header = "Authorization: Bearer %s"\n' "$XBERG_API_KEY" |
    curl --config - --silent --show-error --fail --retry 2 --max-time 30 "$@"
}

# Collect every match before deleting, so a delete cannot shift a later page.
ids=()
offset=0
while true; do
  page=$(request "$base?limit=$page_size&offset=$offset")
  count=$(jq -er '.presets | arrays | length' <<<"$page")
  matches=$(jq -r --arg prefix "$XBERG_LIVE_SWEEP_PREFIX" \
    '.presets[] | select(.name | startswith($prefix)) | .id' <<<"$page")
  while IFS= read -r id; do
    [[ -n "$id" ]] && ids+=("$id")
  done <<<"$matches"
  ((count == page_size)) || break
  offset=$((offset + page_size))
done

failed=0
for id in ${ids[@]+"${ids[@]}"}; do
  request --request DELETE "$base/$id" >/dev/null || failed=$((failed + 1))
done
echo "swept $((${#ids[@]} - failed)) leftover saved preset(s) matching $XBERG_LIVE_SWEEP_PREFIX"
if ((failed > 0)); then
  echo "failed to delete $failed saved preset(s)" >&2
  exit 1
fi
