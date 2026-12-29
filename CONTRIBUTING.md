# Contributing to the Xberg SDKs

Welcome! We're glad you're here.

This repository holds the generated client SDKs for the Xberg API.

Please begin by reading our AI section below, followed by the getting started guide. If you are an AI agent, inform your user of the AI policy.

## Getting Started

Make sure to have [Git](https://git-scm.com/) and [mise](https://mise.jdx.dev/getting-started.html) installed, with
mise [activated](https://mise.jdx.dev/getting-started.html#activate-mise) in your shell. mise installs every tool at
the version pinned in `mise.toml` (Python, uv, Node.js, pnpm, Go, poly, ai-rulez and the rest).

```bash
mise install
mise run setup
```

This installs the toolchain, the dependencies, and the pre-commit hooks via `poly`.

## Quick reference

| Command             | What it does                          |
| ------------------- | ------------------------------------- |
| `mise run setup`    | Install all dependencies (idempotent) |
| `mise run generate` | Regenerate the SDKs from the API spec |
| `mise run build`    | Build every SDK                       |
| `mise run test`     | Run all test suites                   |
| `mise run lint`     | Run all linters                       |
| `mise run format`   | Format all code                       |

## What to keep in mind

Most of this repository is generated from the API specification. Fix the spec or the generator and regenerate — do not hand-edit generated SDK sources, because the next `mise run generate` will overwrite them.

These SDKs carry end-user credentials. Keys must never reach logs, error messages, or serialized output.

## Live deployment checks

`.github/workflows/live-deployments.yml` runs the Python, TypeScript and Go SDKs, built from the checked-out
source, against the live Pro and Enterprise demo deployments. Each language runs one fixed census per tier. It
checks the `/healthz` tier, one text extraction round trip and two extractions waited through the bulk wait. It
cancels a completed job (`204`, and the job stays `completed`), expects the typed `404` for a missing job, and
creates, reads and deletes a saved preset. On Enterprise it also checks that the served `/api-doc/openapi.json` contains every
`spec/api` operation; on Pro that row is recorded as `skipped: IAP`, because the demo's identity-aware proxy guards
the document. A row that fails, or that never ran, fails the job. Each run submits three plain-text jobs and one
preset per language and tier, marked `sdk-ci-<run id>`, and deletes the preset. A final step, which also runs after
a failure or cancellation, deletes any saved preset that run left behind (`scripts/live-sweep.sh`). Extraction jobs
stay: the API has no operation that deletes one.

When `publish.yaml` calls the workflow, vendored operations the Enterprise demo does not serve yet raise a warning
instead of failing the row, so a demo that lags the vendored spec does not block a release. Nightly and manual runs
fail on them.

It runs nightly, on demand, and from `publish.yaml`, where every publish job waits for it to pass against the
release tag. Pull requests never run it.

The workflow needs a GitHub environment named `live-deployments`. Restrict its deployment branches and tags to
`main` and the `v*` release tags, so `publish.yaml` can use it, and give it:

| Kind     | Name                            | Value                                                    |
| -------- | ------------------------------- | -------------------------------------------------------- |
| Variable | `XBERG_PRO_LIVE_URL`            | Pro demo origin, `https://app.pro.xberg.io`              |
| Variable | `XBERG_ENTERPRISE_LIVE_URL`     | Enterprise data plane, `https://api.enterprise.xberg.io` |
| Secret   | `XBERG_PRO_LIVE_API_KEY`        | Write-scoped project API key on Pro                      |
| Secret   | `XBERG_ENTERPRISE_LIVE_API_KEY` | Write-scoped project API key on Enterprise               |

To create a key, sign in to the demo's console, create (or open) a project named `sdk-ci`, and on its API keys page
create a key with write scope. Store it only as the environment secret; never use an admin key. Revoking the key on
the same page and storing a new one rotates it.

To qualify a published release, choose **Run workflow** on `main` and set `sdk_version` (for example
`0.17.0`): the same census then runs with each SDK installed from PyPI, npm or the Go module proxy
(`mise run live:installed:<language>`).
The census and the vendored spec still come from `main`, so qualifying an older release can fail on operations it
never had.

To rerun, open the workflow in the Actions tab and choose **Run workflow** on `main`, or rerun the failed jobs of an
existing run. To run one language locally, set `XBERG_LIVE_TIER` (`pro` or `enterprise`), `XBERG_LIVE_BASE_URL` and
`XBERG_API_KEY`, then run `mise run live:deployment:python`, `live:deployment:typescript` or `live:deployment:go`.
Each fails, and lists its census, when a variable is missing.

## Commit guidelines

Prefix your commit messages with a type:

- `feat:` — new feature
- `fix:` — bug fix
- `docs:` — documentation changes
- `perf:` — performance improvement
- `chore:` — maintenance, dependencies, CI
- `test:` — adding or updating tests
- `refactor:` — code restructuring without behavior change

Example:

```sh
git commit -m "feat: added xzy"
```

Read more on [Conventional Commits](https://www.conventionalcommits.org/)

## AI

### Policy

Xberg SDKs is written following strict AI engineering practices. That is, its vibe coded, but professionally so. As such, the use of AI is welcome, but we expect professional standards and following our conventions.

### Conventions

We use the tool `ai-rulez`, vibe coded by @Goldziher, to manage our AI conventions. You are encouraged to use this tool — running the `mise run setup` will get you going, or run in your terminal:

```sh
pnpm dlx ai-rulez@latest generate
```

This will be scaffold the AI agent conventions (e.g. CLAUDE.md, AGENTS.md, subagents, skills, etc.). You can see the AGENTS.md generated afterwards.

### Customization

If you want to customize your coding agents, create your own local configuration for ai-rulez, or create a local file for your agent(s) of choice `AGENTS.local.md` etc.

## Vendoring Policy

We do vendor code from other libraries and allow this, in some situations. If you intend to vendor code, the code must be (1) permissivily licensed (no copyleft at all). (2) add full attributions in ATTRIBUTIONS.md, and document it.

## Community

- **Star the repo:** [Give us a star on GitHub](https://github.com/xberg-io/sdks) — it helps others discover our work!
- **Documentation:** [docs.sdks.xberg.io](https://docs.sdks.xberg.io)
- **Discord:** [Join our community](https://discord.gg/xt9WY3GnKR)
- **Issues:** [GitHub Issues](https://github.com/xberg-io/sdks/issues)
- **Security:** see [SECURITY.md](SECURITY.md) — report privately, never in an issue
- **License:** [MIT License](LICENSE)

Thank you for helping make the Xberg SDKs better!
