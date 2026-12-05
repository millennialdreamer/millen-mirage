# -*- coding: utf-8 -*-
"""
--revert leaves the install as it found it: originals restored, backups deleted, and the
files mirage itself created (deployed helpers, its manifest) removed — but nothing the user
owns, and no shared file while another platform is still hardened.
"""
import os
import sys
import tempfile

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import apply_hardening as ah  # noqa: E402

BASE_CONFIG = """CRAWLER_MAX_SLEEP_SEC = 1
CRAWLER_MAX_NOTES_COUNT = 20
MAX_CONCURRENCY_NUM = 3
ENABLE_CDP_MODE = False
CDP_CONNECT_EXISTING = False
HEADLESS = True
SAVE_LOGIN_STATE = False
"""
CORE = '''import asyncio


class Crawler:
    async def search(self) -> None:
        """search"""
        await asyncio.sleep(config.CRAWLER_MAX_SLEEP_SEC)
        await asyncio.sleep(crawl_interval)

    async def other(self):
        pass
'''
CDP = '''class CDPBrowserManager:
    async def launch(self):
        browser_context = object()
        return browser_context
'''


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _make_tree(root, platforms=("xhs", "dy")):
    _write(os.path.join(root, "config", "base_config.py"), BASE_CONFIG)
    _write(os.path.join(root, "tools", "cdp_browser.py"), CDP)
    _write(os.path.join(root, "libs", "stealth.min.js"), "// webdriver\n" + " " * 4000 + "\n")
    for p in platforms:
        _write(os.path.join(root, "media_platform", ah.PLATFORMS[p][0], "core.py"), CORE)


def _snapshot(root):
    out = {}
    for d, _, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = fh.read()
    return out


def test_revert_restores_exactly_and_removes_what_mirage_created():
    with tempfile.TemporaryDirectory() as root:
        _make_tree(root)
        pristine = _snapshot(root)
        ah.main([root, "-p", "xhs"])
        ah.main([root, "-p", "dy"])
        hardened = _snapshot(root)
        assert any(k.endswith(ah.BAK_SUFFIX) for k in hardened), "apply made no backups"
        assert os.path.join("tools", "human_behavior.py") in hardened
        assert os.path.join("config", "safe_profile.py") in hardened
        assert ah.MANIFEST in hardened

        # Reverting one platform keeps the shared files while dy is still hardened.
        ah.main([root, "-p", "xhs", "--revert"])
        mid = _snapshot(root)
        xhs_core = os.path.join("media_platform", "xhs", "core.py")
        assert mid[xhs_core] == pristine[xhs_core]
        assert xhs_core + ah.BAK_SUFFIX not in mid
        assert os.path.join("tools", "human_behavior.py") in mid, "helper removed while dy still uses it"
        assert mid[os.path.join("config", "base_config.py")] != pristine[os.path.join("config", "base_config.py")]

        ah.main([root, "-p", "dy", "--revert"])
        assert _snapshot(root) == pristine, "revert did not return the tree to its original state"


def test_revert_all_in_one_go():
    with tempfile.TemporaryDirectory() as root:
        _make_tree(root, platforms=tuple(ah.PLATFORMS))
        pristine = _snapshot(root)
        ah.main([root, "-p", "all"])
        ah.main([root, "-p", "all", "--revert"])
        assert _snapshot(root) == pristine


def test_revert_never_removes_user_files():
    with tempfile.TemporaryDirectory() as root:
        _make_tree(root, platforms=("xhs",))
        own = os.path.join(root, "tools", "human_behavior.py")
        _write(own, "# the user's own module with the same name\n")
        pristine = _snapshot(root)
        ah.main([root])
        ah.main([root, "--revert"])
        assert _snapshot(root) == pristine, "a file mirage did not create was touched"


def test_revert_keeps_a_deployed_helper_the_user_edited():
    with tempfile.TemporaryDirectory() as root:
        _make_tree(root, platforms=("xhs",))
        ah.main([root])
        helper = os.path.join(root, "config", "safe_profile.py")
        with open(helper, "a", encoding="utf-8") as f:
            f.write("# my tweak\n")
        ah.main([root, "--revert"])
        assert os.path.isfile(helper), "an edited helper must be left for the user"
        assert not os.path.exists(os.path.join(root, ah.MANIFEST))
        assert not os.path.exists(os.path.join(root, "tools", "human_behavior.py"))


def test_revert_cleans_installs_hardened_before_the_manifest_existed():
    with tempfile.TemporaryDirectory() as root:
        _make_tree(root, platforms=("xhs",))
        pristine = _snapshot(root)
        ah.main([root])
        os.remove(os.path.join(root, ah.MANIFEST))    # simulate an install patched by an older version
        ah.main([root, "--revert"])
        assert _snapshot(root) == pristine


def test_dry_run_writes_no_manifest():
    with tempfile.TemporaryDirectory() as root:
        _make_tree(root, platforms=("xhs",))
        pristine = _snapshot(root)
        ah.main([root, "--dry-run"])
        assert _snapshot(root) == pristine


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  PASS  {name}")
            except AssertionError as e:
                print(f"  FAIL  {name}: {e}")
                failed += 1
    sys.exit(1 if failed else 0)
