setup() {
  bats_load_library xberg-bats
  xberg_setup
  REPO_ROOT="$(cd "$BATS_TEST_DIRNAME/../.." && pwd -P)"
}

@test "enterprise wrapper preserves argument boundaries" {
  xberg_stub uv 'printf "<%s>\n" "$@"'
  run bash "$REPO_ROOT/scripts/enterprise-stack.sh" --tier pro 'two words'
  xberg_assert_status 0
  xberg_assert_output "$(printf '<%s>\n' run --project "$REPO_ROOT" python "$REPO_ROOT/scripts/enterprise-stack.py" --tier pro 'two words')"
}

@test "Pro contract wrapper forwards URL and reports uv failures" {
  xberg_stub_trace uv
  run bash "$REPO_ROOT/scripts/pro-contract-check.sh" https://example.test
  xberg_assert_status 0
  xberg_assert_trace "uv run --project $REPO_ROOT python $REPO_ROOT/scripts/live-sdk-contracts.py verify --tier pro --base-url https://example.test"
  xberg_stub_exit uv 29
  run bash "$REPO_ROOT/scripts/pro-contract-check.sh"
  xberg_assert_status 29
}

@test "Pro project key requires an explicit operator credential" {
  xberg_stub uv 'printf must-not-run; exit 99'
  run env -u XBERG_ADMIN_KEY bash "$REPO_ROOT/scripts/pro-project-key.sh"
  xberg_assert_status 1
  xberg_assert_output_contains 'XBERG_ADMIN_KEY is required'
  [[ "$output" != *must-not-run* ]]
}

@test "Pro project key forwards credential in environment and defaults its URL" {
  xberg_stub uv 'test "${XBERG_ADMIN_KEY:-}" = fixture-operator || exit 78; printf "<%s>\n" "$@"'
  run env XBERG_ADMIN_KEY=fixture-operator bash "$REPO_ROOT/scripts/pro-project-key.sh"
  xberg_assert_status 0
  xberg_assert_output "$(printf '<%s>\n' run --project "$REPO_ROOT" python "$REPO_ROOT/scripts/live-sdk-contracts.py" pro-key --base-url http://127.0.0.1:8080)"
}

@test "TypeScript generation keeps all three schemas separate before alignment" {
  mkdir -p "$XBERG_WORK/packages/typescript/scripts"
  cp "$REPO_ROOT/packages/typescript/scripts/generate.sh" "$XBERG_WORK/packages/typescript/scripts/"
  xberg_stub_trace pnpm
  xberg_stub_trace node
  run bash "$XBERG_WORK/packages/typescript/scripts/generate.sh"
  xberg_assert_status 0
  expected=""
  for schema in api pro backend; do
    expected+="pnpm exec openapi-typescript $XBERG_WORK/spec/$schema/openapi.yaml -o $XBERG_WORK/packages/typescript/src/_generated/$schema.d.ts --empty-objects-unknown"$'\n'
  done
  expected+="node $XBERG_WORK/packages/typescript/scripts/align-generated.mjs $XBERG_WORK/packages/typescript/src/_generated"
  xberg_assert_trace "$expected"
}

@test "TypeScript generation does not align after code generation fails" {
  xberg_stub_exit pnpm 32
  xberg_stub_trace node
  mkdir -p "$XBERG_WORK/packages/typescript/scripts"
  cp "$REPO_ROOT/packages/typescript/scripts/generate.sh" "$XBERG_WORK/packages/typescript/scripts/"
  run bash "$XBERG_WORK/packages/typescript/scripts/generate.sh"
  xberg_assert_status 32
  xberg_assert_trace_empty
}

archive_fixture() {
  mkdir -p "$XBERG_WORK/archive/packages/go/testdata/public-v0.8.0"
  for file in generated_api.go generated_pro.go generated_backend.go; do
    printf 'package xberg\n' >"$XBERG_WORK/archive/packages/go/$file"
  done
  for ((i = 0; i < ${1:-720}; i++)); do
    printf '_ xberg.Type\n'
  done >"$XBERG_WORK/archive/packages/go/testdata/public-v0.8.0/contract.go"
  export SDK_ARCHIVE="$XBERG_WORK/sdk.tar"
  tar -cf "$SDK_ARCHIVE" -C "$XBERG_WORK/archive" packages
  xberg_stub git 'if [ "$1" = rev-parse ]; then printf "%s\n" "$REPO_ROOT"; else cat "$SDK_ARCHIVE"; fi'
  export REPO_ROOT
  xberg_stub go 'printf "%s:%s\n" "$GOWORK" "$*" >>"$XBERG_TRACE"'
}

@test "Go package consumer uses committed sources with workspace resolution disabled" {
  archive_fixture
  run bash "$REPO_ROOT/packages/go/test-package.sh"
  xberg_assert_status 0
  xberg_assert_output_contains 'expected 720, actual 720'
  mapfile -t calls <"$XBERG_TRACE"
  [ "${#calls[@]}" -eq 4 ]
  [ "${calls[0]}" = 'off:mod init consumer.example/sdk' ]
  [[ "${calls[1]}" == off:mod\ edit\ -replace\ github.com/xberg-io/sdks/packages/go=*'/sdk' ]]
  [ "${calls[2]}" = 'off:mod tidy' ]
  [ "${calls[3]}" = 'off:build ./...' ]
}

@test "Go package consumer rejects an incomplete public contract before building" {
  archive_fixture 719
  run bash "$REPO_ROOT/packages/go/test-package.sh"
  xberg_assert_status 1
  xberg_assert_output_contains 'expected 720, actual 719'
  [ "$(wc -l <"$XBERG_TRACE" | tr -d ' ')" -eq 2 ]
}

@test "shared helper sync checks pinned bytes and rejects content drift" {
  xberg_stub_curl_file "$BATS_TEST_DIRNAME/lib/xberg-bats/load.bash"
  export BATS_LIB_REF=d922e0d1126e82b39b2eb8d3be899d7fe7345190
  export BATS_LIB_DEST="$XBERG_WORK/lib"
  run bash "$REPO_ROOT/scripts/sync-bats-lib.sh" sync
  xberg_assert_status 0
  run bash "$REPO_ROOT/scripts/sync-bats-lib.sh" --check
  xberg_assert_status 0
  printf 'changed\n' >>"$BATS_LIB_DEST/load.bash"
  run bash "$REPO_ROOT/scripts/sync-bats-lib.sh" --check
  xberg_assert_status 1
  xberg_assert_output_contains 'has drifted'
}

@test "Go generation does not invent a schema the upstream spec no longer declares" {
  mkdir -p "$XBERG_WORK/spec/api" "$XBERG_WORK/packages/go"
  printf 'components:\n  schemas:\n    PresignDocumentInput:\n      type: object\n' >"$XBERG_WORK/spec/api/openapi.yaml"
  export CAPTURE="$XBERG_WORK/derived.yaml"
  xberg_stub go 'if [ "$4" = oapi-codegen-api.yaml ]; then cp "$5" "$CAPTURE"; fi'
  cd "$XBERG_WORK/packages/go"
  run env MISE_CONFIG_ROOT="$XBERG_WORK" bash "$REPO_ROOT/mise-tasks/go/generate.sh"
  xberg_assert_status 0
  run yq -r '.components.schemas | keys | join(" ")' "$CAPTURE"
  xberg_assert_output 'PresignDocumentInput'
}

@test "installed census refuses to run without a published version" {
  xberg_stub uv 'printf must-not-run; exit 99'
  run env -u XBERG_SDK_VERSION bash "$REPO_ROOT/scripts/live-installed.sh" python
  xberg_assert_status 1
  xberg_assert_output_contains 'XBERG_SDK_VERSION is required'
}

@test "Go generation applies all three compatibility transforms to the schemas upstream declares" {
  mkdir -p "$XBERG_WORK/spec/api" "$XBERG_WORK/packages/go"
  cat >"$XBERG_WORK/spec/api/openapi.yaml" <<'YAML'
components:
  schemas:
    LlmConfig:
      allOf:
        - type: object
          properties:
            api_key:
              type: string
        - oneOf:
            - type: object
    PresignDocumentVersionInput:
      type: object
YAML
  export CAPTURE="$XBERG_WORK/derived.yaml"
  xberg_stub go 'if [ "$4" = oapi-codegen-api.yaml ]; then cp "$5" "$CAPTURE"; fi'
  cd "$XBERG_WORK/packages/go"
  run env MISE_CONFIG_ROOT="$XBERG_WORK" bash "$REPO_ROOT/mise-tasks/go/generate.sh"
  xberg_assert_status 0
  run yq -o=json -I=0 '.components.schemas' "$CAPTURE"
  xberg_assert_output '{"LlmConfig":{"type":"object","properties":{"api_key":{"type":"string","x-go-type-skip-optional-pointer":true}}},"PresignDocumentVersionInput":{"type":"object","x-go-name":"PresignDocumentInput"}}'
}

installed_census() {
  run env ${EXTRA_ENV:+"$EXTRA_ENV"} XBERG_SDK_VERSION="$1" XBERG_LIVE_TIER=pro XBERG_LIVE_BASE_URL=https://example.test \
    XBERG_API_KEY=fixture bash "${3:-$REPO_ROOT}/scripts/live-installed.sh" "$2"
}

@test "installed census rejects a malformed version before running any tool" {
  xberg_stub uv 'printf must-not-run; exit 99'
  for version in v0.17.0 0.17 latest '0.17.0 --index-url=x'; do
    installed_census "$version" python
    xberg_assert_status 1
    xberg_assert_output "live-installed: invalid version '$version'"
  done
}

# `uv venv` leaves a stub interpreter behind; only the census run may see the key.
stub_python_tools() {
  export STUB_VERSION="$1"
  cat >"$XBERG_WORK/python-stub" <<'SH'
#!/usr/bin/env bash
if [ "$2" = -c ]; then
  test -z "${XBERG_API_KEY:-}" || exit 78
  printf '%s\n' "$STUB_VERSION"
else
  printf 'census key=%s flags=%s script=%s\n' "$XBERG_API_KEY" "$1" "${2##*/}"
fi
SH
  chmod +x "$XBERG_WORK/python-stub"
  # Inherited settings that would install from somewhere other than PyPI.
  export UV_INDEX_URL=https://evil.test UV_DEFAULT_INDEX=https://evil.test UV_INDEX=https://evil.test
  export UV_EXTRA_INDEX_URL=https://evil.test UV_FIND_LINKS=/evil UV_OVERRIDE=/evil PIP_INDEX_URL=https://evil.test
  xberg_stub uv 'test -z "${XBERG_API_KEY:-}" || exit 78
  inherited=$(compgen -e | grep -E "^(UV|PIP)_" || true)
  test -z "$inherited" || { echo "inherited: $inherited"; exit 77; }
  case " $* " in *" --no-config "*) ;; *) exit 76 ;; esac
  case "$1" in
    venv) mkdir -p "${!#}/bin" && cp "$XBERG_WORK/python-stub" "${!#}/bin/python" ;;
    pip)
      case " $* " in *" --default-index https://pypi.org/simple "*) ;; *) exit 75 ;; esac
      printf "uv %s\n" "$*" ;;
    *) exit 79 ;;
  esac'
}

@test "installed Python census rejects a package of another version before using the key" {
  stub_python_tools 0.16.0
  installed_census 0.17.0 python
  xberg_assert_status 1
  xberg_assert_output_contains "expected the published 0.17.0, got '0.16.0'"
  [[ "$output" != *"census key="* ]]
}

@test "installed Python census installs once and gives the key only to the census" {
  stub_python_tools 0.17.0
  installed_census 0.17.0 python
  xberg_assert_status 0
  xberg_assert_output_contains 'xberg-io-sdk==0.17.0 ruamel.yaml'
  [ "$(grep -c '^uv pip ' <<<"$output")" -eq 1 ]
  xberg_assert_output_contains 'census key=fixture flags=-I script=live-sdk-contracts.py'
}

# Answers the version probe and the bare-name resolution; anything else is the census itself.
stub_typescript_tools() {
  export STUB_VERSION="$1"
  # Inherited settings that would install from somewhere other than the public registry.
  export npm_config_registry=https://evil.test NPM_CONFIG_REGISTRY=https://evil.test npm_config_userconfig=/evil
  export Npm_Config_Registry=https://evil.test
  # Not a shell identifier, so only `env` can set it.
  EXTRA_ENV='nPm_CoNfIg_@xberg-io:registry=https://evil.test'
  xberg_stub npm 'test -z "${XBERG_API_KEY:-}" || exit 78
  inherited=$(env | grep -iE "^npm_config_" || true)
  test -z "$inherited" || { echo "inherited: $inherited"; exit 77; }
  for flag in --registry=https://registry.npmjs.org/ --@xberg-io:registry=https://registry.npmjs.org/ \
    "--userconfig=$PWD/user.npmrc" "--globalconfig=$PWD/global.npmrc"; do
    case " $* " in *" $flag "*) ;; *) echo "missing $flag"; exit 76 ;; esac
  done
  printf "npm %s\n" "$1"'
  xberg_stub node 'case "$1" in
    -p) test -z "${XBERG_API_KEY:-}" || exit 78; printf "%s\n" "$STUB_VERSION" ;;
    --input-type=module) test -z "${XBERG_API_KEY:-}" || exit 78; printf "file:///consumer/sdk.js" ;;
    *) printf "census key=%s module=%s\n" "$XBERG_API_KEY" "$XBERG_SDK_MODULE" ;;
  esac'
}

@test "installed TypeScript census rejects a package of another version" {
  stub_typescript_tools 0.16.0
  installed_census 0.17.0 typescript
  xberg_assert_status 1
  xberg_assert_output_contains "expected the published 0.17.0, got '0.16.0'"
  [[ "$output" != *"census key="* ]]
}

@test "installed TypeScript census runs the resolved package with the key" {
  stub_typescript_tools 0.17.0
  installed_census 0.17.0 typescript
  xberg_assert_status 0
  xberg_assert_output_contains 'census key=fixture module=file:///consumer/sdk.js'
  [ "$(grep -c '^npm install$' <<<"$output")" -eq 1 ]
}

# The Go census writes under the root it runs from, so it runs from a copy.
stub_go_tool() {
  export STUB_VERSION="$1"
  mkdir -p "$XBERG_WORK/root/scripts" "$XBERG_WORK/root/packages/go"
  cp "$REPO_ROOT/scripts/live-installed.sh" "$XBERG_WORK/root/scripts/"
  touch "$XBERG_WORK/root/packages/go/live_deployment_test.go" "$XBERG_WORK/root/packages/go/live_census_test.go"
  # Inherited settings that would fetch from the source or skip the checksum database.
  export GONOPROXY='*' GOPRIVATE='*' GONOSUMDB='*' GOSUMDB=off GOFLAGS=-insecure GOENV=/nonexistent
  xberg_stub go 'test "$GOPROXY" = https://proxy.golang.org || exit 77
  test "$GONOPROXY $GOPRIVATE $GONOSUMDB" = "none none none" || exit 76
  test "$GOSUMDB $GOENV ${GOFLAGS-unset}" = "sum.golang.org off " || exit 75
  case "$1" in
    list) printf "%s" "$STUB_VERSION" ;;
    test) printf "census key=%s\n" "$XBERG_API_KEY" ;;
    *) test -z "${XBERG_API_KEY:-}" || exit 78 ;;
  esac'
}

@test "installed Go census rejects another module version" {
  stub_go_tool v0.16.0
  installed_census 0.17.0 go "$XBERG_WORK/root"
  xberg_assert_status 1
  xberg_assert_output_contains "expected the published 0.17.0, got '0.16.0'"
  [[ "$output" != *"census key="* ]]
}

@test "installed Go census rejects a replaced module, which reports no version" {
  stub_go_tool ''
  installed_census 0.17.0 go "$XBERG_WORK/root"
  xberg_assert_status 1
  xberg_assert_output_contains "expected the published 0.17.0, got ''"
  [[ "$output" != *"census key="* ]]
}

@test "installed Go census runs from the module proxy with the key" {
  stub_go_tool v0.17.0
  installed_census 0.17.0 go "$XBERG_WORK/root"
  xberg_assert_status 0
  xberg_assert_output_contains 'census key=fixture'
}
