import asyncio
import random
import re
import string
import aiohttp

BASE_URL = "https://dzr.fm/al/"
DEEZER_ORIGIN = "https://www.deezer.com"
GW_URL = f"{DEEZER_ORIGIN}/ajax/gw-light.php"
CONCURRENT_REQUESTS = 200
SEMAPHORE_LIMIT = 80
GW_SEMAPHORE_LIMIT = 8
TIMEOUT = 15
HTML_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Pragma": "no-cache",
}
GW_HEADERS = {
    "User-Agent": HTML_HEADERS["User-Agent"],
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Origin": DEEZER_ORIGIN,
}
_VALIDATE_PATH = re.compile(r"/activate/([^/]+)/validate", re.IGNORECASE)
_KNOWN_ERROR_CODES = frozenset({
    "SUBSCRIPTION_EXPIRED",
    "SUBSCRIPTION_ALREADY_LINKED",
    "SUBSCRIPTION_NOT_FOUND",
    "ACTIVATION_NOT_FOUND",
    "SHORLINK_NOT_FOUND",
    "SHORTLINK_NOT_FOUND",
})
_partner_legacy_cache: dict[str, int] = {}
_partner_locks: dict[str, asyncio.Lock] = {}
_gw_semaphore: asyncio.Semaphore | None = None


def generate_code(length: int = 6) -> str:
    return "".join(random.choices(string.ascii_letters, k=length))

def extract_token(text: str) -> str | None:
    match = re.search(r"token=([^&\s\"']+)", text)
    return match.group(1) if match else None

def extract_partner_slug(url: str) -> str | None:
    match = _VALIDATE_PATH.search(url)
    return match.group(1).lower() if match else None

def _build_validate_url(partner: str, token: str) -> str:
    return f"{DEEZER_ORIGIN}/fr/activate/{partner}/validate?token={token}"

def _url_is_error_page(url: str) -> bool:
    return "/activate/error" in url.lower()

def _response_has_error_redirect(resp: aiohttp.ClientResponse) -> bool:
    for hop in resp.history:
        if _url_is_error_page(str(hop.url)):
            return True
    return _url_is_error_page(str(resp.url))

def is_false_positive(final_url: str, text: str) -> bool:
    lower_url = final_url.lower()
    if "/activate/error" in lower_url:
        return True
    for code in _KNOWN_ERROR_CODES:
        if f"error={code.lower()}" in lower_url:
            return True
    upper = text.upper()
    if any(code in upper for code in _KNOWN_ERROR_CODES):
        return True
    return False

def is_valid_activation(final_url: str, partner: str) -> bool:
    slug = partner.lower()
    lower = final_url.lower()
    return f"/activate/{slug}/validate" in lower and "token=" in lower

def _parse_activation_url(url: str) -> tuple[str, str] | None:
    if _url_is_error_page(url):
        return None
    partner = extract_partner_slug(url)
    token = extract_token(url)
    if partner and token:
        return partner, token
    return None

def _extract_partner_from_response(resp: aiohttp.ClientResponse, text: str) -> str | None:
    for hop in resp.history:
        partner = extract_partner_slug(str(hop.url))
        if partner:
            return partner
    partner = extract_partner_slug(str(resp.url))
    if partner:
        return partner
    match = re.search(r"/activate/([^/\"'\s]+)/validate", text, re.IGNORECASE)
    if match:
        return match.group(1).lower()
    return None

def _get_gw_semaphore() -> asyncio.Semaphore:
    global _gw_semaphore
    if _gw_semaphore is None:
        _gw_semaphore = asyncio.Semaphore(GW_SEMAPHORE_LIMIT)
    return _gw_semaphore

def _gw_response_is_error(response: dict | None) -> bool:
    if not response:
        return True
    err = response.get("error")
    if err is None:
        return True
    if isinstance(err, list):
        return len(err) > 0
    if isinstance(err, dict):
        return len(err) > 0
    return True

async def _gw_call(
    session: aiohttp.ClientSession,
    method: str,
    data: dict,
    *,
    referer: str | None = None,
) -> dict | None:
    params = {
        "method": method,
        "input": "3",
        "api_version": "1.0",
        "api_token": "",
        "cid": str(random.randint(0, 999_999_999)),
    }
    headers = dict(GW_HEADERS)
    if referer:
        headers["Referer"] = referer
    async with _get_gw_semaphore():
        try:
            async with session.post(
                GW_URL,
                params=params,
                headers=headers,
                json=data,
                timeout=TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    return None
                return await resp.json(content_type=None)
        except (asyncio.TimeoutError, aiohttp.ClientError, ValueError):
            return None


def _partner_lock(slug: str) -> asyncio.Lock:
    if slug not in _partner_locks:
        _partner_locks[slug] = asyncio.Lock()
    return _partner_locks[slug]

async def _get_partner_legacy_id(session: aiohttp.ClientSession, partner: str) -> int | None:
    cached = _partner_legacy_cache.get(partner)
    if cached is not None:
        return cached
    async with _partner_lock(partner):
        cached = _partner_legacy_cache.get(partner)
        if cached is not None:
            return cached
        response = await _gw_call(
            session,
            "activate.getPartnersActivationPageData",
            {"PARTNER_SLUG": partner},
            referer=f"{DEEZER_ORIGIN}/fr/activate/{partner}",
        )
        if _gw_response_is_error(response):
            return None
        results = response.get("results") if response else None
        legacy_id = results.get("legacyId") if isinstance(results, dict) else None
        if legacy_id is None:
            return None
        legacy_int = int(legacy_id)
        _partner_legacy_cache[partner] = legacy_int
        return legacy_int

async def _confirm_token_live(
    session: aiohttp.ClientSession,
    partner: str,
    token: str,
) -> bool | None:
    legacy_id = await _get_partner_legacy_id(session, partner)
    if legacy_id is None:
        return None
    referer = _build_validate_url(partner, token)
    response = await _gw_call(
        session,
        "activate.validateActivationLink",
        {"TOKEN": token, "PARTNER_LEGACY_ID": legacy_id},
        referer=referer,
    )
    if response is None:
        return None
    if _gw_response_is_error(response):
        return False
    return True


async def _http_validate(
    session: aiohttp.ClientSession,
    partner: str,
    token: str,
) -> str | None:
    url = _build_validate_url(partner, token)
    try:
        async with session.get(
            url, headers=HTML_HEADERS, timeout=TIMEOUT, allow_redirects=True
        ) as resp:
            final_url = str(resp.url)
            text = await resp.text()
            if _response_has_error_redirect(resp) or is_false_positive(final_url, text):
                return None
            if is_valid_activation(final_url, partner):
                return url
    except (asyncio.TimeoutError, aiohttp.ClientError):
        pass
    return None

async def verify_activation(
    session: aiohttp.ClientSession,
    partner: str,
    token: str,
) -> str | None:
    url = await _http_validate(session, partner, token)
    if not url:
        return None
    live = await _confirm_token_live(session, partner, token)
    if live is False:
        return None
    return url

async def check_short_link_core(
    session: aiohttp.ClientSession,
    short_link: str,
) -> tuple[str, str, str | None]:
    try:
        async with session.get(
            short_link, headers=HTML_HEADERS, timeout=TIMEOUT, allow_redirects=True
        ) as resp:
            text = await resp.text()
            if "SHORLINK_NOT_FOUND" in text or resp.status in (404, 410):
                return "invalid", short_link, None
            if _response_has_error_redirect(resp):
                return "false_positive", short_link, None
            token = extract_token(text) or extract_token(str(resp.url))
            if not token:
                return "invalid", short_link, None
            partner = _extract_partner_from_response(resp, text)
            if not partner:
                return "invalid", short_link, None
            activation_url = await verify_activation(session, partner, token)
            if activation_url:
                return "valid", short_link, activation_url
            return "false_positive", short_link, _build_validate_url(partner, token)
    except asyncio.TimeoutError:
        return "invalid", short_link, None
    except Exception:
        return "invalid", short_link, None

async def check_short_link(
    session: aiohttp.ClientSession,
    semaphore: asyncio.Semaphore,
    short_link: str,
) -> tuple[str, str, str | None]:
    async with semaphore:
        return await check_short_link_core(session, short_link)

async def recheck_stock_entry(
    session: aiohttp.ClientSession,
    short: str | None,
    activation: str,
) -> tuple[str | None, bool]:
    partner: str | None = None
    token: str | None = None
    if short:
        try:
            async with session.get(
                short, headers=HTML_HEADERS, timeout=TIMEOUT, allow_redirects=True
            ) as resp:
                text = await resp.text()
                if _response_has_error_redirect(resp) or "SHORLINK_NOT_FOUND" in text:
                    return None, True
                token = extract_token(text) or extract_token(str(resp.url))
                partner = _extract_partner_from_response(resp, text)
        except (asyncio.TimeoutError, aiohttp.ClientError):
            pass
    if not partner or not token:
        parsed = _parse_activation_url(activation)
        if parsed:
            partner, token = parsed
    if not partner or not token:
        return None, True
    url = await _http_validate(session, partner, token)
    if not url:
        try:
            async with session.get(
                _build_validate_url(partner, token),
                headers=HTML_HEADERS,
                timeout=TIMEOUT,
                allow_redirects=True,
            ) as resp:
                if _response_has_error_redirect(resp):
                    return None, True
                if is_false_positive(str(resp.url), await resp.text()):
                    return None, True
        except (asyncio.TimeoutError, aiohttp.ClientError):
            return None, False
        return None, False
    live = await _confirm_token_live(session, partner, token)
    if live is False:
        return None, True
    return url, False


def make_session() -> aiohttp.ClientSession:
    connector = aiohttp.TCPConnector(
        limit=SEMAPHORE_LIMIT + GW_SEMAPHORE_LIMIT + 16,
        limit_per_host=SEMAPHORE_LIMIT + GW_SEMAPHORE_LIMIT + 16,
        ttl_dns_cache=300,
        enable_cleanup_closed=True,
    )
    return aiohttp.ClientSession(
        connector=connector,
        timeout=aiohttp.ClientTimeout(total=TIMEOUT),
        trust_env=True,
    )
