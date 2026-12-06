#!/usr/bin/env python3
"""Live catalog verifier and CATALOG_AUDIT.md generator for awesome-meta-platform.

Uses Python 3 standard library only; authenticates via GITHUB_TOKEN or `gh` CLI.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parent.parent
README_PATH = ROOT / "README.md"
AUDIT_PATH = ROOT / "CATALOG_AUDIT.md"
SELF_REPO = "ridloabelian/awesome-meta-platform"

OFFICIAL_OWNERS = {
    "meta",
    "facebook",
    "facebookincubator",
    "fbsamples",
    "whatsapp",
}

HEADING_RE = re.compile(r"^##\s+(.+?)\s*$")
BULLET_REPO_RE = re.compile(
    r"^\s*-\s+\[[^\]]+\]\(https://github\.com/([^/\s)]+)/([^/\s)#?]+)\)"
)


@dataclass(frozen=True)
class Entry:
    """Single curated GitHub repository entry parsed from README.md."""

    line_no: int
    category: str
    repo: str
    marked_archived: bool


@dataclass(frozen=True)
class Finding:
    """Audit finding for an entry in README.md."""

    kind: str
    entry: Entry
    detail: str
    fatal: bool = True


def parse_readme(readme_path: pathlib.Path) -> list[Entry]:
    """Extract curated GitHub repository entries and categories from README.md."""
    entries: list[Entry] = []
    current_category = "Uncategorized"
    for idx, line in enumerate(readme_path.read_text(encoding="utf-8").splitlines(), 1):
        heading_match = HEADING_RE.match(line)
        if heading_match:
            current_category = heading_match.group(1).strip()
            continue
        repo_match = BULLET_REPO_RE.match(line)
        if not repo_match:
            continue
        full_repo = f"{repo_match.group(1)}/{repo_match.group(2)}"
        if full_repo.lower() == SELF_REPO:
            continue
        entries.append(
            Entry(
                line_no=idx,
                category=current_category,
                repo=full_repo,
                marked_archived="(archived)" in line.lower(),
            )
        )
    return entries


def run_graphql(query: str) -> dict:
    """Execute a GitHub GraphQL query via GITHUB_TOKEN or `gh api graphql`."""
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": query}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "awesome-meta-platform-audit",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {body}") from exc

    proc = subprocess.run(
        ["gh", "api", "graphql", "-f", f"query={query}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if not proc.stdout.strip():
        raise RuntimeError(f"gh api graphql failed (code {proc.returncode}): {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def fetch_repos(repo_names: list[str], batch_size: int = 30) -> dict[str, dict | None]:
    """Fetch repository metadata in GraphQL batches, keyed by lowercase owner/repo."""
    results: dict[str, dict | None] = {}
    unique_names: list[str] = []
    seen: set[str] = set()
    for name in repo_names:
        key = name.lower()
        if key not in seen:
            seen.add(key)
            unique_names.append(name)

    for start in range(0, len(unique_names), batch_size):
        batch = unique_names[start : start + batch_size]
        parts: list[str] = []
        alias_map: dict[str, str] = {}
        for idx, full in enumerate(batch):
            owner, name = full.split("/", 1)
            alias = f"r{idx}"
            alias_map[alias] = full.lower()
            parts.append(
                f"{alias}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) "
                "{ nameWithOwner isArchived isDisabled stargazerCount pushedAt "
                "primaryLanguage { name } licenseInfo { spdxId } description }"
            )
        query = "query { " + " ".join(parts) + " }"
        payload = run_graphql(query)
        data = payload.get("data")
        if data is None:
            raise RuntimeError(f"GitHub GraphQL returned no data: {payload.get('errors')}")
        for alias, key in alias_map.items():
            results[key] = data.get(alias)
    return results


def audit_entries(
    entries: list[Entry], metadata: dict[str, dict | None]
) -> list[Finding]:
    """Validate parsed entries for duplicates, dead links, renames, and archive drift."""
    findings: list[Finding] = []
    seen: dict[str, int] = {}

    for entry in entries:
        key = entry.repo.lower()
        if key in seen:
            findings.append(
                Finding(
                    kind="DUPLICATE",
                    entry=entry,
                    detail=f"duplicate of line {seen[key]} ({entry.repo})",
                    fatal=True,
                )
            )
        else:
            seen[key] = entry.line_no

        info = metadata.get(key)
        if not info:
            findings.append(
                Finding(
                    kind="DEAD",
                    entry=entry,
                    detail="repository not found or inaccessible via GitHub API",
                    fatal=True,
                )
            )
            continue

        canonical = info["nameWithOwner"]
        if info.get("isDisabled"):
            findings.append(
                Finding(
                    kind="DISABLED",
                    entry=entry,
                    detail=f"repository is disabled ({canonical})",
                    fatal=True,
                )
            )

        if canonical.lower() != key:
            findings.append(
                Finding(
                    kind="RENAMED",
                    entry=entry,
                    detail=f"{entry.repo} -> {canonical}",
                    fatal=True,
                )
            )
        elif canonical != entry.repo:
            findings.append(
                Finding(
                    kind="CASE_MISMATCH",
                    entry=entry,
                    detail=f"{entry.repo} -> {canonical}",
                    fatal=False,
                )
            )

        is_archived = bool(info.get("isArchived"))
        if is_archived and not entry.marked_archived:
            findings.append(
                Finding(
                    kind="ARCHIVE_MISMATCH",
                    entry=entry,
                    detail="upstream repository is archived; add `(archived)` marker",
                    fatal=True,
                )
            )
        elif not is_archived and entry.marked_archived:
            findings.append(
                Finding(
                    kind="ARCHIVE_MISMATCH",
                    entry=entry,
                    detail="upstream repository is active; remove `(archived)` marker",
                    fatal=True,
                )
            )

    return findings


def classify_status(canonical_repo: str, is_archived: bool) -> str:
    """Return status label for CATALOG_AUDIT.md."""
    if is_archived:
        return "`Archived`"
    owner = canonical_repo.split("/", 1)[0].lower()
    if owner in OFFICIAL_OWNERS:
        return "`Official`"
    return "`Community`"


def format_license(info: dict) -> str:
    """Extract normalized SPDX license label."""
    lic = (info.get("licenseInfo") or {}).get("spdxId")
    if not lic or lic == "NOASSERTION":
        return "-"
    return lic


def render_audit_markdown(
    entries: list[Entry], metadata: dict[str, dict | None], audit_date: str
) -> str:
    """Render CATALOG_AUDIT.md table and summary header."""
    rows: list[str] = []
    verified_count = 0
    active_count = 0
    archived_count = 0
    official_count = 0

    for entry in entries:
        info = metadata.get(entry.repo.lower())
        if not info:
            rows.append(
                f"| [{entry.repo}](https://github.com/{entry.repo}) | {entry.category} | `Dead` | - | - | - | - |"
            )
            continue

        verified_count += 1
        canonical = info["nameWithOwner"]
        archived = bool(info.get("isArchived"))
        status = classify_status(canonical, archived)
        if archived:
            archived_count += 1
        else:
            active_count += 1
        if status == "`Official`":
            official_count += 1

        stars = int(info.get("stargazerCount") or 0)
        lang = (info.get("primaryLanguage") or {}).get("name") or "-"
        lic = format_license(info)
        pushed = (info.get("pushedAt") or "")[:10] or "-"
        rows.append(
            f"| [{canonical}](https://github.com/{canonical}) | {entry.category} | {status} | {stars:,} | {lang} | {lic} | {pushed} |"
        )

    lines = [
        "# Catalog Audit — Awesome Meta Platform",
        "",
        f"> Last verified: **{audit_date} (UTC)** via the GitHub GraphQL API (`scripts/audit_catalog.py`).",
        ">",
        f"> Total entries: **{len(entries)}** · Verified live: **{verified_count}** · Active: **{active_count}** ({official_count} official) · Archived: **{archived_count}**",
        "",
        "| Repository | Category | Status | Stars | Language | License | Last Push |",
        "| --- | --- | --- | ---: | --- | --- | --- |",
        *rows,
        "",
    ]
    return "\n".join(lines)


def render_report_markdown(
    entries: list[Entry], findings: list[Finding], audit_date: str
) -> str:
    """Render a concise Markdown report suitable for CI issues or logs."""
    lines = [
        f"## Catalog Audit Report ({audit_date} UTC)",
        "",
        f"- Checked entries: **{len(entries)}**",
        f"- Findings: **{len(findings)}**",
        "",
    ]
    if not findings:
        lines.append("All curated repository links are live and consistent.")
    else:
        lines.append("| Line | Severity | Kind | Repository | Category | Detail |")
        lines.append("| ---: | --- | --- | --- | --- | --- |")
        for f in findings:
            sev = "ERROR" if f.fatal else "WARN"
            lines.append(
                f"| {f.entry.line_no} | {sev} | `{f.kind}` | `{f.entry.repo}` | {f.entry.category} | {f.detail} |"
            )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit README.md GitHub entries and optionally write CATALOG_AUDIT.md."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate entries and exit non-zero on fatal findings.",
    )
    parser.add_argument(
        "--write-audit",
        action="store_true",
        help="Generate or update CATALOG_AUDIT.md.",
    )
    parser.add_argument(
        "--report-file",
        type=pathlib.Path,
        help="Optional Markdown file path for writing audit findings.",
    )
    args = parser.parse_args(argv)

    if not args.check and not args.write_audit and not args.report_file:
        args.check = True

    entries = parse_readme(README_PATH)
    metadata = fetch_repos([entry.repo for entry in entries])
    findings = audit_entries(entries, metadata)
    audit_date = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    if args.write_audit:
        AUDIT_PATH.write_text(
            render_audit_markdown(entries, metadata, audit_date),
            encoding="utf-8",
        )
        print(f"Wrote {AUDIT_PATH.name} ({len(entries)} entries).")

    if args.report_file:
        args.report_file.write_text(
            render_report_markdown(entries, findings, audit_date),
            encoding="utf-8",
        )

    fatal_findings = [f for f in findings if f.fatal]
    warn_findings = [f for f in findings if not f.fatal]

    print(
        f"Audited {len(entries)} repositories: {len(fatal_findings)} error(s), {len(warn_findings)} warning(s)."
    )
    for finding in findings:
        level = "ERROR" if finding.fatal else "WARN"
        print(
            f"  [{level}] L{finding.entry.line_no} {finding.kind}: "
            f"{finding.entry.repo} ({finding.entry.category}) - {finding.detail}"
        )

    if args.check and fatal_findings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
