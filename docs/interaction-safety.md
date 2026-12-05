# Interaction Safety Handbook

Mirage's interaction engine does restrained browsing with a little interaction (like / follow / collect / comment) on your own account, on any of the seven platforms the hardening route covers. But **interaction and scraping are completely different in nature** — it has real external consequences (actually liking strangers' posts, actually posting comments), and it is the most sensitive area for risk control. Please read this handbook thoroughly.

## What this is / is not

- **Is**: a human-like, restrained interaction assistant — it gently interacts with content you're interested in like a real person, at a pace slower and more restrained than manual operation.
- **Is not**: a bulk engagement machine or zombie-account matrix tool. Mirage does not crack signatures, bypass CAPTCHAs, or farm zombie accounts.

## Platforms and selector status

`MirageLoop(page, platform=...)` and `XhsInteractor(page, platform=...)` accept `xhs`, `dy`, `ks`, `bili`, `wb`, `tieba` and `zhihu`. Each platform is one data entry in [`scripts/platform_adapters.py`](../scripts/platform_adapters.py): selectors, which actions exist, how a feed item is opened, daily caps and minimum gaps. An unknown code raises an error instead of silently running Xiaohongshu selectors on another site.

| Platform | like | collect | follow | comment | feed item opened by |
|---|---|---|---|---|---|
| `xhs` Xiaohongshu | verified | verified | verified | verified | `click_back` |
| `dy` Douyin | unverified | unverified | unverified | unverified | `inline` |
| `ks` Kuaishou | unverified | unverified | unverified | unverified | `inline` |
| `bili` Bilibili | unverified | unsupported | unverified | unverified | `open_href` |
| `wb` Weibo | unverified | unsupported | unverified | unverified | `inline` |
| `tieba` Tieba | unverified | unverified | unsupported | unverified | `open_href` |
| `zhihu` Zhihu | unverified | unverified | unverified | unverified | `inline` |

- **verified**: the selectors were checked on live pages by the maintainer. Pages change, so they can still drift.
- **unverified**: semantic best guesses written without opening the site. **Check them on your own account before use**: run in dry-run (the default), which only moves the mouse onto what it found and prints it. If it reports "button not found" or lands on the wrong element, fix the entry in `platform_adapters.py`.
- **unsupported**: skipped cleanly, never attempted. Bilibili's collect opens a folder picker (choose a folder, then confirm), Weibo's collect is inside an overflow menu, and the follow button on a Tieba thread follows the forum rather than the author. These are assessments made without live checks too.
- Opened by: `click_back` clicks the card and goes back afterwards; `open_href` follows the card's link in the same tab (only links on the platform's own domain) and goes back; `inline` acts on the buttons inside the feed item itself, without navigating. Dry-run never navigates.

The loop itself never comments (a comment needs text you wrote); `comment_note(text)` is there for you to call.

### Per-platform daily caps

Each platform's caps are at or below the global defaults, and its minimum gaps at or above them (a unit test enforces this). Stricter platforms get less. `MirageLoop(limits={...})` can lower a cap, never raise it; `conservative=True` cuts every cap to 1/3. Counters are kept per platform (`~/.mirage/interaction_state_<platform>.json`; Xiaohongshu keeps the original `interaction_state.json`).

| Platform | like | collect | follow | comment | min gap like / follow (s) |
|---|---|---|---|---|---|
| `xhs` | 150 | 80 | 30 | 20 | 25 / 120 |
| `dy` | 60 | 30 | 10 | 5 | 40 / 180 |
| `ks` | 80 | 40 | 15 | 8 | 35 / 180 |
| `bili` | 100 | — | 20 | 10 | 30 / 150 |
| `wb` | 100 | — | 20 | 10 | 30 / 150 |
| `tieba` | 80 | 30 | — | 10 | 30 / — |
| `zhihu` | 80 | 40 | 15 | 8 | 35 / 180 |

These are conservative empirical values, not measured platform limits.

## Security iron rules (written into the code, not just suggestions)

1. **dry-run is on by default**: by default it only moves the mouse into place and prints "what it would do", **does not actually click**. Real interaction must be explicitly enabled with `dry_run=False` / `--live`.
2. **Only use alt accounts; never touch your main account**. If interaction gets an account in trouble, the whole account is implicated.
3. **Conservative daily caps**: per platform, see the table above (Xiaohongshu: likes 150 / follows 30 / collects 80 / comments 20 per day). For new accounts, enable `conservative=True` to cut these to 1/3.
4. **AI will never run live for you**: interaction has real consequences; live operations must be initiated by you personally.

## Risk by action (from high to low)

| Action | Risk | Notes |
|------|------|------|
| **Comment** | 🔴 Highest | Content risk control is strictest: repetition/advertising words/links/@ mentions are most likely to be judged as violations or even lead to a ban. Content must be natural, varied, and relevant to the note. |
| **Follow** | 🟠 High | Frequent follow/unfollow easily triggers throttling; accounts have an overall follow cap. Keep it restrained daily. |
| **Collect/Like** | 🟡 Medium | Relatively safe, but **instant likes and regular intervals are a major taboo** — Mirage avoids this with minimum interval + jitter + dwell first. |

## Pacing recommendations (already built into the ultimate loop)

- **Lots of browsing + little interaction** (`interact_prob` 0.1~0.2, i.e. out of every 10 items viewed, interact at most 1–2 times).
- No instant likes (dwell and read first), random order, natural intervals, occasional zoning out.
- Split daily usage into several sessions; don't hammer continuously; after several days in a row, rest 1–2 days.
- **One account, yours.** Mirage is not for running several accounts; platforms link accounts that share a network or device, and that is not something to engineer around.

## What to do if warned / throttled

1. If the loop detects "CAPTCHA / operation too frequent / account abnormal", it will **automatically trip the circuit breaker and stop**.
2. Don't interact any more that day; let the account rest.
3. Next time switch to `conservative=True` and lower the volume further.
4. Confirm you're using an alt account; if you accidentally used your main account, stop immediately.
5. If you keep getting warnings, rest for a few days; don't push through.

## Honest disclaimer

- **Reduces the probability of being misjudged by risk control; does not guarantee zero bans**. Any automated interaction carries the risk of throttling or account bans; be mentally prepared.
- Interaction has **real external consequences** (actually liking other people's posts, actually posting comments); all consequences are the user's own responsibility.
- Most platforms' terms already prohibit automated interaction; this tool doesn't change that. **Only operate your own account**, keep frequency reasonable, and do not use it for engagement manipulation, unfair competition, or any prohibited purpose.