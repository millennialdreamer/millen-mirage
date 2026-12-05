# -*- coding: utf-8 -*-
"""
human_interaction.py — Mirage interaction engine: identify and click "like a human" on platform pages
(like / follow / collect / comment) on xhs / dy / ks / bili / wb / tieba / zhihu.
Platform specifics (selectors, which actions exist, quotas) are data in platform_adapters.py.
Only xhs selectors were checked on live pages; the other six are **unverified** — check them on your own
account in dry-run before any real run.

⚠️ Three safety iron rules (written into code, not reliant on self-discipline):
  1. **dry_run defaults to True** —— by default only moves mouse to target via Bezier, prints what would be done, but **does not
  actually click**.
     Only explicit `XhsInteractor(page, dry_run=False)` will truly interact.
  2. Every action first asks `policy.can(action)` —— skips if daily limit exceeded / cooldown not over.
  3. Interaction has **real external consequences** (actually likes/follows/comments strangers), **use only a throwaway account**,
  AI never runs it for real itself.

Design: recognition layer (multiple fallback selectors) → readiness check → Bezier move + hover + real click → verify effect.
Mouse trajectory reuses human_behavior's Bezier (never teleports).
"""

import asyncio
import random

try:                                              # when running directly under scripts/
    from human_behavior import human_mouse_move, human_sleep
except ImportError:
    try:                                          # after deployment to MediaCrawler/tools/
        from tools.human_behavior import human_mouse_move, human_sleep
    except ImportError:                           # in mirage package context after pip install
        from mirage.human_behavior import human_mouse_move, human_sleep


try:                                              # per-platform data table (selectors, actions, quotas)
    from platform_adapters import ADAPTERS, get_adapter
except ImportError:
    try:
        from tools.platform_adapters import ADAPTERS, get_adapter
    except ImportError:
        from mirage.platform_adapters import ADAPTERS, get_adapter

# Backward-compatible view: {platform: {element: [selector list]}}. The source of truth is
# platform_adapters.ADAPTERS — edit selectors there, not here.
SELECTORS = {code: dict(a.selectors) for code, a in ADAPTERS.items()}


class XhsInteractor:
    """Multi-platform human-like interactor. Holds a Playwright page.

    Backward compatibility: if platform is not passed, defaults to 'xhs', behavior identical to old version.
    (The class keeps its historical name; `Interactor` is an alias.)

    Parameters:
        page:     Playwright Page object
        policy:   interaction quota policy (optional)
        dry_run:  defaults True, only demo no real click; pass False explicitly to truly interact
        platform: platform code — xhs / dy / ks / bili / wb / tieba / zhihu (default 'xhs').
                  Unknown codes raise ValueError instead of silently using xhs selectors.
    """

    def __init__(self, page, policy=None, dry_run=True, platform="xhs"):
        self.page = page
        self.policy = policy
        self.dry_run = dry_run          # default: only demo, no real click
        self.adapter = get_adapter(platform)
        self.platform = self.adapter.code
        self._mouse = (None, None)      # maintain last mouse position for more coherent Bezier chaining
        self._selectors = self.adapter.selectors
        self.scope = None               # inline mode: resolve buttons inside this feed card only
        unverified = self.adapter.unverified_elements()
        if unverified:
            print(f"  [{self.platform}] selectors unverified ({', '.join(unverified)}): "
                  "check them on your own account in dry-run before any real run")

    # ---- recognition layer: multiple fallback ----
    async def _resolve(self, key):
        """Find the first visible element in order of the platform's selectors for `key`; return None if none found.
        When `self.scope` is set (inline feed items), only elements inside that card count."""
        root = self.scope if self.scope is not None else self.page
        for sel in self._selectors.get(key, []):
            try:
                loc = root.locator(sel).first
                if await loc.count() and await loc.is_visible():
                    return loc
            except Exception:
                continue
        return None

    # ---- readiness check: scroll into viewport + visible + not occluded ----
    async def _ready(self, loc):
        try:
            await loc.scroll_into_view_if_needed(timeout=3000)
            await loc.wait_for(state="visible", timeout=3000)
            await loc.click(trial=True, timeout=1500)   # side-effect-free trial click; raises if occluded
            return True
        except Exception:
            return False

    # ---- click layer: Bezier move → hover hesitation → (dry-run? stop : real click) ----
    async def _human_click(self, loc, label=""):
        box = await loc.bounding_box()
        if not box:
            return False
        tx = box["x"] + box["width"] / 2 + random.uniform(-3, 3)
        ty = box["y"] + box["height"] / 2 + random.uniform(-3, 3)
        # Bezier move to target (not teleport), maintain last position for chaining
        self._mouse = await human_mouse_move(self.page, tx, ty, start=self._mouse)
        await asyncio.sleep(random.uniform(0.15, 0.5))   # pre-click hover hesitation, like a human
        if self.dry_run:
            print(f"  [dry-run] would click 「{label}」@({tx:.0f},{ty:.0f})——moved into place, not actually clicking")
            return False
        # real synthetic click (mousedown→pause→mouseup)
        await self.page.mouse.down()
        await asyncio.sleep(random.uniform(0.05, 0.09))
        await self.page.mouse.up()
        return True

    async def _hover(self, loc):
        """Move the mouse onto an element along a Bezier path without clicking (dry-run and live alike)."""
        try:
            box = await loc.bounding_box()
        except Exception:
            return False
        if not box:
            return False
        tx = box["x"] + box["width"] / 2 + random.uniform(-6, 6)
        ty = box["y"] + box["height"] / 2 + random.uniform(-6, 6)
        self._mouse = await human_mouse_move(self.page, tx, ty, start=self._mouse)
        return True

    async def _attr(self, loc, name):
        try:
            return await loc.get_attribute(name)
        except Exception:
            return None

    # Different platforms use different attributes to express "liked/collected/followed": Xiaohongshu mostly uses class (.like-
    # active etc.) +
    # aria-label text changes, a few use aria-pressed. Checking only a single attribute can misjudge as "success" when absent.
    VERIFY_ATTRS = ("aria-pressed", "class", "aria-label", "aria-selected")

    async def _state_snapshot(self, loc):
        """Take a snapshot of multiple attributes that may reflect state, for before/after click comparison."""
        snap = {}
        for name in self.VERIFY_ATTRS:
            snap[name] = await self._attr(loc, name)
        return snap

    # ---- action layer: each action first checks quota, then readiness, then human-like click, then verify ----
    async def _do(self, key, label):
        if not self.adapter.supports(key):
            print(f"  「{label}」not supported on {self.platform} ({self.adapter.unsupported.get(key, '')}), skip")
            return False
        if self.policy and not self.policy.can(key):
            print(f"  「{label}」has reached limit or is cooling down, skip")
            return False
        loc = await self._resolve(key)
        if not loc:
            print(f"  did not find 「{label}」 button on {self.platform} (check the selectors in platform_adapters.py)")
            return False
        if not await self._ready(loc):
            print(f"  「{label}」 is not clickable (occluded/invisible)")
            return False
        before = await self._state_snapshot(loc)
        clicked = await self._human_click(loc, label)
        if not clicked:                              # dry-run or failed to click
            return False
        await human_sleep(0.6, 0.5, 1.2)             # natural short pause after click
        after = await self._state_snapshot(loc)

        # Three-state honest verdict (old implementation: only checked aria-pressed; Xiaohongshu like button doesn't even have this
        # attribute → before=None
        # → always judged "took effect", reported success even when not clicked and still deducted quota, making the verification
        # layer useless).
        verifiable = any(v is not None for v in before.values())
        changed = any(before[k] != after[k] for k in before)
        if not verifiable:
            state = "clicked (button has no verifiable attribute, whether it took effect unknown)"
        elif changed:
            state = "took effect"
        else:
            state = "no state change observed (may not have clicked successfully)"

        # Quota: count as long as a real click was dispatched (better to over-count——under-counting would let actual interactions
        # exceed quota limits,
        # which raises ban risk; this matches this tool's "better slow" stance).
        if self.policy:
            self.policy.record(key)
        print(f"  {'✓' if changed else '·'} 「{label}」{state}")
        return clicked

    async def like_note(self):
        return await self._do("like", "like")

    async def collect_note(self):
        return await self._do("collect", "collect")

    async def follow_user(self):
        return await self._do("follow", "follow")

    async def comment_note(self, text: str):
        """Comment — the most sensitive action (content moderation flags repeats, ad
        wording and links first). Typing character by character reads as more human."""
        if not self.adapter.supports("comment"):
            print(f"  「comment」not supported on {self.platform}, skip")
            return False
        if self.policy and not self.policy.can("comment"):
            print("  「comment」has reached limit or is cooling down, skip")
            return False
        box = await self._resolve("comment_box")
        if not box:
            print("  comment box not found")
            return False
        if not await self._ready(box):
            return False
        await self._human_click(box, "comment box")
        if self.dry_run:
            print(f"  [dry-run] would type comment character by character: {text!r} (not actually sending)")
            return False
        await box.click()
        for ch in text:                              # character by character + random delay, like human typing
            await self.page.keyboard.type(ch)
            await asyncio.sleep(random.uniform(0.06, 0.22))
        await human_sleep(1.0, 0.6, 1.5)             # pause before sending (as if checking)
        send = await self._resolve("comment_send")
        if send and await self._human_click(send, "send comment"):
            if self.policy:
                self.policy.record("comment")
            print("  ✓ comment sent")
            return True
        return False


Interactor = XhsInteractor   # platform-neutral name
