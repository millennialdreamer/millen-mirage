#!/bin/bash
# examples/harden_all.sh — legacy route: common invocations for apply_hardening.py
#
# Only for people who already have a local MediaCrawler copy. MediaCrawler was discontinued on
# 2026-12-08 (https://github.com/NanmiCoder/MediaCrawler). For anything new, see examples/README.md.
#
# Note: this is a demo script and cannot be run directly (replace the path with your own copy's path).
#       Windows users: see examples/README.md for equivalent Python calls.

MC="/path/to/MediaCrawler"  # ← path of the copy you already have

# ── 1. dry-run first to see what will change, no writes to disk ──────────────────────────────────
python scripts/apply_hardening.py "$MC" -p xhs --dry-run

# ── 2. apply patches for real (default platform = xhs) ────────────────────────────────────
python scripts/apply_hardening.py "$MC"

# ── 3. harden all 7 platforms at once ───────────────────────────────────────────
python scripts/apply_hardening.py "$MC" -p all

# ── 4. health check: see whether each hardening layer is active ──────────────────────────────────
python scripts/apply_hardening.py "$MC" -p all --check

# ── 5. fully restore from backup (undo all changes) ─────────────────────────────────
python scripts/apply_hardening.py "$MC" -p xhs --revert
