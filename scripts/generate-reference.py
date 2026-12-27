#!/usr/bin/env python3
"""Generate the per-language API reference for docs-site from the client sources.

The reference is generated, not hand-written, for the same reason the specs are
vendored rather than retyped: a hand-maintained list of 60-odd methods drifts
the first time one is added. `.textlintignore` excludes `reference/**` because
of this.

Run via `mise run docs:reference`.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs-site/src/content/docs/reference"

# Method name -> the area it belongs to. Ordering here is the ordering on the page.
GROUPS: list[tuple[str, str, list[str]]] = [
    (
        "Extraction",
        "Submit documents and wait for results.",
        [
            "extract",
            "extract_batch",
            "extract_keyed",
            "register_extraction_document",
            "reserve_registered_extraction_attempt",
            "get_registered_extraction_attempt",
            "register_extraction_document_with_attempt",
            "extract_and_wait",
        ],
    ),
    (
        "Jobs",
        "Poll, read, page through and cancel extraction jobs.",
        [
            "list_jobs",
            "get_job",
            "get_job_result",
            "get_job_page",
            "get_job_page_inventory",
            "get_job_page_inventory_for_project",
            "cancel_job",
            "wait_for_job",
            "wait_for_jobs",
            "audit",
        ],
    ),
    (
        "Crawl",
        "Crawl job events on supported deployments of both tiers.",
        ["stream_crawl_events"],
    ),
    ("Presets", "The curated preset registry, served by both tiers.", ["presets", "get_preset", "get_preset_sample"]),
    (
        "Saved presets",
        "Project-scoped presets you create and update.",
        ["list_saved_presets", "create_saved_preset", "get_saved_preset", "update_saved_preset", "delete_saved_preset"],
    ),
    (
        "Preset suggestions",
        "Model discovery, saved preset baselines, and draft suggestions on enabled deployments.",
        ["list_preset_suggestion_models", "get_saved_preset_suggestion_baseline", "suggest_preset"],
    ),
    (
        "RAG",
        "Collections, documents and retrieval.",
        [
            "list_rag_collections",
            "create_rag_collection",
            "get_rag_collection",
            "delete_rag_collection",
            "add_rag_documents",
            "delete_rag_documents",
            "reindex_rag_document",
            "rag_retrieve",
            "rag_ranked_full_text_availability",
            "rag_retrieve_ranked_full_text",
            "rag_ranked_full_text_documents_availability",
            "rag_retrieve_ranked_full_text_documents",
            "migrate_rag_embeddings",
            "get_rag_migration_job",
            "get_rag_job",
            "create_rag_lexical_document",
            "get_rag_lexical_job",
            "get_rag_config",
            "set_rag_config",
        ],
    ),
    (
        "Auto-tune",
        "Tuning jobs and their results.",
        [
            "submit_auto_tune",
            "list_auto_tune_jobs",
            "get_auto_tune_status",
            "get_auto_tune_result",
            "get_auto_tune_capabilities",
            "promote_auto_tune_profile",
            "delete_auto_tune_job",
        ],
    ),
    (
        "Tuning profiles",
        "Profiles promoted from auto-tune runs.",
        ["list_tuning_profiles", "get_tuning_profile", "delete_tuning_profile"],
    ),
    (
        "Documents and lineage",
        "Project documents on both tiers and document history on Enterprise.",
        ["list_documents", "get_document", "versions", "list_document_versions", "diff", "get_diff_job"],
    ),
    (
        "Data rooms",
        "Room management and grants on both tiers, with edition-specific publication and sharing.",
        [
            "list_rooms",
            "list_pro_rooms",
            "create_room",
            "get_room",
            "update_room",
            "delete_room",
            "restore_room",
            "restore_observed_room",
            "list_room_items",
            "add_room_item",
            "reorder_room_items",
            "remove_room_item",
            "remove_room_item_at_revision",
            "get_room_item_content",
            "get_pro_room_item_content",
            "download_room_item",
            "get_room_item_page",
            "list_room_members",
            "list_room_eligible_members",
            "add_room_member",
            "change_room_member_role",
            "remove_room_member",
            "transfer_room_ownership",
            "leave_room",
            "list_room_links",
            "set_room_link_access",
            "create_room_link",
            "revoke_room_link",
            "accept_room_link",
            "list_room_invitations",
            "create_room_invitation",
            "revoke_room_invitation",
            "preview_room_invitation",
            "accept_room_invitation",
            "get_room_signed_original_policy",
            "set_room_signed_original_policy",
            "get_room_publication",
            "set_room_publication",
            "get_pro_room_publication",
            "set_pro_room_publication",
            "approve_pro_room_publication",
            "get_pro_public_room",
            "list_pro_public_room_items",
            "get_public_room",
            "list_public_room_items",
            "get_public_room_item_content",
            "download_public_room_item",
        ],
    ),
    (
        "Project extraction defaults",
        "Read, replace or clear the extraction defaults used by Enterprise projects.",
        ["get_project_extraction_config", "set_project_extraction_config", "clear_project_extraction_config"],
    ),
    (
        "Enrich",
        (
            "Submit enrichment jobs and poll for results in Xberg Pro and Enterprise. "
            "Available stages depend on the edition and deployment configuration. "
            "Standalone text redaction is available on supported deployments."
        ),
        [
            "submit_enrich",
            "get_enrich_status",
            "get_classification_capabilities",
            "get_captioning_capabilities",
            "get_text_redaction_capabilities",
            "redact_text",
        ],
    ),
    (
        "Uploads and usage",
        "Upload staging and metering on both tiers.",
        [
            "presign_upload",
            "confirm_upload",
            "presign_upload_typed",
            "confirm_upload_typed",
            "usage",
            "list_extraction_events",
        ],
    ),
    (
        "Control plane",
        "Pro projects, keys, integrations, and project invitations.",
        [
            "list_projects",
            "create_project",
            "pro_get_project",
            "pro_update_project",
            "pro_delete_project",
            "pro_list_members",
            "pro_remove_member",
            "pro_list_project_roles",
            "pro_create_project_role",
            "pro_create_role_bound_api_key",
            "pro_list_invitations",
            "pro_get_invitation_capabilities",
            "pro_invite_user",
            "pro_revoke_invitation",
            "pro_accept_invitation",
            "list_api_keys",
            "create_api_key",
            "revoke_api_key",
            "list_integrations",
            "create_integration",
            "get_integration",
            "delete_integration",
            "connect_integration",
            "disconnect_integration",
            "list_integration_documents",
            "fetch_integration_document",
        ],
    ),
    (
        "Enterprise control plane",
        "All backend operations use the configured control-plane origin and credential.",
        [
            "delete_account",
            "get_auth_config",
            "get_user_profile",
            "update_user_profile",
            "backend_login",
            "rebind_session_project",
            "healthz",
            "readyz",
            "accept_invitation",
            "oauth_callback",
            "backend_list_projects",
            "backend_create_project",
            "get_project",
            "delete_project",
            "update_project",
            "get_analytics",
            "backend_list_api_keys",
            "backend_create_api_key",
            "backend_revoke_api_key",
            "regenerate_api_key",
            "list_project_audit",
            "backend_list_integrations",
            "backend_create_integration",
            "backend_get_integration",
            "backend_delete_integration",
            "oauth_connect",
            "backend_disconnect_integration",
            "backend_list_integration_documents",
            "backend_fetch_integration_document",
            "backend_get_integration_sync",
            "backend_set_integration_sync",
            "list_invitations",
            "invite_user",
            "revoke_invitation",
            "leave_project",
            "list_members",
            "remove_member",
            "update_member_role",
            "assign_project_role",
            "backend_get_rag_config",
            "backend_set_rag_config",
            "list_project_roles",
            "create_project_role",
            "get_project_role",
            "update_project_role",
            "delete_project_role",
            "list_saml_domains",
            "create_saml_domain",
            "verify_saml_domain",
            "list_saml_providers",
            "create_saml_provider",
            "update_saml_provider",
            "delete_saml_provider",
            "sandbox_extract",
            "list_scim_connections",
            "create_scim_connection",
            "list_scim_admin_groups",
            "replace_scim_group_roles",
            "rotate_scim_connection_secret",
            "get_usage",
            "list_webhooks",
            "create_webhook",
            "delete_webhook",
            "update_webhook",
            "list_webhook_deliveries",
            "retry_webhook_delivery",
            "test_webhook",
            "public_sandbox_extract",
        ],
    ),
    ("Enterprise health", "Enterprise liveness and feature availability.", ["enterprise_healthz"]),
    ("Pro health", "Pro liveness and coarse license/capability state.", ["pro_healthz"]),
    ("Auth", "Pro-only session and configuration reads.", ["auth_config", "login"]),
    (
        "Client accessors",
        "Read back what the client was configured with. Go only; the other two expose these as properties.",
        ["base_url", "control_plane_base_url", "http_client", "target"],
    ),
]

ACCESSOR_BLURB = "Read back what the client was configured with. Go only; the other two expose these as properties."

TS_NOT_METHODS = frozenset({"constructor", "if", "for", "while", "switch", "catch", "return"})

PY_CLIENT = ROOT / "packages/python/src/xberg_io_sdk/client.py"
TS_CLIENT = ROOT / "packages/typescript/src/client.ts"
GO_DIR = ROOT / "packages/go"


def python_methods() -> dict[str, str]:
    """Public sync-class method -> first docstring line."""
    text = PY_CLIENT.read_text()
    start = text.index("class XbergClient")
    end = text.index("class AsyncXbergClient")
    body = text[start:end]
    out: dict[str, str] = {}
    for match in re.finditer(r"^    def ([a-z][a-z0-9_]*)\(", body, re.MULTILINE):
        name = match.group(1)
        if name.startswith("_"):
            continue
        doc = re.search(r'"""(.+?)(?:\n|""")', body[match.end() :], re.DOTALL)
        out[name] = doc.group(1).strip() if doc else ""
    return out


def ts_methods() -> dict[str, str]:
    """Public TypeScript client method -> its first JSDoc line."""
    text = TS_CLIENT.read_text()
    private = set(re.findall(r"^  private (?:async )?([a-z][A-Za-z0-9]*)", text, re.MULTILINE))
    out: dict[str, str] = {}
    for match in re.finditer(r"^  (?:public )?(?:async )?([a-z][A-Za-z0-9]*)\s*(?:<[^>]*>)?\(", text, re.MULTILINE):
        name = match.group(1)
        # `if (`, `for (` and friends match the same shape as a method header at
        # this indent, so they have to be excluded by name.
        if name in private or name in TS_NOT_METHODS:
            continue
        preceding = text[: match.start()].rstrip()
        doc = ""
        if preceding.endswith("*/"):
            block = preceding[preceding.rindex("/**") :]
            lines = [ln.strip().lstrip("*").strip() for ln in block.splitlines()[1:-1]]
            doc = next((ln for ln in lines if ln), "")
        out[name] = doc
    return out


def go_methods() -> dict[str, str]:
    """Exported Go `*Client` method -> its first doc-comment sentence."""
    out: dict[str, str] = {}
    for path in sorted(GO_DIR.glob("*.go")):
        if path.name.endswith("_test.go") or path.name.startswith("generated_"):
            continue
        text = path.read_text()
        for match in re.finditer(r"^func \(c \*Client\) ([A-Z][A-Za-z0-9]*)\(", text, re.MULTILINE):
            name = match.group(1)
            preceding = text[: match.start()].rstrip().splitlines()
            doc = ""
            comment: list[str] = []
            for line in reversed(preceding):
                if line.startswith("//"):
                    comment.append(line[2:].strip())
                else:
                    break
            if comment:
                doc = " ".join(reversed(comment)).split(". ")[0]
            out[name] = doc
    return out


def snake_to_camel(name: str) -> str:
    """`get_job_result` -> `getJobResult`, the TypeScript spelling."""
    head, *rest = name.split("_")
    return head + "".join(p.title() for p in rest)


def snake_to_pascal(name: str) -> str:
    """`get_job_result` -> `GetJobResult`, the Go spelling, honouring Go initialisms."""
    special = {"oauth": "OAuth", "api": "API", "id": "ID", "json": "JSON", "rag": "Rag", "url": "URL", "http": "HTTP"}
    if name.startswith("backend_"):
        special["rag"] = "RAG"
    parts = [special.get(p, p.title()) for p in name.split("_")]
    return "".join(parts)


LANGS = {
    "python": ("Python", "xberg_io_sdk", python_methods, lambda n: n),
    "typescript": ("TypeScript", "@xberg-io/sdk", ts_methods, snake_to_camel),
    "go": ("Go", "github.com/xberg-io/sdks/packages/go", go_methods, snake_to_pascal),
}


# Python alone needs an explicit teardown: httpx holds a connection pool, while
# `fetch` and `http.Client` need none. Go alone reads its configuration back
# through methods, where Python and TypeScript expose plain attributes. Go also
# keeps PresignUpload/ConfirmUpload returning json.RawMessage for existing
# callers and adds typed twins, where the other two return decoded values from
# the one method. ListProRooms is such a twin of ListRooms, whose Enterprise type drops Pro's cursor. Every other name must exist in all three.
LANGUAGE_LOCAL = {
    "python": {"close", "aclose"},
    "typescript": set(),
    "go": {
        "BaseURL",
        "ControlPlaneBaseURL",
        "HTTPClient",
        "Target",
        "PresignUploadTyped",
        "ConfirmUploadTyped",
        "ListProRooms",
        "GetJobPageInventoryForProject",
        "RegisterExtractionDocumentWithAttempt",
    },
}


def parity_failures() -> list[str]:
    """Report every public method that is not present in all three languages.

    `render` skips a canonical name it cannot find, so a method dropped from one
    language used to vanish from that page with no error — divergence recorded as
    documentation instead of caught as a defect. It happened: Go shipped
    `DeleteDocuments` while Python and TypeScript shipped `delete_rag_documents`,
    and all three pages rendered cleanly.
    """
    sets = {lang: set(collect()) - LANGUAGE_LOCAL[lang] for lang, (_, _, collect, _) in LANGS.items()}
    canonical = sets["python"]
    problems: list[str] = []
    for lang, (_, _, _, transform) in LANGS.items():
        if lang == "python":
            continue
        expected = {transform(name) for name in canonical}
        problems.extend(f"{lang}: missing {name}" for name in sorted(expected - sets[lang]))
        problems.extend(f"{lang}: has {name}, absent from Python" for name in sorted(sets[lang] - expected))
    return problems


def render(lang: str) -> str:
    """Render one language's reference page."""
    label, package, collect, transform = LANGS[lang]
    found = collect()
    # Only Python ships a second, mirrored client; saying so on the TypeScript
    # and Go pages was Python boilerplate leaking across all three.
    mirror_note = (
        " Every method below is on the client; the async client mirrors the sync one method for method."
        if lang == "python"
        else " Every method below is on the client."
    )
    lines = [
        "---",
        f"title: {label} API reference",
        f"description: Every public method on the {label} client, grouped by area.",
        "---",
        "",
        "<!-- Generated by scripts/generate-reference.py — do not edit. -->",
        "<!-- Regenerate with `mise run docs:reference`. -->",
        "",
        f"Package `{package}`.{mirror_note}",
        "",
    ]
    covered: set[str] = set()
    for title, blurb, members in GROUPS:
        rows = []
        for canonical in members:
            name = transform(canonical)
            if name not in found:
                continue
            covered.add(name)
            doc = found[name].replace("|", "\\|")
            rows.append(f"| `{name}` | {doc} |")
        if not rows:
            continue
        lines += [f"## {title}", "", blurb, "", "| Method | Description |", "| --- | --- |", *rows, ""]
    leftover = sorted(set(found) - covered - {"close", "aclose", "to_dict"})
    if leftover:
        lines += ["## Other", "", "| Method | Description |", "| --- | --- |"]
        lines += [f"| `{n}` | {found[n]} |" for n in leftover]
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    """Write every language's reference page."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check reference content without writing")
    args = parser.parse_args()
    failures = parity_failures()
    if failures:
        sys.stderr.write("cross-language method sets diverge:\n")
        for line in failures:
            sys.stderr.write(f"  {line}\n")
        sys.exit(1)
    rendered = {OUT / f"api-{lang}.md": render(lang) for lang in LANGS}
    changelog = (ROOT / "CHANGELOG.md").read_text().removeprefix("# Changelog\n")
    rendered[OUT.parent / "changelog.md"] = (
        "---\ntitle: Changelog\ndescription: Changes to the Python, TypeScript and Go SDKs.\n---\n" + changelog
    )
    if args.check:
        stale = [path for path, content in rendered.items() if not path.exists() or path.read_text() != content]
        for path in stale:
            print(f"stale reference: {path}", file=sys.stderr)  # noqa: T201 - CLI check output.
        if stale:
            sys.exit(1)
        print(f"reference: {len(rendered)} files checked")  # noqa: T201 - CLI check output.
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for target, content in rendered.items():
        target.write_text(content)
        count = content.count("| `")
        print(f"  {target.relative_to(ROOT)}: {count} methods")  # noqa: T201 - CLI check output.


if __name__ == "__main__":
    main()
