Multi-Platform Anti-Crawl Reference

Mirage's five-layer method (behavior layer) applies to any platform you drive from your own Playwright script. `scripts/platform_adapters.py` has entries for the seven below (only Xiaohongshu selectors are verified on live pages). But anti-crawl strength varies wildly from platform to platform—this table helps you choose the corresponding approach and parameter conservatism.

## Anti-Crawl Strength Tiers

| Platform | Alias | Strength | Main anti-crawl mechanisms | Are the five layers enough? | Recommendation |
|------|------|------|-------------|---------|------|
| Douyin | `dy` | 🔴 Extremely high | a_bogus / X-Bogus signature + device fingerprint ttwid + strict behavioral risk control | Behavior layer required but not sufficient | Set SLEEP to 10s+, keep volume very low, signature is your script's job |
| Kuaishou | `ks` | 🟠 High | signature + did device identifier + risk control | Same as above | SLEEP 8s+, conservative |
| Zhihu | `zhihu` | 🟡 Medium | x-zse-96 signature + cookie validation | Behavior layer + signature | Default safe tier |
| Xiaohongshu | `xhs` | 🟡 Medium | x-s / x-t signature + behavioral risk control | Behavior layer + signature | Default safe tier |
| Weibo | `wb` | 🟡 Medium | cookie validation + legacy anti-crawl | Behavior layer is enough | Default safe tier |
| Bilibili | `bili` | 🟢 Medium-low | wbi signature (relatively simple) + loose risk control | Behavior layer has surplus | Can use normal tier |
| Tieba | `tieba` | 🟢 Low | basically no strong anti-crawl | Behavior layer has surplus | Can use normal / fast |

## Why “Hard to Counter”—a Two-Layer Defense

1. **Behavior layer (Mirage five layers)**: makes requests “look like a real person.” This layer is the most stable—no matter how the platform’s risk-control models change, “slower, with jitter, real Chrome, mouse movements” stays closer to how a person browses. **The same modules work on every platform above.**
2. **Signature layer (not part of Mirage)**: a_bogus / x-s / wbi, etc. This layer fails most easily, because platforms change their signature algorithms. A browser script that loads real pages lets the site sign its own requests. If you call the APIs directly, you need an actively maintained signing library (see [signature-layer.md](signature-layer.md)).

So the behavior layer and the signature layer are separate jobs. Mirage covers only the first.

## If you already have a MediaCrawler copy

MediaCrawler was [discontinued](https://github.com/NanmiCoder/MediaCrawler) on 2026-12-08 and its source was removed. These commands only work on a local copy you already have. Its signature code will not get upstream updates.

```bash
python scripts/apply_hardening.py <MediaCrawler-root> -p all --dry-run  # preview what changes on all 7 platforms
python scripts/apply_hardening.py <MediaCrawler-root> -p all            # harden all 7 platforms at once
python scripts/apply_hardening.py <MediaCrawler-root> -p dy             # harden Douyin only
python scripts/apply_hardening.py <MediaCrawler-root> -p all --check    # health check across all platforms
python scripts/apply_hardening.py <MediaCrawler-root> -p bili --revert  # revert one platform
```

> `cdp_browser.py` (L1) and `base_config.py` (L3) are shared across all platforms. When `-p all` is used, the first platform changes them and the rest are skipped idempotently; `core.py` (L2/L4/L5) is hardened independently per platform.

## CAPTCHA / Slider Handling

When a platform detects abnormal behavior, it may pop up a CAPTCHA or slider challenge. Mirage does
not solve these challenges. It treats one as a signal to stop: end the session, look at the radar, and
handle the challenge yourself in the browser. See [safe-usage.md](safe-usage.md) for what to do next.
