# examples/ Usage Examples

## File description

| File | Description |
|------|------|
| `bridges_quickref.py` | Templates for actively maintained libraries with clean APIs |
| `douyin_signature_bridge.py` | Reference template for bridging Douyin signing to F2 |
| `harden_all.sh` | Legacy route: common `apply_hardening.py` commands (Mac/Linux) |

## Quick start: the modules in your own script

Install from the repo root:

```bash
pip install -e ".[browser-plain]"
playwright install chromium
```

Save this as `my_script.py` and run it yourself. It opens a headed browser and visits `example.com`.
Replace the URL and `do_one` with your own logic, on your own test account.

```python
import asyncio

from playwright.async_api import async_playwright

from mirage.device_profile import DeviceProfile
from mirage.human_behavior import human_sleep, simulate_page_activity, warmup
from mirage.soft_ban_radar import SoftBanRadar


async def do_one(page, item) -> bool:
    return bool(await page.title())                    # your own logic


async def main():
    profile = DeviceProfile.from_seed("my-test-account")
    radar = SoftBanRadar(account="my-test-account")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        await context.add_init_script(script=profile.to_init_script())   # L1
        page = await context.new_page()
        await page.goto("https://example.com")
        await warmup()                                 # L4
        for item in range(3):                          # L3: small batches, one at a time
            radar.observe(ok=await do_one(page, item))
            if radar.assess().should_stop():           # degrading: stop for today
                break
            await simulate_page_activity(page)         # L5
            await human_sleep(6.0)                     # L2
        await browser.close()


asyncio.run(main())
```

More building blocks: `interaction_policy.Policy` (daily caps and minimum gaps),
`network_resilience.retry_async` and `CircuitBreaker`.

## More information

- Cross-platform differences: see `docs/cross-platform.md`
- Five-layer method: see `docs/anti-detection.md`
- Interaction engine usage: see `SKILL.md`

## Legacy route: if you already have a MediaCrawler copy

MediaCrawler was [discontinued](https://github.com/NanmiCoder/MediaCrawler) on 2026-12-08 and its
source was removed. These steps only work on a local copy you already have.

```bash
python scripts/apply_hardening.py /path/to/MediaCrawler --dry-run   # preview, writes nothing
python scripts/apply_hardening.py /path/to/MediaCrawler             # apply, with backups
python scripts/apply_hardening.py /path/to/MediaCrawler --check     # health check
python scripts/apply_hardening.py /path/to/MediaCrawler --revert    # restore from backups
```

On Windows, run the same commands in PowerShell or CMD. See `harden_all.sh` for more variants.
