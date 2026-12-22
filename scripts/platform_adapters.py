# -*- coding: utf-8 -*-
"""
platform_adapters.py — one data entry per platform for the interaction engine and MirageLoop.

Seven platforms (xhs, dy, ks, bili, wb, tieba, zhihu; the same set the legacy patcher handles)
are described here as **data**: selectors, which actions exist, how a feed item is opened, and
per-platform daily caps / minimum gaps. `human_interaction.XhsInteractor` and
`mirage_loop.MirageLoop` read this table; adding or fixing a platform means editing an entry,
not copying code.

Verification status (be honest about it):
  - xhs: the selectors were checked on live pages by the maintainer (they can still drift).
  - dy / ks / bili / wb / tieba / zhihu: **unverified** — semantic best guesses written without
    opening the sites. Check them on your own account (dry-run, which only moves the mouse)
    before any real run, and fix the entry here when they don't match.

Quotas: no platform entry may exceed `interaction_policy.DEFAULT_LIMITS` or go below
`interaction_policy.MIN_GAP`; stricter platforms get lower caps and longer gaps. A unit test
enforces this, so the table can only become more conservative than the defaults.

⚠️ DO NOT TRANSLATE the Chinese strings in the selectors below. They are not prose — they are
the literal aria-label / button text rendered by these Chinese-language sites. Replacing
赞 / 收藏 / 关注 / 评论 with English would make every selector silently match nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Mapping, Optional

# Actions the interaction engine knows about. `comment` is never chosen by MirageLoop on its own
# (it needs text you write); it is available through `XhsInteractor.comment_note(text)`.
ACTIONS = ("like", "collect", "follow", "comment")

# How a feed item is opened before acting on it:
#   click_back — click the card (same tab), act on the detail page, then go back
#   open_href  — read the card's link and navigate to it in the same tab (cards that would
#                otherwise open a new tab), act, then go back; only same-site links are followed
#   inline     — the action buttons live on the feed item itself: act inside the card, no navigation
DETAIL_MODES = ("click_back", "open_href", "inline")


@dataclass(frozen=True)
class PlatformAdapter:
    code: str
    name: str
    feed_url: str
    allowed_hosts: tuple                       # host suffixes open_href may navigate to
    detail_mode: str
    selectors: Mapping[str, List[str]]         # element -> fallback selector list, in order
    limits: Mapping[str, int]                  # daily caps, supported actions only
    min_gap: Mapping[str, int]                 # minimum seconds between two of the same action
    action_weights: Mapping[str, float]        # loop's like/collect/follow mix (renormalized)
    unsupported: Mapping[str, str] = field(default_factory=dict)   # action -> reason
    verified: FrozenSet[str] = frozenset()     # elements whose selectors were checked live
    platform_tz: str = "Asia/Shanghai"
    notes: str = ""

    # ---- queries ---------------------------------------------------------------
    def supports(self, action: str) -> bool:
        return action in ACTIONS and action not in self.unsupported

    def supported_actions(self) -> List[str]:
        return [a for a in ACTIONS if self.supports(a)]

    def is_verified(self, element: str) -> bool:
        return element in self.verified

    def unverified_elements(self) -> List[str]:
        return [k for k in self.selectors if k not in self.verified]

    def loop_weights(self) -> Dict[str, float]:
        """like/collect/follow weights for MirageLoop, unsupported actions dropped, summing to 1."""
        w = {a: v for a, v in self.action_weights.items()
             if self.supports(a) and a != "comment" and v > 0}
        total = sum(w.values())
        return {a: v / total for a, v in w.items()} if total else {}


_CARD_FOLLOW = "button:has-text('关注'):not(:has-text('已关注'))"

ADAPTERS: Dict[str, PlatformAdapter] = {
    # -------------------------------------------------------------------------------------
    # Xiaohongshu — selectors checked on live pages by the maintainer
    # -------------------------------------------------------------------------------------
    "xhs": PlatformAdapter(
        code="xhs", name="Xiaohongshu",
        feed_url="https://www.xiaohongshu.com/explore",
        allowed_hosts=("xiaohongshu.com",),
        detail_mode="click_back",
        selectors={
            "note_card":    ["section.note-item", "a[href*='/explore/']", "[data-type='note']"],
            "like":         ["[aria-label*='赞']", "[aria-label*='like']",
                             "span.like-wrapper", ".interact-container .like-active, .interact-container .like"],
            "collect":      ["[aria-label*='收藏']", "span.collect-wrapper", ".collect"],
            "follow":       [_CARD_FOLLOW, "[aria-label='关注']", ".follow-button:not(.followed)"],
            "comment_box":  ["[contenteditable='true']", "textarea[placeholder*='评论']",
                             "div.comment-input"],
            "comment_send": ["button:has-text('发送')", "button:has-text('发布')", ".submit"],
        },
        limits={"like": 150, "follow": 30, "collect": 80, "comment": 20},
        min_gap={"like": 25, "follow": 120, "collect": 40, "comment": 180},
        action_weights={"like": 0.70, "collect": 0.20, "follow": 0.10},
        verified=frozenset({"note_card", "like", "collect", "follow", "comment_box", "comment_send"}),
    ),

    # -------------------------------------------------------------------------------------
    # Douyin — UNVERIFIED. The web feed is a vertical player: the action bar sits on the active
    # video, so actions run inline on that item. Strictest anti-bot of the seven → lowest caps.
    # -------------------------------------------------------------------------------------
    "dy": PlatformAdapter(
        code="dy", name="Douyin",
        feed_url="https://www.douyin.com/",
        allowed_hosts=("douyin.com",),
        detail_mode="inline",
        selectors={
            "note_card":    ["[data-e2e='feed-active-video']", ".video-feed-item",
                             "[data-testid='video-item']"],
            "like":         ["[aria-label*='点赞']", "[data-e2e='video-player-digg']",
                             "[data-e2e='like-icon']", "button:has-text('赞')"],
            "collect":      ["[aria-label*='收藏']", "[data-e2e='video-player-collect']"],
            "follow":       [_CARD_FOLLOW, "[data-e2e='feed-follow-icon']",
                             "[data-e2e='follow-button']", "[aria-label='关注']"],
            "comment_box":  ["[data-e2e='comment-input']", "[contenteditable='true']",
                             "textarea[placeholder*='评论']"],
            "comment_send": ["button:has-text('发送')", "[data-e2e='comment-send']",
                             "button:has-text('发布')"],
        },
        limits={"like": 60, "follow": 10, "collect": 30, "comment": 5},
        min_gap={"like": 40, "follow": 180, "collect": 60, "comment": 300},
        action_weights={"like": 0.75, "collect": 0.15, "follow": 0.10},
        notes="very high anti-bot strength; keep sessions short",
    ),

    # -------------------------------------------------------------------------------------
    # Kuaishou — UNVERIFIED. Web feed is also a player with an action bar on the item.
    # -------------------------------------------------------------------------------------
    "ks": PlatformAdapter(
        code="ks", name="Kuaishou",
        feed_url="https://www.kuaishou.com/",
        allowed_hosts=("kuaishou.com",),
        detail_mode="inline",
        selectors={
            "note_card":    [".video-container", "[class*='video-card']", "[class*='feed-item']"],
            "like":         ["[aria-label*='点赞']", "[aria-label*='赞']", "[class*='like-icon']",
                             ".like-btn"],
            "collect":      ["[aria-label*='收藏']", "[class*='collect-icon']", ".collect-btn"],
            "follow":       [_CARD_FOLLOW, "[class*='follow-btn']:not([class*='followed'])"],
            "comment_box":  ["textarea[placeholder*='评论']", "input[placeholder*='评论']",
                             "[contenteditable='true']"],
            "comment_send": ["button:has-text('发送')", "button:has-text('发布')"],
        },
        limits={"like": 80, "follow": 15, "collect": 40, "comment": 8},
        min_gap={"like": 35, "follow": 180, "collect": 60, "comment": 300},
        action_weights={"like": 0.75, "collect": 0.15, "follow": 0.10},
        notes="high anti-bot strength",
    ),

    # -------------------------------------------------------------------------------------
    # Bilibili — UNVERIFIED. Home cards open a new tab, so the loop follows the card's link in
    # the same tab instead. "Collect" opens a folder picker (choose a folder, then confirm), which
    # the single-click model can't do honestly → unsupported.
    # -------------------------------------------------------------------------------------
    "bili": PlatformAdapter(
        code="bili", name="Bilibili",
        feed_url="https://www.bilibili.com/",
        allowed_hosts=("bilibili.com",),
        detail_mode="open_href",
        selectors={
            "note_card":    [".bili-video-card a[href*='/video/']", ".video-card a[href*='/video/']",
                             "a[href*='/video/BV']"],
            "like":         ["[aria-label*='点赞']", ".video-like", ".video-toolbar-left .like",
                             "[title*='点赞']"],
            "follow":       [_CARD_FOLLOW, ".follow-btn:not(.following)", "[aria-label='关注']"],
            "comment_box":  ["textarea[placeholder*='评论']", "#comment-box textarea",
                             "[contenteditable='true']"],
            "comment_send": ["button:has-text('发布')", ".comment-submit", "button:has-text('发送')"],
        },
        limits={"like": 100, "follow": 20, "comment": 10},
        min_gap={"like": 30, "follow": 150, "comment": 240},
        action_weights={"like": 0.85, "follow": 0.15},
        unsupported={"collect": "collecting opens a folder picker that needs a choice and a confirm; "
                                "not a single human-like click"},
    ),

    # -------------------------------------------------------------------------------------
    # Weibo — UNVERIFIED. Like / comment / follow sit on the feed card. Collect lives in
    # the card's overflow menu, not as a button → unsupported.
    # -------------------------------------------------------------------------------------
    "wb": PlatformAdapter(
        code="wb", name="Weibo",
        feed_url="https://weibo.com/",
        allowed_hosts=("weibo.com",),
        detail_mode="inline",
        selectors={
            "note_card":    ["article[class*='Feed']", "[class*='Feed_body']", ".card-wrap"],
            "like":         ["[aria-label*='赞']", "button[title*='赞']", "[class*='toolbar_like']"],
            "follow":       [_CARD_FOLLOW, "[aria-label='关注']"],
            "comment_box":  ["textarea[placeholder*='评论']", "textarea[placeholder*='发布你的评论']"],
            "comment_send": ["button:has-text('评论')", "button:has-text('发送')"],
        },
        limits={"like": 100, "follow": 20, "comment": 10},
        min_gap={"like": 30, "follow": 150, "comment": 240},
        action_weights={"like": 0.85, "follow": 0.15},
        unsupported={"collect": "collect is inside the card's overflow menu, not a direct button"},
    ),

    # -------------------------------------------------------------------------------------
    # Tieba — UNVERIFIED. Thread titles open a new tab, so the loop follows the link in the same
    # tab. The follow button on a thread page follows the forum, not the author → follow unsupported.
    # -------------------------------------------------------------------------------------
    "tieba": PlatformAdapter(
        code="tieba", name="Tieba",
        feed_url="https://tieba.baidu.com/",
        allowed_hosts=("tieba.baidu.com",),
        detail_mode="open_href",
        selectors={
            "note_card":    ["a.j_th_tit", ".threadlist_title a", "a[href*='/p/']"],
            "like":         ["[aria-label*='赞']", "[class*='agree']", "[title*='点赞']"],
            "collect":      ["[aria-label*='收藏']", "a:has-text('收藏')", "[class*='collect']"],
            "comment_box":  ["#ueditor_replace", "[contenteditable='true']", "textarea[placeholder*='回复']"],
            "comment_send": ["button:has-text('发表')", "a:has-text('发表')"],
        },
        limits={"like": 80, "collect": 30, "comment": 10},
        min_gap={"like": 30, "collect": 60, "comment": 240},
        action_weights={"like": 0.80, "collect": 0.20},
        unsupported={"follow": "the follow button on a thread page follows the forum, not the author"},
    ),

    # -------------------------------------------------------------------------------------
    # Zhihu — UNVERIFIED. Feed items carry the upvote (= like) and collect buttons inline; follow buttons
    # mostly show on answer / profile pages, so on the feed it is often simply not found.
    # -------------------------------------------------------------------------------------
    "zhihu": PlatformAdapter(
        code="zhihu", name="Zhihu",
        feed_url="https://www.zhihu.com/",
        allowed_hosts=("zhihu.com",),
        detail_mode="inline",
        selectors={
            "note_card":    [".TopstoryItem", ".Feed", ".ContentItem"],
            "like":         ["button[aria-label*='赞同']", "button.VoteButton--up",
                             "button:has-text('赞同')"],
            "collect":      ["button:has-text('收藏')", "[aria-label*='收藏']"],
            "follow":       [_CARD_FOLLOW, "button.FollowButton:not(.is-active)"],
            "comment_box":  ["[contenteditable='true']", "textarea[placeholder*='评论']"],
            "comment_send": ["button:has-text('发布')", "button:has-text('发送')"],
        },
        limits={"like": 80, "follow": 15, "collect": 40, "comment": 8},
        min_gap={"like": 35, "follow": 180, "collect": 60, "comment": 300},
        action_weights={"like": 0.70, "collect": 0.20, "follow": 0.10},
    ),
}

PLATFORM_CODES = tuple(ADAPTERS)


def get_adapter(platform: Optional[str] = "xhs") -> PlatformAdapter:
    """Return the adapter for a platform code. Unknown codes raise instead of silently
    falling back to Xiaohongshu (which would run xhs selectors on another site)."""
    code = (platform or "xhs").strip().lower()
    try:
        return ADAPTERS[code]
    except KeyError:
        raise ValueError(f"unknown platform {platform!r}; choose one of: {', '.join(PLATFORM_CODES)}") from None


def support_table() -> List[Dict[str, str]]:
    """Rows for docs / CLI: per platform, each action as 'verified' / 'unverified' / 'unsupported'."""
    rows = []
    for code, a in ADAPTERS.items():
        row = {"platform": code}
        for act in ACTIONS:
            if not a.supports(act):
                row[act] = "unsupported"
            else:
                el = "comment_box" if act == "comment" else act
                row[act] = "verified" if a.is_verified(el) else "unverified"
        rows.append(row)
    return rows
