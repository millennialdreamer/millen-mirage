# Cross-Platform Usage Guide

## Script Compatibility Overview

| Script | Windows | macOS | Linux |
|------|---------|-------|-------|
| `human_behavior.py` | ✅ | ✅ | ✅ |
| `human_interaction.py` | ✅ | ✅ | ✅ |
| `verify_stealth.py` | ✅ | ✅ | ✅ |
| `apply_hardening.py` (legacy route) | ✅ | ✅ | ✅ |

The main route is to use these modules in your own Playwright script. See `examples/README.md`.

## Installation Steps by Platform

### General (All Platforms)

```bash
# 1. Install Python dependencies (Playwright is required for your own script, the interaction engine and verify)
pip install -r requirements.txt

# 2. Download the Playwright browser runtime (once only)
playwright install chromium
```

### Linux Headless Server

Running Playwright on a Linux server without a display requires additional dependencies:

```bash
# Debian/Ubuntu
apt-get install -y libnss3 libatk-bridge2.0-0 libdrm2 libxkbcommon0 libgbm1
playwright install --with-deps chromium
```

## FAQ

**Q: Playwright reports that Chromium cannot be found on Windows?**
A: Run `playwright install chromium` again, making sure to do so in the same virtual environment where you run the script.

## If you already have a MediaCrawler copy

MediaCrawler was [discontinued](https://github.com/NanmiCoder/MediaCrawler) on 2026-12-08 and its source was removed. The patcher only helps if you already have a local copy. It uses only the Python standard library.

On Windows, the path argument of `apply_hardening.py` accepts backslashes.

**Q: `apply_hardening.py` modified files. Can it be reverted?**
A: Yes. A backup (`.xhs-stealth.bak`) is automatically created before the first change. Run `python apply_hardening.py <root> --revert` to restore the originals; it also deletes those backups and the helper files mirage deployed (`config/safe_profile.py`, `tools/human_behavior.py`, plus the `.mirage-deployed.json` manifest). Files you created or edited are left alone. When several platforms are hardened, shared files are restored once the last one is reverted (`-p all --revert` does all at once).
