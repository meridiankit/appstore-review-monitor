from __future__ import annotations

import httpx
from apify import Actor

from meridiankit_core.charge import apify_sink
from meridiankit_core.errors import ConfigError
from meridiankit_core.fetch import HttpFetcher

from .config import RunInput, load_input
from .constants import CHARGE_EVENT, STATE_STORE, SUMMARY_KEY
from .report import run_failed, status_message, summary
from .service import ReviewCollector
from .source import base_url

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko)"
ACCEPT = "application/json"
REQUEST_TIMEOUT_SECONDS = 30.0
CONNECT_TIMEOUT_SECONDS = 15.0
USE_APIFY_PROXY = "useApifyProxy"
PROXY_URLS = "proxyUrls"


async def proxy_url(cfg: RunInput) -> str | None:
    proxy_input = cfg.proxy_configuration or {}
    if not (proxy_input.get(USE_APIFY_PROXY) or proxy_input.get(PROXY_URLS)):
        return None
    proxy = await Actor.create_proxy_configuration(actor_proxy_input=proxy_input)
    return await proxy.new_url() if proxy else None


async def main() -> None:
    async with Actor:
        try:
            cfg, apps = load_input(await Actor.get_input())
        except ConfigError as exc:
            await Actor.fail(status_message=str(exc))
            return

        state = await Actor.open_key_value_store(name=STATE_STORE)
        async with httpx.AsyncClient(
            proxy=await proxy_url(cfg),
            headers={"User-Agent": USER_AGENT, "Accept": ACCEPT},
            timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS),
            follow_redirects=True,
        ) as client:
            collector = ReviewCollector(
                HttpFetcher(client, log=Actor.log),
                apify_sink(CHARGE_EVENT),
                state,
                base_url=base_url(),
                log=Actor.log,
            )
            results = await collector.run(cfg, apps)

        await Actor.set_value(SUMMARY_KEY, summary(results))
        message = status_message(results)
        if run_failed(results):
            await Actor.fail(status_message=message)
            return
        await Actor.set_status_message(message, is_terminal=True)
