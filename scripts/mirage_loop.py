# -*- coding: utf-8 -*-
"""
mirage_loop.py — Mirage main loop: restrained browsing with a little interaction on your own account.

Not a "click-spam loop": it browses like one real person — **heavy browsing + restrained interaction + natural pauses** —
so the session's behavior distribution resembles a person, not high-frequency clicking. One account, yours; it is not
an account-farming tool and runs nothing in parallel.

Platforms: xhs / dy / ks / bili / wb / tieba / zhihu, selected with `platform=`. Everything platform-specific (selectors,
which actions exist, how a feed item is opened, daily caps and gaps) is a data entry in platform_adapters.py. Only xhs
selectors were checked on live pages; the rest are unverified — run in dry-run on your own account first.

⚠️ Default dry-run (demo only, no real clicks, no navigation). Each round first runs a risk-control circuit-breaker check.
The AI never runs it for real.

Choreography: human_behavior(browse) + human_interaction(interact) + interaction_policy(quota) + platform_adapters(data).
"""

import asyncio
import inspect
import os
import random
import time
from urllib.parse import urljoin, urlparse

try:
    from human_behavior import human_sleep, simulate_page_activity, warmup
    from human_interaction import XhsInteractor
    from interaction_policy import Policy
    from platform_adapters import get_adapter
except ImportError:
    try:
        from tools.human_behavior import human_sleep, simulate_page_activity, warmup
        from tools.human_interaction import XhsInteractor
        from tools.interaction_policy import Policy
        from tools.platform_adapters import get_adapter
    except ImportError:                           # pip-installed mirage package context
        from mirage.human_behavior import human_sleep, simulate_page_activity, warmup
        from mirage.human_interaction import XhsInteractor
        from mirage.interaction_policy import Policy
        from mirage.platform_adapters import get_adapter

try:
    from _logging import get_logger  # library module logging (don't use bare print)
except ImportError:                               # deployment/package context fallback: degrade to stdlib logger
    import logging as _logging_mod

    def get_logger(name: str = "mirage.loop"):
        _logging_mod.basicConfig(level=_logging_mod.INFO,
                                 format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        return _logging_mod.getLogger(name)

log = get_logger("mirage.loop")

try:                                              # soft ban radar (optional: if missing, degrade to no early warning)
    from soft_ban_radar import SoftBanRadar
except ImportError:
    try:
        from tools.soft_ban_radar import SoftBanRadar
    except ImportError:
        try:
            from mirage.soft_ban_radar import SoftBanRadar
        except ImportError:
            SoftBanRadar = None

# Risk-control signals: use **full phrases** (almost never appear in note body text), check dialogs first, massively reduce false positives.
# Counter-example: the standalone word "captcha" may appear in note body text → would falsely trigger circuit breaker, so don't use single
# words.
#
# ⚠️ DO NOT TRANSLATE the phrases below. They are the exact wording these Chinese-language
# platforms render in their risk-control dialogs ("acting too frequently", "complete the
# security check", "drag the slider", "your account has been ...", "please log in again").
# Translating them disables the circuit breaker completely — it would never match again,
# and the loop would keep interacting straight into a ban.
DANGER_PHRASES = ["操作过于频繁", "操作太频繁", "频繁操作请", "完成安全验证",
                  "账号存在异常", "账号出现异常", "系统检测到异常", "请完成验证",
                  "拖动滑块", "滑动验证", "你的账号已被", "账号已被封", "请重新登录"]
DANGER_DIALOG_SEL = ["[role=dialog]", ".reds-dialog", ".verify-dialog",
                     ".captcha-container", "[class*=captcha]", "[class*=verify]"]


DEFAULT_STATE_DIR = "~/.mirage"


def _state_path(code: str) -> str:
    """Quota counters are kept per platform. xhs keeps the historical file name so existing
    counters carry over; the other platforms get their own file (caps never mix across sites)."""
    name = "interaction_state.json" if code == "xhs" else f"interaction_state_{code}.json"
    return os.path.join(DEFAULT_STATE_DIR, name)


class MirageLoop:
    def __init__(self, page, dry_run=True, interact_prob=0.15,
                 conservative=False, max_minutes=30,
                 platform_tz=None, on_captcha=None, platform="xhs",
                 limits=None, open_feed=False, state_path=None):
        """
        platform — xhs / dy / ks / bili / wb / tieba / zhihu. Passed through to the interactor, the
            quota policy (per-platform caps, gaps and state file) and the card/detail handling.
            Unknown codes raise ValueError. Selectors other than xhs are unverified: dry-run first.

        platform_tz — target platform's timezone (IANA name), passed through to Policy. Defaults to the
            adapter's ("Asia/Shanghai" for all seven): it follows the platform's active hours, not the
            operator's local time.

        limits — optional daily caps. They can only lower the platform's caps, never raise them;
            actions the platform doesn't support stay at zero.

        open_feed — if True, navigate to the platform's feed URL first (skipped in dry-run). Default
            False: the loop works on whatever page you opened.

        on_captcha — optional callback `fn(page) -> bool` (may be async): called when a captcha is encountered.
            ⚠️ **Mirage does not solve captchas itself.** It only provides "detect → hook → human-like resume
            timing": you handle it manually or with your own tooling. Callback returning True means resolved;
            the loop will **insert a human-like pause** before continuing (instant resume is itself a machine
            trait). Returning False / no callback → maintain "stop immediately".
        """
        self.page = page
        self.adapter = get_adapter(platform)
        self.platform = self.adapter.code
        caps = dict(self.adapter.limits)
        if limits:
            caps = {k: min(v, int(limits[k])) if k in limits else v for k, v in caps.items()}
        self.policy = Policy(state_path=state_path or _state_path(self.platform),
                             limits=caps, conservative=conservative,
                             platform_tz=platform_tz or self.adapter.platform_tz,
                             min_gap=dict(self.adapter.min_gap))
        self.actor = XhsInteractor(page, policy=self.policy, dry_run=dry_run, platform=self.platform)
        self.interact_prob = interact_prob          # probability of interacting after seeing a note (usually just browse)
        self.max_seconds = max_minutes * 60
        self.dry_run = dry_run
        self.open_feed = open_feed
        # Soft-ban radar: _danger() is the emergency brake for "captcha already popped up"; the radar is its **early warning**
        # (detects trending downranking and slows down before the ban). The two are "early warning" vs "emergency brake".
        self.radar = SoftBanRadar() if SoftBanRadar else None
        self.on_captcha = on_captcha                # see docstring: Mirage does not solve, only hooks

    async def _danger(self):
        """Detect risk-control signals. Dialogs first (most reliable), then fall back to
        whole-phrase matching on the page. The circuit breaker has top priority."""
        # 1) Risk-control dialog / verification overlay — most reliable signal
        try:
            for sel in DANGER_DIALOG_SEL:
                d = self.page.locator(sel).first
                if await d.count() and await d.is_visible():
                    txt = (await d.inner_text())[:1000]
                    if any(p in txt for p in DANGER_PHRASES) or "验证" in txt or "安全" in txt:
                        return True
        except Exception:
            pass
        # 2) Full page only matches **complete phrases** (the standalone word "captcha" doesn't count, avoiding false positives from note
        # body text)
        try:
            body = (await self.page.inner_text("body"))[:5000]
            return any(p in body for p in DANGER_PHRASES)
        except Exception:
            return False

    async def _handle_captcha(self) -> bool:
        """On captcha: hand control to the user callback. **Mirage does not solve captchas itself**.

        Returns True only if the callback claims resolved and a re-check shows the risk-control signal is gone — otherwise always treated
        as unresolved,
        maintaining the safe default of "stop immediately". Callback is not invoked in dry-run (demo mode should not produce real
        side effects).
        """
        if not self.on_captcha or self.dry_run:
            return False
        log.warning("Detected captcha/risk control → handing to on_captcha callback (Mirage does not solve captchas)")
        try:
            res = self.on_captcha(self.page)
            if inspect.isawaitable(res):
                res = await res
        except Exception as e:                       # callback is user code, errors should not crash the main loop
            log.warning(f"on_captcha callback raised error, treating as unresolved: {e}")
            return False
        if not res:
            return False
        # Human-like refill timing: a real person looks around before acting after solving a captcha; **instant resume is itself a machine
        # trait**
        await human_sleep(4.0, 0.8, 2.0)
        if await self._danger():
            log.warning("Callback claims handled, but risk-control signal still present → not continuing")
            return False
        log.info("Captcha handled by callback, continuing after human-like pause")
        return True

    async def _visible_cards(self):
        """Identify note cards in the current viewport (multiple fallbacks, using current platform selectors)."""
        for sel in self.actor._selectors.get("note_card", []):
            try:
                loc = self.page.locator(sel)
                n = await loc.count()
                if n:
                    return [loc.nth(i) for i in range(min(n, 12))]
            except Exception:
                continue
        return []

    def _pick_action(self):
        """Weighted pick among the platform's supported loop actions (like is the majority,
        follow — the most sensitive — the rarest). None if the platform supports none."""
        weights = self.adapter.loop_weights()
        if not weights:
            return None
        roll, acc = random.random(), 0.0
        for action, w in weights.items():
            acc += w
            if roll < acc:
                return action
        return list(weights)[-1]

    async def _act(self, action):
        if action == "like":
            return await self.actor.like_note()
        if action == "collect":
            return await self.actor.collect_note()
        if action == "follow":
            return await self.actor.follow_user()
        return False

    def _page_url(self):
        try:
            return self.page.url
        except Exception:
            return None

    async def _card_href(self, card):
        """Absolute same-site link for a feed card, or None (off-site links are never followed)."""
        href = None
        try:
            href = await card.get_attribute("href")
            if not href:
                href = await card.locator("a[href]").first.get_attribute("href")
        except Exception:
            href = None
        if not href:
            return None
        url = urljoin(self._page_url() or self.adapter.feed_url, href)
        host = (urlparse(url).hostname or "").lower()
        if not any(host == h or host.endswith("." + h) for h in self.adapter.allowed_hosts):
            log.info(f"skip off-site link {host!r} (allowed: {', '.join(self.adapter.allowed_hosts)})")
            return None
        return url

    async def _open_detail(self, card):
        """Open a feed item according to the platform's detail_mode. Returns True only if the
        page actually navigated (so we know whether going back is ours to do)."""
        mode = self.adapter.detail_mode
        if mode == "inline":
            await self.actor._hover(card)              # look at it; clicking a player card would pause it
            return False
        if mode == "open_href":
            url = await self._card_href(card)
            if not url:
                return False
            await self.actor._hover(card)
            if self.dry_run:
                print(f"  [dry-run] would open {url} — not navigating")
                return False
            await self.page.goto(url)
            return True
        before = self._page_url()                      # click_back
        clicked = await self.actor._human_click(card, "note card")
        if not clicked:
            return False
        after = self._page_url()
        return before is None or after is None or after != before

    async def _decide_and_act(self, card):
        """For a feed item: mostly just browse; even opened items are not necessarily interacted with (real people often swipe away after reading)."""
        # First decision: interaction tendency modulated by this round's "mood"; the vast majority just swipe past
        if random.random() > self.interact_prob * getattr(self, "_mood", 1.0):
            return False
        navigated = False
        try:
            navigated = await self._open_detail(card)
            # dwell to read (long tail: mostly 2.5~6s, occasionally much longer 8~20s)
            dwell = random.uniform(2.5, 6.0) if random.random() > 0.2 else random.uniform(8.0, 20.0)
            await asyncio.sleep(dwell)
        except Exception:
            pass
        acted = False
        # Second decision: "like only after truly reading enough" — only about 45% feel worth interacting after reading;
        # save the limited daily quota for quality content truly worth interacting with (precision > frequency)
        if random.random() < 0.45:
            action = self._pick_action()
            if action:
                if self.adapter.detail_mode == "inline":
                    self.actor.scope = card              # act on this card's buttons, not the first on the page
                try:
                    acted = await self._act(action)
                finally:
                    self.actor.scope = None
        # Return to the feed only if we actually left it (dry-run never navigates, so never goes back)
        if navigated:
            try:
                await self.page.go_back()
                await human_sleep(1.0, 0.6, 1.4)
            except Exception:
                pass
        return acted

    async def run(self):
        log.info(f"=== Mirage browsing loop started on {self.adapter.name} "
                 f"({'DRY-RUN demo' if self.dry_run else 'real interaction'}) ===")
        if not self.dry_run:
            log.warning("Real interaction mode: will actually like/follow people. Use your own test account only!")
        unverified = self.adapter.unverified_elements()
        if unverified:
            log.warning(f"{self.adapter.name} selectors are unverified ({', '.join(unverified)}): "
                        "check them on your own account in dry-run before any real run")
        if self.open_feed and not self.dry_run:
            await self.page.goto(self.adapter.feed_url)
        await warmup()
        start = time.time()
        rounds = 0
        while True:
            # —— Circuit breaker: highest priority ——
            if await self._danger():
                if self.radar:
                    self.radar.observe(ok=False, captcha=True)   # feed the radar for next trend judgement
                if await self._handle_captcha():
                    continue                                     # callback handled and signal gone, continue
                log.warning("Detected risk-control signal (captcha/rate-limit/abnormal), stopping immediately")
                break
            if self.policy.exhausted():
                log.info("Today's interaction budget fully used, done for the day")
                break
            if time.time() - start > self.max_seconds:
                log.info("Reached runtime limit, done")
                break

            # —— Time-slot awareness: rest directly in the deep night ——
            slot_mult = self.policy.interact_prob_multiplier()
            if slot_mult == 0.0:
                # Deep night (platform time 2~6), real people are rare; pause and check later
                slot = self.policy.current_slot()
                log.info(f"Current platform time slot [{slot}], unsuitable for interaction, pausing 600s and re-checking")
                await asyncio.sleep(600)   # re-evaluate time slot after 10 minutes
                continue

            # —— Browsing: scroll + bezier mouse + reading dwell ——
            await simulate_page_activity(self.page)

            # This round's "mood": interest fluctuates, interaction probability varies between rounds (a real person is not a constant 15%)
            # Also multiplied by the time-slot coefficient: night/quiet periods lower interaction willingness
            self._mood = random.uniform(0.5, 1.6) * slot_mult

            # —— Process random 2~4 notes; re-identify each time (avoid stale references after go_back) ——
            for _ in range(random.randint(2, 4)):
                if await self._danger():
                    break
                cards = await self._visible_cards()
                if not cards:
                    break
                await self._decide_and_act(random.choice(cards))  # pick randomly, not a fixed order
                await human_sleep(4.0, 0.7, 1.6)    # natural gap between interactions/browsing

            rounds += 1
            log.info(f"Round {rounds} complete | slot[{self.policy.current_slot()}×{slot_mult:.1f}] | today {self.policy.summary()}")

            # —— Soft-ban early warning: detect downranking before being banned ——
            slow_factor = 1.0
            if self.radar:
                self.radar.observe(ok=True)         # this round finished without hitting risk control
                v = self.radar.assess()
                if v.should_stop():
                    log.warning(f"Soft-ban radar {v.level}({v.score}/100): {v.advice}")
                    break
                if v.should_slow_down():
                    slow_factor = 2.0 if v.level == "warning" else 1.5
                    log.warning(f"Soft-ban radar {v.level}({v.score}/100) → slowing down ×{slow_factor} from this round; {v.advice}")
                elif rounds % 5 == 0:
                    log.info(self.radar.summary())

            await human_sleep(6.0 * slow_factor, 0.7, 1.5)   # inter-round pause (auto-lengthened when radar alarms)

            # —— Occasionally "zone out" with a long pause (real people get distracted by other things) ——
            if random.random() < 0.15:
                pause = random.uniform(20, 90)
                log.debug(f"Zoned out {pause:.0f}s")
                await asyncio.sleep(pause)

        log.info(f"=== Finished: {rounds} rounds total, today {self.policy.summary()} ===")
