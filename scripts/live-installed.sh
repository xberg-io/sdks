#!/usr/bin/env bash
# Run one language's deployment census against the SDK published to its registry, not this checkout.
# Usage: live-installed.sh python|typescript|go, with XBERG_SDK_VERSION, XBERG_LIVE_TIER,
# XBERG_LIVE_BASE_URL and XBERG_API_KEY set. ~keep
set -euo pipefail

language="${1:?usage: live-installed.sh python|typescript|go}"
version="${XBERG_SDK_VERSION:?XBERG_SDK_VERSION is required}"
: "${XBERG_LIVE_TIER:?XBERG_LIVE_TIER is required}"
: "${XBERG_LIVE_BASE_URL:?XBERG_LIVE_BASE_URL is required}"
: "${XBERG_API_KEY:?XBERG_API_KEY is required}"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-+][A-Za-z0-9.+-]+)?$ ]] || {
  echo "live-installed: invalid version '$version'" >&2
  exit 1
}
root="$(cd "$(dirname "$0")/.." && pwd -P)"

# The key stays out of the environment while packages are downloaded and installed. ~keep
api_key="$XBERG_API_KEY"
unset XBERG_API_KEY

require_version() {
  if [[ "$1" != "$version" ]]; then
    echo "live-installed: expected the published $version, got '$1'" >&2
    exit 1
  fi
  echo "live-installed: $language census against the published $version"
}

python_census() {
  local installed python
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  # ~keep Install once, then run that interpreter: `uv run` would resolve again, with the key set.
  # ~keep Only PyPI: an inherited index, find-links, override or config file could serve this version.
  unset "${!UV_@}" "${!PIP_@}"
  uv venv --no-config --no-project "$work/venv"
  python="$work/venv/bin/python"
  uv pip install --no-config --no-sources --default-index https://pypi.org/simple \
    --python "$python" "xberg-io-sdk==$version" ruamel.yaml
  # ~keep -I ignores PYTHONPATH: an import from the checkout would pass the version check.
  installed=$("$python" -I -c 'import xberg_io_sdk as sdk
assert "site-packages" in sdk.__file__, sdk.__file__
print(sdk.__version__)')
  require_version "$installed"
  XBERG_API_KEY="$api_key" "$python" -I "$root/scripts/live-sdk-contracts.py" \
    verify --profile deployment --tier "$XBERG_LIVE_TIER" --base-url "$XBERG_LIVE_BASE_URL"
}

typescript_census() {
  local installed module
  work=$(cd "$(mktemp -d)" && pwd -P)
  trap 'rm -rf -- "$work"' EXIT
  printf '{"private":true}\n' >"$work/package.json"
  # ~keep Only the public registry: a user or global npmrc, or a scoped registry, could serve this
  # version. Flags outrank the environment; the scoped one is needed because it outranks --registry.
  # npm reads npm_config_* in any case, and scoped names are not shell identifiers, so `env -u` them.
  local -a clean=(env)
  local name
  while IFS= read -r name; do
    clean+=(-u "$name")
  done < <(env | sed -n 's/^\([Nn][Pp][Mm]_[Cc][Oo][Nn][Ff][Ii][Gg]_[^=]*\)=.*/\1/p')
  (cd "$work" && "${clean[@]}" npm install --no-audit --no-fund --ignore-scripts \
    --userconfig="$work/user.npmrc" --globalconfig="$work/global.npmrc" \
    --registry=https://registry.npmjs.org/ --@xberg-io:registry=https://registry.npmjs.org/ \
    "@xberg-io/sdk@$version")
  installed=$(node -p 'require(process.argv[1]).version' "$work/node_modules/@xberg-io/sdk/package.json")
  require_version "$installed"
  # ~keep Resolve the bare name from the consumer, so the published exports map is what gets tested.
  # shellcheck disable=SC2016 # the template literals are JavaScript
  module=$(cd "$work" && node --input-type=module -e 'import { fileURLToPath } from "node:url";
const url = import.meta.resolve("@xberg-io/sdk");
if (!fileURLToPath(url).startsWith(`${process.cwd()}/`)) throw new Error(`resolved outside the consumer: ${url}`);
process.stdout.write(url);')
  XBERG_API_KEY="$api_key" XBERG_SDK_MODULE="$module" \
    node "$root/packages/typescript/integration/deployment.mjs"
}

go_census() {
  local module=github.com/xberg-io/sdks/packages/go installed
  # ~keep Two levels below the root, like packages/go, so the census finds ../../spec.
  mkdir -p "$root/.installed"
  work=$(mktemp -d "$root/.installed/go.XXXXXX")
  trap 'rm -rf -- "$work"' EXIT
  cp "$root/packages/go/live_deployment_test.go" "$root/packages/go/live_census_test.go" "$work/"
  cd "$work"
  # ~keep No direct fallback: a tag the module proxy does not serve must fail the qualification. An
  # inherited GONOPROXY, GOPRIVATE, GOFLAGS or `go env -w` setting could route around it. "none" matches
  # no module; an empty value would be replaced by the default.
  export GOWORK=off GOENV=off GOFLAGS='' GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
  export GONOPROXY=none GONOSUMDB=none GOPRIVATE=none
  go mod init consumer.example/installed
  go get "$module@v$version"
  go mod tidy
  installed=$(go list -m -f '{{if not .Replace}}{{.Version}}{{end}}' "$module")
  require_version "${installed#v}"
  XBERG_API_KEY="$api_key" go test -tags live -count=1 -run '^TestLiveDeployment$' -v .
}

case "$language" in
python) python_census ;;
typescript) typescript_census ;;
go) go_census ;;
*)
  echo "live-installed: unknown language '$language'" >&2
  exit 1
  ;;
esac
