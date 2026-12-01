"""Contract checks derived from CLI lib/api.js; no live requests."""

import json
import traceback

import httpx
import pytest

from mrscraper import APIError, AuthenticationError, MrScraper, NetworkError

URL = "https://example.com/page?a=1&b=two"
SERVICES = (
    "status",
    "scrape_html",
    "scrape_markdown",
    "get_screenshot",
    "scrape_brand",
    "scrape_json",
    "web_search",
)


def test_public_services():
    assert {
        name for name, fn in vars(MrScraper).items() if not name.startswith("_") and callable(fn)
    } == set(SERVICES)


async def test_token_falls_back_to_the_token_then_the_key_variable(monkeypatch):
    sent = []

    def handler(request):
        sent.append(request.headers["x-api-token"])
        return httpx.Response(200, json={})

    monkeypatch.setenv("MRSCRAPER_API_TOKEN", "token-variable")
    monkeypatch.setenv("MRSCRAPER_API_KEY", "key-variable")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await MrScraper("explicit-token", http_client=http).status()
        await MrScraper(http_client=http).status()
        monkeypatch.delenv("MRSCRAPER_API_TOKEN")
        await MrScraper(http_client=http).status()
    assert sent == ["explicit-token", "token-variable", "key-variable"]


@pytest.mark.parametrize("name", SERVICES)
async def test_service_contract(recorded, name):
    client, calls = recorded
    args = () if name == "status" else ("  web scraping  " if name == "web_search" else URL,)
    result = await getattr(client, name)(*args)
    req = calls[0]
    assert req.method == "GET"
    assert not req.content
    assert req.headers["authorization"] == "Bearer test-token"
    assert req.headers["x-api-token"] == "test-token"
    assert "token" not in req.url.params
    assert result["status_code"] == 200
    params = dict(req.url.params)
    if name == "status":
        assert req.url.path == "/api/v1/subscription-accounts"
        assert req.extensions["timeout"]["read"] == 600
        return
    assert req.url.host == "api.mrscraper.com"
    if name == "scrape_brand":
        expected_brand = {"action": "brand-scraping", "url": URL, "bundle": "none"}
        assert params == expected_brand
        assert list(params) == list(expected_brand)
        assert req.extensions["timeout"]["read"] == 120
        return
    if name == "web_search":
        assert req.extensions["timeout"]["read"] == 120
        assert params == {"action": "websearch", "query": "web scraping", "numResults": "10"}
        return
    # Documented request order: timeout, warmStart, blockResources, then saving and caching.
    loading = {"timeout": "300", "warmStart": "false", "blockResources": "false"}
    saving = {"saveResult": "true", "maxAge": "0"}
    expected = {
        "scrape_html": {
            "url": URL,
            "html": "true",
            "markdown": "false",
            **loading,
            **saving,
            "screenshot": "false",
        },
        "scrape_markdown": {
            "url": URL,
            "markdown": "true",
            "html": "false",
            "screenshot": "false",
            **loading,
            **saving,
        },
        "get_screenshot": {
            "url": URL,
            "screenshot": "full",
            "html": "false",
            "markdown": "false",
            "browserRendering": "true",
            "timeout": "300",
            **saving,
        },
        "scrape_json": {
            "url": URL,
            "prompt": "Extract all data as complete as possible.",
            "agent": "general",
            "html": "true",
            **loading,
            **saving,
            "screenshot": "false",
        },
    }[name]
    assert params == expected
    assert list(params) == list(expected)
    assert req.extensions["timeout"]["read"] == 330


async def test_page_options_map_to_documented_fields_in_order(recorded):
    client, calls = recorded
    shared = {
        "timeout": 330,
        "wait_for_selector": " .ready ",
        "geo_code": "ID",
        "max_age": 604800000,
        "max_retries": 0,
        "token_cap": 20,
    }
    loading = {"browser_rendering": False, "warm_start": True, "block_resources": True}
    cookies = " cookie_name=value "
    await client.scrape_html(URL, **shared, **loading, screenshot=True, cookies=cookies)
    await client.scrape_markdown(URL, **shared, **loading, cookies=cookies)
    await client.get_screenshot(URL, screenshot="1920x1080-75", **shared, cookies=cookies)
    await client.scrape_json(
        URL, "Extract prices", **shared, **loading, html=False, screenshot=True
    )
    # saveResult is always true; tokenCap follows it when set.
    wire_shared = [
        ("timeout", "330"),
        ("waitForSelector", ".ready"),
        ("geoCode", "id"),
        ("saveResult", "true"),
        ("tokenCap", "20"),
        ("maxAge", "604800000"),
        ("maxRetries", "0"),
    ]
    # waitForSelector sends browserRendering=true even when browser_rendering is False.
    wire_loading = [("warmStart", "true"), ("blockResources", "true")]
    html, markdown, screenshot, json_request = (
        list(call.url.params.multi_items()) for call in calls
    )
    assert html == [
        ("url", URL),
        ("html", "true"),
        ("markdown", "false"),
        ("browserRendering", "true"),
        wire_shared[0],
        *wire_loading,
        *wire_shared[1:],
        ("screenshot", "true"),
        ("cookies", "cookie_name=value"),
    ]
    assert markdown == [
        ("url", URL),
        ("markdown", "true"),
        ("html", "false"),
        ("screenshot", "false"),
        ("browserRendering", "true"),
        wire_shared[0],
        *wire_loading,
        *wire_shared[1:],
        ("cookies", "cookie_name=value"),
    ]
    assert screenshot == [
        ("url", URL),
        ("screenshot", "1920x1080-75"),
        ("html", "false"),
        ("markdown", "false"),
        ("browserRendering", "true"),
        *wire_shared,
        ("cookies", "cookie_name=value"),
    ]
    assert json_request == [
        ("url", URL),
        ("prompt", "Extract prices"),
        ("agent", "general"),
        ("html", "false"),
        ("browserRendering", "true"),
        wire_shared[0],
        *wire_loading,
        *wire_shared[1:],
        ("screenshot", "true"),
    ]
    assert [call.extensions["timeout"]["read"] for call in calls] == [360, 360, 360, 360]


@pytest.mark.parametrize(
    "method,args,options,query",
    [
        (
            "scrape_html",
            ("https://example.com",),
            {
                "browser_rendering": True,
                "warm_start": True,
                "wait_for_selector": "body",
                "timeout": 120,
                "token_cap": 20,
                "cookies": "cookie_name=value",
            },
            "url=https%3A%2F%2Fexample.com&html=true&markdown=false&browserRendering=true"
            "&timeout=120&warmStart=true&blockResources=false&waitForSelector=body"
            "&saveResult=true&tokenCap=20&maxAge=0&screenshot=false&cookies=cookie_name%3Dvalue",
        ),
        (
            "scrape_markdown",
            ("https://example.com",),
            {
                "warm_start": True,
                "max_age": 86400000,
                "token_cap": 20,
                "cookies": "cookie_name=value",
            },
            "url=https%3A%2F%2Fexample.com&markdown=true&html=false&screenshot=false"
            "&timeout=300&warmStart=true&blockResources=false&saveResult=true&tokenCap=20"
            "&maxAge=86400000&cookies=cookie_name%3Dvalue",
        ),
        (
            "get_screenshot",
            ("https://example.com",),
            {"screenshot": "top", "timeout": 120, "token_cap": 20, "cookies": "cookie_name=value"},
            "url=https%3A%2F%2Fexample.com&screenshot=top&html=false&markdown=false"
            "&browserRendering=true&timeout=120&saveResult=true&tokenCap=20&maxAge=0"
            "&cookies=cookie_name%3Dvalue",
        ),
        (
            "scrape_json",
            ("https://example.com", "Extract titles"),
            {"browser_rendering": True, "token_cap": 20},
            "url=https%3A%2F%2Fexample.com&prompt=Extract+titles&agent=general&html=true"
            "&browserRendering=true&timeout=300&warmStart=false&blockResources=false"
            "&saveResult=true&tokenCap=20&maxAge=0&screenshot=false",
        ),
    ],
)
async def test_reference_example_requests(recorded, method, args, options, query):
    client, calls = recorded
    await getattr(client, method)(*args, **options)
    assert calls[0].url.query.decode() == query


async def test_json_short_and_long_prompts(recorded):
    client, calls = recorded
    await client.scrape_json(URL, "  Extract titles  ", max_retries=0)
    await client.scrape_json(URL, "é &" * 4000, max_retries=0, token_cap=20)
    assert calls[0].url.params["prompt"] == "  Extract titles  "
    req = calls[1]
    assert req.method == "POST"
    assert json.loads(req.content) == {"url": URL, "prompt": "é &" * 4000, "agent": "general"}
    # Every other field stays in the query string, in the documented order.
    assert list(req.url.params.multi_items()) == [
        ("html", "true"),
        ("timeout", "300"),
        ("warmStart", "false"),
        ("blockResources", "false"),
        ("saveResult", "true"),
        ("tokenCap", "20"),
        ("maxAge", "0"),
        ("maxRetries", "0"),
        ("screenshot", "false"),
    ]
    assert "token" not in req.url.params
    assert "test-token" not in str(req.url)
    assert req.extensions["timeout"]["read"] == 330


def cli_json_url(prompt):
    """Return the GET URL the CLI builds and measures for a default scrape_json call."""
    return (
        "https://api.mrscraper.com/?url=https%3A%2F%2Fexample.com&prompt="
        + prompt
        + "&agent=general&html=true&timeout=300&warmStart=false&blockResources=false"
        "&saveResult=true&maxAge=0&screenshot=false"
    )


@pytest.mark.parametrize("length,method", [(7999, "GET"), (8000, "GET"), (8001, "POST")])
async def test_json_switches_to_post_above_8000_characters(recorded, length, method):
    client, calls = recorded
    prompt = "x" * (length - len(cli_json_url("")))
    assert len(cli_json_url(prompt)) == length
    await client.scrape_json("https://example.com", prompt)
    request = calls[0]
    assert request.method == method
    if method == "GET":
        # The SDK sends and measures the URL the CLI measures, "/" path included.
        assert str(request.url) == cli_json_url(prompt)
        assert not request.content
        return
    assert json.loads(request.content) == {
        "url": "https://example.com",
        "prompt": prompt,
        "agent": "general",
    }
    assert str(request.url) == (
        "https://api.mrscraper.com/?html=true&timeout=300&warmStart=false"
        "&blockResources=false&saveResult=true&maxAge=0&screenshot=false"
    )


@pytest.mark.parametrize(
    "status,error", [(401, AuthenticationError), (429, APIError), (500, APIError)]
)
async def test_http_failures(status, error):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(status, json={"error": "failed"}))
    ) as http:
        with pytest.raises(error):
            await MrScraper("test", http_client=http).scrape_html(URL)


@pytest.mark.parametrize("method", ["scrape_html", "scrape_markdown", "get_screenshot"])
@pytest.mark.parametrize("status,error", [(401, AuthenticationError), (500, APIError)])
async def test_http_failures_redact_cookies(method, status, error):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(status, json={"error": "failed"}))
    ) as http:
        with pytest.raises(error) as caught:
            await getattr(MrScraper("test", http_client=http), method)(
                URL, cookies="cookie_name=value"
            )
    # httpx status errors include the request URL; the cookies value is redacted,
    # in the chained httpx error that tracebacks show too.
    for exception in (caught.value, caught.value.__cause__):
        assert "cookie_name" not in str(exception)
    assert isinstance(caught.value.__cause__, httpx.HTTPStatusError)
    if error is APIError:
        assert caught.value.status_code == status
        assert "&cookies=[REDACTED]'" in str(caught.value)


def test_http_error_messages_redact_token_and_cookies():
    request = httpx.Request(
        "GET",
        "https://api.mrscraper.com/?url=https%3A%2F%2Fexample.com&token=token-secret"
        "&saveResult=true&cookies=cookie_name%3Dvalue",
    )
    with pytest.raises(httpx.HTTPStatusError) as caught:
        httpx.Response(500, request=request).raise_for_status()
    message = MrScraper._safe_http_error(caught.value)
    assert "token-secret" not in message
    assert "cookie_name" not in message
    assert (
        "?url=https%3A%2F%2Fexample.com&token=[REDACTED]&saveResult=true"
        "&cookies=[REDACTED]'" in message
    )
    assert str(caught.value) == message
    # Redacting an already redacted error changes nothing.
    assert MrScraper._safe_http_error(caught.value) == message


def test_http_error_messages_redact_a_redirect_location():
    # The request URL has no secrets; the Location of the redirect has both.
    request = httpx.Request("GET", "https://api.mrscraper.com/?url=https%3A%2F%2Fexample.com")
    location = "/v2/?token=token-secret&url=https%3A%2F%2Fexample.com&cookies=cookie_name%3Dvalue"
    with pytest.raises(httpx.HTTPStatusError) as caught:
        httpx.Response(307, headers={"location": location}, request=request).raise_for_status()
    message = MrScraper._safe_http_error(caught.value)
    assert "token-secret" not in message
    assert "cookie_name" not in message
    assert (
        "Redirect location: '/v2/?token=[REDACTED]&url=https%3A%2F%2Fexample.com"
        "&cookies=[REDACTED]'" in message
    )
    assert str(caught.value) == message


def test_http_error_messages_without_secrets_are_unchanged():
    request = httpx.Request("GET", "https://api.mrscraper.com/?url=https%3A%2F%2Fexample.com")
    with pytest.raises(httpx.HTTPStatusError) as caught:
        httpx.Response(500, request=request).raise_for_status()
    args = caught.value.args
    assert MrScraper._safe_http_error(caught.value) == str(caught.value)
    assert caught.value.args is args


@pytest.mark.parametrize("status", [301, 302, 307, 308])
async def test_redirects_carrying_the_cookies_redact_them(status):
    def redirect(request):
        # The Location repeats the query, cookies included, on another URL.
        location = "https://api.mrscraper.com/v2/?" + request.url.query.decode()
        return httpx.Response(status, headers={"location": location})

    async with httpx.AsyncClient(transport=httpx.MockTransport(redirect)) as http:
        with pytest.raises(APIError) as caught:
            await MrScraper("test", http_client=http).scrape_html(
                URL, token_cap=20, cookies="cookie_name=value"
            )
    message = str(caught.value)
    assert caught.value.status_code == status
    assert "cookie_name" not in message
    assert "Redirect location: 'https://api.mrscraper.com/v2/?url=" in message
    assert message.count("&cookies=[REDACTED]'") == 2
    # Only the token and cookies values are redacted, not tokenCap.
    assert message.count("&tokenCap=20&") == 2
    assert str(caught.value.__cause__) == message


async def test_network_errors_quoting_the_path_and_query_redact_the_cookies():
    def fail(request):
        raise httpx.RemoteProtocolError(
            f"bad response for {request.url.raw_path.decode()}", request=request
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as http:
        with pytest.raises(NetworkError) as caught:
            await MrScraper("test", http_client=http).scrape_html(URL, cookies="cookie_name=value")
    for exception in (caught.value, caught.value.__cause__):
        assert "cookie_name" not in str(exception)
        assert str(exception).startswith("bad response for /?url=")
        assert str(exception).endswith("&screenshot=false&cookies=[REDACTED]")


@pytest.mark.parametrize("method", ["scrape_html", "scrape_markdown", "get_screenshot"])
async def test_overlong_urls_raise_value_error_before_sending(recorded, method):
    client, calls = recorded
    # httpx refuses URLs over 65,536 characters before sending them.
    cookies = "cookie_name=" + "v" * 70_000
    with pytest.raises(ValueError, match="request URL is invalid or too long") as caught:
        await getattr(client, method)(URL, cookies=cookies)
    assert calls == []
    error = caught.value
    report = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    # The message and traceback name neither the URL nor the cookies, and the raw
    # httpx error is not chained.
    assert "cookie_name" not in report
    assert "api.mrscraper.com" not in report
    assert "InvalidURL" not in report
    assert error.__cause__ is None
    assert error.__suppress_context__


async def test_network_failure():
    def fail(req):
        raise httpx.ReadTimeout("timeout", request=req)

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as http:
        with pytest.raises(NetworkError):
            await MrScraper("test", http_client=http).scrape_html(URL)


@pytest.mark.parametrize(
    "content_type,data",
    [
        ("text/html", b"<html>test</html>"),
        ("text/markdown", b"# test"),
        ("image/png", b"\x89PNG\x00\xff"),
        ("application/json", b'{"data":{"ok":true}}'),
    ],
)
async def test_response_types(content_type, data):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, content=data, headers={"content-type": content_type})
        )
    ) as http:
        result = await MrScraper("test", http_client=http).get_screenshot(URL)
    assert result["data"] == (
        json.loads(data)
        if content_type == "application/json"
        else data
        if content_type == "image/png"
        else data.decode()
    )
