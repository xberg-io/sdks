setup() {
  bats_load_library xberg-bats
  xberg_setup
  SCRIPT="$BATS_TEST_DIRNAME/../spec-sync.sh"
}

@test "resolve defaults to main when the event supplies no ref" {
  run env -u PAYLOAD_REF -u PAYLOAD_VERSION "$SCRIPT" resolve
  xberg_assert_status 0
  xberg_assert_github_output "$(printf '%s\n' ref=main version=latest branch=chore/spec-sync-main edition=all)"
}

@test "resolve defaults to main when the manual ref is blank" {
  PAYLOAD_REF='' PAYLOAD_VERSION='' run "$SCRIPT" resolve
  xberg_assert_status 0
  xberg_assert_github_output "$(printf '%s\n' ref=main version=latest branch=chore/spec-sync-main edition=all)"
}

@test "resolve records a release payload and flattens the tag into the branch name" {
  PAYLOAD_REF=pro-v0.4.3 PAYLOAD_VERSION=0.4.3 run "$SCRIPT" resolve
  xberg_assert_status 0
  xberg_assert_github_output "$(printf '%s\n' ref=pro-v0.4.3 version=0.4.3 branch=chore/spec-sync-pro-v0-4-3 edition=pro)"
}

@test "resolve derives the release version for a manual Pro tag sync" {
  run env -u PAYLOAD_VERSION PAYLOAD_REF=pro-v0.5.0 "$SCRIPT" resolve
  xberg_assert_status 0
  xberg_assert_github_output "$(printf '%s\n' ref=pro-v0.5.0 version=0.5.0 branch=chore/spec-sync-pro-v0-5-0 edition=pro)"
}

@test "resolve selects Enterprise planes for a matching release tag" {
  PAYLOAD_REF=enterprise-v0.8.8 PAYLOAD_EDITION=enterprise run "$SCRIPT" resolve
  xberg_assert_status 0
  xberg_assert_github_output "$(printf '%s\n' ref=enterprise-v0.8.8 version=0.8.8 branch=chore/spec-sync-enterprise-v0-8-8 edition=enterprise)"
}

@test "resolve rejects a release edition that does not match the tag" {
  PAYLOAD_REF=pro-v0.8.7 PAYLOAD_EDITION=enterprise run "$SCRIPT" resolve
  xberg_assert_status 1
  xberg_assert_output_contains "edition does not match"
  xberg_assert_file "$GITHUB_OUTPUT" ""
}

@test "resolve rejects a version that disagrees with a release tag" {
  PAYLOAD_REF=enterprise-v0.8.8 PAYLOAD_VERSION=0.8.7 run "$SCRIPT" resolve
  xberg_assert_status 1
  xberg_assert_output_contains "version does not match"
  xberg_assert_file "$GITHUB_OUTPUT" ""
}

@test "repository dispatch requires a canonical Pro or Enterprise tag" {
  for ref in "" main helm-v0.8.8 release/0.10; do
    GITHUB_EVENT_NAME=repository_dispatch PAYLOAD_REF="$ref" run "$SCRIPT" resolve
    xberg_assert_status 1
    xberg_assert_output_contains "requires a Pro or Enterprise release tag"
    xberg_assert_file "$GITHUB_OUTPUT" ""
  done
  GITHUB_EVENT_NAME=repository_dispatch PAYLOAD_REF=pro-v0.8.7 run "$SCRIPT" resolve
  xberg_assert_status 0
  grep -qx 'edition=pro' "$GITHUB_OUTPUT"
}

@test "resolve keeps refs with a slash on one branch segment" {
  PAYLOAD_REF=release/0.10 run "$SCRIPT" resolve
  xberg_assert_status 0
  grep -qx 'branch=chore/spec-sync-release-0-10' "$GITHUB_OUTPUT"
}

@test "resolve rejects a ref that could escape the branch name or a git option" {
  for ref in '../main' '-x' 'a b' 'a;b' '$(id)'; do
    : >"$GITHUB_OUTPUT"
    PAYLOAD_REF="$ref" PAYLOAD_VERSION=1 run "$SCRIPT" resolve
    xberg_assert_status 1
    xberg_assert_output_contains "invalid ref"
    xberg_assert_file "$GITHUB_OUTPUT" ""
  done
}

@test "resolve rejects a version with shell metacharacters" {
  PAYLOAD_VERSION='1.0; rm -rf /' run "$SCRIPT" resolve
  xberg_assert_status 1
  xberg_assert_output_contains "invalid version"
}

@test "sha records the revision git reports for the upstream checkout" {
  xberg_stub git 'printf "%s\n" "$*" >>"$XBERG_TRACE"' 'echo 99a7284230b2df6200fd91795ad8e1cb09c1869a'
  UPSTREAM_DIR=/work/up run "$SCRIPT" sha
  xberg_assert_status 0
  xberg_assert_github_output "sha=99a7284230b2df6200fd91795ad8e1cb09c1869a"
  xberg_assert_trace "-C /work/up rev-parse HEAD"
}

@test "sha refuses output that is not a full revision" {
  xberg_stub git 'echo not-a-sha'
  UPSTREAM_DIR=/work/up run "$SCRIPT" sha
  xberg_assert_status 1
  xberg_assert_output_contains "unexpected revision"
}

@test "sha fails when the upstream checkout is missing" {
  xberg_stub git 'exit 128'
  UPSTREAM_DIR=/work/up run "$SCRIPT" sha
  xberg_assert_status 1
  xberg_assert_output_contains "cannot resolve HEAD"
}

@test "body reports the ref, commit and coverage gaps without failing" {
  cat >"$XBERG_WORK/coverage.txt" <<'TXT'
task: [spec:coverage] uv run python scripts/spec-coverage.py
enterprise  52/84 reached, 1 excluded, 0 tracked as pending
  enterprise: GET /v1/rooms is in the spec, in no client, and not excluded
TXT
  REF=pro-v0.4.3 VERSION=0.4.3 SHA=99a7284230b2df6200fd91795ad8e1cb09c1869a SPEC_SYNC_EDITION=pro \
    COVERAGE_FILE="$XBERG_WORK/coverage.txt" BODY_FILE="$XBERG_WORK/body.md" run "$SCRIPT" body
  xberg_assert_status 0
  grep -qx -- '- edition: `pro`' "$XBERG_WORK/body.md"
  grep -qx -- '- ref: `pro-v0.4.3`' "$XBERG_WORK/body.md"
  grep -qx -- '- commit: `99a7284230b2df6200fd91795ad8e1cb09c1869a`' "$XBERG_WORK/body.md"
  grep -q 'enterprise: GET /v1/rooms is in the spec, in no client' "$XBERG_WORK/body.md"
  grep -q 'enterprise  52/84 reached' "$XBERG_WORK/body.md"
}

@test "body says there are no gaps when the report lists none" {
  printf 'enterprise  84/84 reached, 0 excluded, 0 tracked as pending\n' >"$XBERG_WORK/coverage.txt"
  REF=main VERSION=latest SHA=99a7284230b2df6200fd91795ad8e1cb09c1869a \
    COVERAGE_FILE="$XBERG_WORK/coverage.txt" BODY_FILE="$XBERG_WORK/body.md" run "$SCRIPT" body
  xberg_assert_status 0
  grep -qx 'Spec coverage: no gaps.' "$XBERG_WORK/body.md"
}

@test "body fails when the coverage run crashed and left no tier rows" {
  printf 'Traceback (most recent call last):\nFileNotFoundError: spec\n' >"$XBERG_WORK/coverage.txt"
  REF=a VERSION=1 SHA=b COVERAGE_FILE="$XBERG_WORK/coverage.txt" BODY_FILE="$XBERG_WORK/body.md" run "$SCRIPT" body
  xberg_assert_status 1
  xberg_assert_output_contains "no tier rows"
  xberg_assert_file_absent "$XBERG_WORK/body.md"
}

@test "body fails when the coverage report is missing" {
  REF=a VERSION=1 SHA=b COVERAGE_FILE="$XBERG_WORK/none.txt" BODY_FILE="$XBERG_WORK/body.md" run "$SCRIPT" body
  xberg_assert_status 1
  xberg_assert_output_contains "does not exist"
}

@test "an unknown subcommand is a usage error" {
  run "$SCRIPT" bogus
  xberg_assert_status 1
  xberg_assert_output_contains "usage:"
}
