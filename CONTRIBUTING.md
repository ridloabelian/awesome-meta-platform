# Contributing to Awesome Meta Platform

Thanks for helping keep this list useful and trustworthy.

## What belongs here

**Open-source code only** — libraries, SDKs, API clients, MCP servers, scrapers, and integration tools for Meta's developer platforms:

- Marketing API / Ads
- Graph API
- Conversions API (CAPI) & Pixel
- WhatsApp Cloud API
- Instagram Graph API
- Threads API
- Messenger Platform
- Ad Library / research tools

## What does NOT belong

- Marketing blogs, courses, or "growth hack" articles
- Closed-source SaaS products (no public source repo)
- Hosted-only remote MCP wrappers without open-source server code
- Dead / inaccessible repositories
- Repos unrelated to the Meta ecosystem (name collisions)

## How to add an entry

1. Fork this repo and edit `README.md`.
2. Add your entry to the matching category list, alphabetically or by relevance, avoiding duplicates across sections.
3. Use the `awesome-lint` bullet-list format:
   ```markdown
   - [repo-name](https://github.com/owner/repo) - One-line factual description ending with a period.
   ```
4. If the upstream repo is **archived**, append `(archived)` before the final period (for example, `... (archived).`).
5. Verify your changes locally before opening a Pull Request:
   ```bash
   npx awesome-lint
   python3 scripts/audit_catalog.py --check
   ```
6. Open a Pull Request describing what the tool does and why it fits.

## Quality bar

- The repo must be **reachable and real** — every entry is verified against the GitHub API before merge.
- Descriptions must be factual and one line — describe the tool's function, not marketing claims.
- No fabricated or unverified entries. If it can't be verified live, it won't be merged.

## Verifying links

Maintainers and GitHub Actions periodically audit every repository against the GitHub GraphQL API (`CATALOG_AUDIT.md`):

```bash
python3 scripts/audit_catalog.py --check
```

To regenerate the catalog audit table as well:

```bash
python3 scripts/audit_catalog.py --check --write-audit
```

By contributing, you agree that your contributions are released under CC0 1.0.
