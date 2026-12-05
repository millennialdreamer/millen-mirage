# -*- coding: utf-8 -*-
"""
Platform adapters: selection, data-table invariants, and `platform` passed through end to end
(MirageLoop → Policy / XhsInteractor → the selectors actually queried on a mocked page).

No browser, no network: the page is a mock that records what was looked up and what was done.
"""
import asyncio
import contextlib
import os
import sys
import tempfile

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import platform_adapters as pa  # noqa: E402
from interaction_policy import DEFAULT_LIMITS, MIN_GAP  # noqa: E402

ALL = ("xhs", "dy", "ks", "bili", "wb", "tieba", "zhihu")


# ── mocks ──────────────────────────────────────────────────────────────────────
class _Mouse:
    def __init__(self, page):
        self.page, self.moves, self.downs, self.ups = page, 0, 0, 0

    async def move(self, x, y, **k):
        self.moves += 1

    async def wheel(self, *a, **k):
        pass

    async def down(self):
        self.downs += 1

    async def up(self):
        self.ups += 1
        if self.page.url_after_click:             # a real click on a card navigates
            self.page.url = self.page.url_after_click


class _Loc:
    def __init__(self, page, sel, scope=None):
        self.page, self.sel, self.scope = page, sel, scope
        page.queried.append((scope.sel if scope else None, sel))

    @property
    def first(self):
        return self

    def nth(self, i):
        return self

    def locator(self, sel):
        return _Loc(self.page, sel, scope=self)

    async def count(self):
        return 1

    async def is_visible(self):
        return True

    async def bounding_box(self):
        return {"x": 100, "y": 200, "width": 80, "height": 30}

    async def scroll_into_view_if_needed(self, timeout=0):
        pass

    async def wait_for(self, state="visible", timeout=0):
        pass

    async def click(self, trial=False, timeout=0):
        pass

    async def get_attribute(self, name):
        if name == "href":
            return self.page.card_href
        return None

    async def inner_text(self):
        return ""


class _Page:
    def __init__(self, url="https://example.invalid/", card_href=None, url_after_click=None):
        self.url, self.card_href, self.url_after_click = url, card_href, url_after_click
        self.queried, self.gotos, self.backs = [], [], 0
        self.mouse = _Mouse(self)

    def locator(self, sel):
        return _Loc(self, sel)

    async def inner_text(self, sel):
        return ""

    async def goto(self, url):
        self.gotos.append(url)
        self.url = url

    async def go_back(self):
        self.backs += 1


class _Rand:
    """Deterministic stand-in for `random`: every 'should I interact?' roll says yes."""
    @staticmethod
    def random():
        return 0.0

    @staticmethod
    def uniform(a, b):
        return a

    @staticmethod
    def randint(a, b):
        return a

    @staticmethod
    def choice(seq):
        return seq[0]


async def _nop(*a, **k):
    return None


async def _move(page, x, y, start=(None, None)):
    await page.mouse.move(x, y)
    return (x, y)


@contextlib.contextmanager
def _fast():
    """Patch sleeps/mouse paths out of the loop and interactor modules (and restore them).
    Patches the globals the classes actually see, so a module reloaded by another test file
    can't leave us patching a stale copy."""
    import mirage_loop
    ml = mirage_loop.MirageLoop.__init__.__globals__
    hi = ml["XhsInteractor"].__init__.__globals__
    fake_asyncio = type("A", (), {"sleep": staticmethod(_nop)})
    saved = []
    for g, name, val in ((ml, "asyncio", fake_asyncio), (ml, "human_sleep", _nop), (ml, "warmup", _nop),
                         (ml, "simulate_page_activity", _nop), (ml, "random", _Rand),
                         (hi, "asyncio", fake_asyncio), (hi, "human_sleep", _nop),
                         (hi, "human_mouse_move", _move)):
        saved.append((g, name, g.get(name)))
        g[name] = val
    try:
        yield mirage_loop
    finally:
        for g, name, val in saved:
            g[name] = val


def _tmp_state():
    d = tempfile.mkdtemp(prefix="mirage_adapter_test_")
    return os.path.join(d, "state.json")


def _loop(ml, page, platform, **kw):
    kw.setdefault("state_path", _tmp_state())
    lp = ml.MirageLoop(page, platform=platform, interact_prob=1.0, **kw)
    lp.radar = None
    return lp


# ── adapter selection ──────────────────────────────────────────────────────────
def test_every_hardening_platform_has_an_adapter():
    import apply_hardening
    assert set(pa.ADAPTERS) == set(apply_hardening.PLATFORMS) == set(ALL)
    for code in ALL:
        a = pa.get_adapter(code)
        assert a.code == code
    assert pa.get_adapter(" ZHIHU ").code == "zhihu"
    assert pa.get_adapter(None).code == "xhs"                 # historical default


def test_unknown_platform_raises_instead_of_falling_back_to_xhs():
    import human_interaction
    for bad in ("tiktok", "douyin"):
        try:
            pa.get_adapter(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"get_adapter({bad!r}) should raise")
        try:
            human_interaction.XhsInteractor(_Page(), platform=bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"XhsInteractor(platform={bad!r}) should raise")


# ── data-table invariants ──────────────────────────────────────────────────────
def test_quotas_never_looser_than_the_global_defaults():
    for code, a in pa.ADAPTERS.items():
        for act, cap in a.limits.items():
            assert a.supports(act), f"{code}: cap for unsupported action {act}"
            assert 0 < cap <= DEFAULT_LIMITS[act], f"{code}.{act} cap {cap} > default {DEFAULT_LIMITS[act]}"
        for act in a.supported_actions():
            assert act in a.limits, f"{code}: supported action {act} has no cap"
            assert a.min_gap.get(act, 0) >= MIN_GAP[act], f"{code}.{act} gap below MIN_GAP"


def test_supported_actions_have_selectors_and_weights_are_sane():
    for code, a in pa.ADAPTERS.items():
        assert a.detail_mode in pa.DETAIL_MODES, code
        assert a.selectors.get("note_card"), f"{code}: no note_card selectors"
        assert a.allowed_hosts and a.feed_url.startswith("https://"), code
        for act in a.supported_actions():
            keys = ("comment_box", "comment_send") if act == "comment" else (act,)
            for k in keys:
                assert a.selectors.get(k), f"{code}: supported {act} has no {k} selectors"
        for act in a.unsupported:
            assert act not in a.selectors, f"{code}: unsupported {act} still has selectors"
            assert a.unsupported[act], f"{code}: unsupported {act} needs a reason"
        w = a.loop_weights()
        assert w and abs(sum(w.values()) - 1.0) < 1e-9, code
        assert all(a.supports(x) and x != "comment" for x in w), code
        assert w.get("like", 0) == max(w.values()), f"{code}: like should be the majority action"


def test_unsupported_actions_are_marked():
    assert not pa.get_adapter("bili").supports("collect")
    assert not pa.get_adapter("wb").supports("collect")
    assert not pa.get_adapter("tieba").supports("follow")
    assert pa.get_adapter("xhs").supported_actions() == ["like", "collect", "follow", "comment"]


def test_only_xhs_claims_verified_selectors():
    for code, a in pa.ADAPTERS.items():
        if code == "xhs":
            assert not a.unverified_elements()
        else:
            assert not a.verified, f"{code} claims verified selectors nobody checked on a live page"
    rows = {r["platform"]: r for r in pa.support_table()}
    assert rows["xhs"]["like"] == "verified"
    assert rows["dy"]["like"] == "unverified"
    assert rows["wb"]["collect"] == "unsupported"


# ── platform passed through end to end ─────────────────────────────────────────
def test_loop_passes_platform_to_interactor_and_policy():
    with _fast() as ml:
        for code in ALL:
            a = pa.get_adapter(code)
            lp = _loop(ml, _Page(), code)
            assert lp.platform == lp.actor.platform == code
            assert lp.actor._selectors is a.selectors
            assert lp.policy.limits == dict(a.limits)
            for act, gap in a.min_gap.items():
                assert lp.policy.min_gap[act] == gap
            for act in a.unsupported:
                assert not lp.policy.can(act), f"{code}: policy allows unsupported {act}"


def test_per_platform_state_files_and_limit_clamping():
    import mirage_loop
    assert mirage_loop._state_path("xhs").endswith("interaction_state.json")     # unchanged file name
    assert mirage_loop._state_path("dy").endswith("interaction_state_dy.json")
    with _fast() as ml:
        lp = _loop(ml, _Page(), "dy", limits={"like": 9999, "follow": 2})
        assert lp.policy.limits["like"] == pa.get_adapter("dy").limits["like"], "limits must not raise caps"
        assert lp.policy.limits["follow"] == 2
        lp = _loop(ml, _Page(), "ks", conservative=True)
        assert lp.policy.limits["like"] == pa.get_adapter("ks").limits["like"] // 3


def test_dry_run_queries_the_platforms_own_selectors_and_never_clicks_or_navigates():
    with _fast() as ml:
        for code in ALL:
            a = pa.get_adapter(code)
            page = _Page(url=a.feed_url, card_href="/some/item")
            lp = _loop(ml, page, code)                      # dry_run defaults to True
            assert lp.dry_run is True
            cards = asyncio.run(lp._visible_cards())
            assert cards and page.queried[0] == (None, a.selectors["note_card"][0]), code
            page.queried.clear()
            asyncio.run(lp._decide_and_act(cards[0]))
            first_like = a.selectors["like"][0]
            hits = [q for q in page.queried if q[1] == first_like]
            assert hits, f"{code}: like selector {first_like!r} was never queried; got {page.queried}"
            if a.detail_mode == "inline":
                assert hits[0][0] == a.selectors["note_card"][0], f"{code}: inline action not scoped to the card"
            else:
                assert hits[0][0] is None
            assert page.mouse.downs == page.mouse.ups == 0, f"{code}: dry-run clicked"
            assert page.gotos == [] and page.backs == 0, f"{code}: dry-run navigated"
            assert lp.actor.scope is None


def test_unsupported_action_is_skipped_without_touching_the_page():
    with _fast() as ml:
        page = _Page()
        lp = _loop(ml, page, "wb")
        assert asyncio.run(lp.actor.collect_note()) is False
        assert page.queried == []
        lp = _loop(ml, page, "tieba")
        assert asyncio.run(lp.actor.follow_user()) is False
        assert page.queried == []
        for code in ALL:
            lp = _loop(ml, page, code)
            for _ in range(50):
                act = lp._pick_action()
                assert lp.adapter.supports(act), f"{code}: loop picked unsupported {act}"


def test_live_open_href_follows_same_site_link_then_goes_back():
    with _fast() as ml:
        page = _Page(url="https://www.bilibili.com/", card_href="/video/BV1xx411c7mD")
        lp = _loop(ml, page, "bili", dry_run=False)
        asyncio.run(lp._decide_and_act(_Loc(page, "card")))
        assert page.gotos == ["https://www.bilibili.com/video/BV1xx411c7mD"]
        assert page.backs == 1

        off = _Page(url="https://www.bilibili.com/", card_href="https://evil.example.com/x")
        lp = _loop(ml, off, "bili", dry_run=False)
        asyncio.run(lp._decide_and_act(_Loc(off, "card")))
        assert off.gotos == [] and off.backs == 0, "off-site link must not be followed"


def test_live_click_back_goes_back_only_after_real_navigation():
    with _fast() as ml:
        page = _Page(url="https://www.xiaohongshu.com/explore",
                     url_after_click="https://www.xiaohongshu.com/explore/abc")
        lp = _loop(ml, page, "xhs", dry_run=False)
        asyncio.run(lp._decide_and_act(_Loc(page, "card")))
        assert page.mouse.downs >= 1 and page.backs == 1

        still = _Page(url="https://www.xiaohongshu.com/explore")    # click did not navigate
        lp = _loop(ml, still, "xhs", dry_run=False)
        asyncio.run(lp._decide_and_act(_Loc(still, "card")))
        assert still.backs == 0, "went back without having left the feed"


def test_run_smoke_per_platform_dry_run():
    with _fast() as ml:
        for code in ALL:
            page = _Page()
            lp = _loop(ml, page, code, max_minutes=0, open_feed=True)
            asyncio.run(lp.run())
            assert page.gotos == [], f"{code}: open_feed navigated in dry-run"
            assert page.mouse.downs == 0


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
