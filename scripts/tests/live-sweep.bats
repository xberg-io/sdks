setup() {
  bats_load_library xberg-bats
  xberg_setup
  REPO_ROOT="$(cd "$BATS_TEST_DIRNAME/../.." && pwd -P)"
  mkdir -p "$XBERG_WORK/bin"
  # Answers the list from fixture pages and logs every request URL.
  cat >"$XBERG_WORK/bin/curl" <<'SH'
#!/usr/bin/env bash
cat >/dev/null
url="${!#}"
echo "$*" >>"$XBERG_WORK/curl.log"
if [[ "$*" == *"--request DELETE"* ]]; then
  [[ "$url" == */stuck ]] && exit 22
  exit 0
fi
offset="${url##*offset=}"
cat "$XBERG_WORK/page-$offset.json"
SH
  chmod +x "$XBERG_WORK/bin/curl"
  export XBERG_WORK PATH="$XBERG_WORK/bin:$PATH"
  export XBERG_LIVE_BASE_URL="https://live.example.test/" XBERG_API_KEY="sk-secret"
  export XBERG_LIVE_SWEEP_PREFIX="sdk-ci-42-1-go-"
}

@test "sweeps only this run's presets across every page and keeps the key out of arguments" {
  jq -n '{presets: ([range(99) | {id: "other-\(.)", name: "sdk-ci-42-1-python-preset-x"}]
    + [{id: "mine-1", name: "sdk-ci-42-1-go-preset-a"}])}' >"$XBERG_WORK/page-0.json"
  jq -n '{presets: [{id: "mine-2", name: "sdk-ci-42-1-go-preset-b"},
    {id: "older", name: "sdk-ci-41-1-go-preset-c"}]}' >"$XBERG_WORK/page-100.json"

  run "$REPO_ROOT/scripts/live-sweep.sh"

  xberg_assert_status 0
  [[ "$output" == *"swept 2 leftover saved preset(s)"* ]]
  run grep -c -- "--request DELETE" "$XBERG_WORK/curl.log"
  [ "$output" = "2" ]
  grep -q "DELETE https://live.example.test/v1/saved_presets/mine-1" "$XBERG_WORK/curl.log"
  grep -q "DELETE https://live.example.test/v1/saved_presets/mine-2" "$XBERG_WORK/curl.log"
  run grep -c "sk-secret" "$XBERG_WORK/curl.log"
  [ "$output" = "0" ]
}

@test "deletes nothing when the run left no preset" {
  echo '{"presets": []}' >"$XBERG_WORK/page-0.json"

  run "$REPO_ROOT/scripts/live-sweep.sh"

  xberg_assert_status 0
  [[ "$output" == *"swept 0 leftover"* ]]
}

@test "keeps deleting after a failed delete and then fails" {
  jq -n '{presets: [{id: "stuck", name: "sdk-ci-42-1-go-preset-a"}, {id: "next", name: "sdk-ci-42-1-go-preset-b"}]}' \
    >"$XBERG_WORK/page-0.json"

  run "$REPO_ROOT/scripts/live-sweep.sh"

  [ "$status" -ne 0 ]
  [[ "$output" == *"failed to delete 1 saved preset(s)"* ]]
  grep -q "DELETE https://live.example.test/v1/saved_presets/next" "$XBERG_WORK/curl.log"
}

@test "fails on a list response without presets" {
  echo '{"error": "nope"}' >"$XBERG_WORK/page-0.json"

  run "$REPO_ROOT/scripts/live-sweep.sh"

  [ "$status" -ne 0 ]
}

@test "refuses a prefix that could match other runs" {
  XBERG_LIVE_SWEEP_PREFIX="sdk-ci-" run "$REPO_ROOT/scripts/live-sweep.sh"

  [ "$status" -ne 0 ]
  [ ! -e "$XBERG_WORK/curl.log" ]
}
