import pytest

from tests.test_client import URL

PAGE_METHODS = ("scrape_html", "scrape_markdown", "get_screenshot", "scrape_json")
LOADING_METHODS = ("scrape_html", "scrape_markdown", "scrape_json")
COOKIE_METHODS = ("scrape_html", "scrape_markdown", "get_screenshot")


@pytest.mark.parametrize("method", LOADING_METHODS)
async def test_browser_rendering_is_omitted_unless_set(recorded, method):
    client, calls = recorded
    for value in (None, True, False):
        await getattr(client, method)(URL, browser_rendering=value)
        sent = calls[-1].url.params.get("browserRendering")
        assert sent == (None if value is None else str(value).lower())


@pytest.mark.parametrize("method", LOADING_METHODS)
@pytest.mark.parametrize("browser_rendering", [None, True, False])
async def test_wait_for_selector_forces_browser_rendering(recorded, method, browser_rendering):
    client, calls = recorded
    await getattr(client, method)(
        URL, wait_for_selector=" body ", browser_rendering=browser_rendering
    )
    params = calls[0].url.params
    keys = list(params)
    assert params.get_list("browserRendering") == ["true"]
    assert params["waitForSelector"] == "body"
    # browserRendering keeps its documented slot, right before timeout.
    assert keys[keys.index("browserRendering") + 1] == "timeout"


async def test_get_screenshot_selector_keeps_its_fixed_browser_rendering(recorded):
    client, calls = recorded
    await client.get_screenshot(URL, wait_for_selector="body")
    assert list(calls[0].url.params.multi_items()) == [
        ("url", URL),
        ("screenshot", "full"),
        ("html", "false"),
        ("markdown", "false"),
        ("browserRendering", "true"),
        ("timeout", "300"),
        ("waitForSelector", "body"),
        ("saveResult", "true"),
        ("maxAge", "0"),
    ]


@pytest.mark.parametrize("browser_rendering", [None, True, False])
async def test_scrape_html_screenshot_sends_browser_rendering(recorded, browser_rendering):
    client, calls = recorded
    await client.scrape_html(URL, screenshot=True, browser_rendering=browser_rendering)
    assert list(calls[0].url.params.multi_items()) == [
        ("url", URL),
        ("html", "true"),
        ("markdown", "false"),
        ("browserRendering", "true"),
        ("timeout", "300"),
        ("warmStart", "false"),
        ("blockResources", "false"),
        ("saveResult", "true"),
        ("maxAge", "0"),
        ("screenshot", "true"),
    ]


@pytest.mark.parametrize("browser_rendering", [None, True, False])
async def test_scrape_html_without_screenshot_keeps_browser_rendering(recorded, browser_rendering):
    client, calls = recorded
    await client.scrape_html(URL, screenshot=False, browser_rendering=browser_rendering)
    params = calls[0].url.params
    assert params["screenshot"] == "false"
    assert params.get("browserRendering") == (
        None if browser_rendering is None else str(browser_rendering).lower()
    )


async def test_scrape_html_screenshot_still_validates_browser_rendering(recorded):
    client, calls = recorded
    with pytest.raises(ValueError, match="browser_rendering must be a boolean"):
        await client.scrape_html(URL, screenshot=True, browser_rendering="false")
    assert calls == []


@pytest.mark.parametrize(
    "screenshot",
    ["full", "top", "1280x800", "1920x1080-75", "true", "false", "", 0, 1, None],
)
async def test_scrape_html_screenshot_is_strictly_boolean(recorded, screenshot):
    client, calls = recorded
    with pytest.raises(ValueError, match="screenshot must be a boolean"):
        await client.scrape_html(URL, screenshot=screenshot)
    assert calls == []


async def test_json_screenshot_does_not_force_browser_rendering(recorded):
    client, calls = recorded
    await client.scrape_json(URL, screenshot=True)
    await client.scrape_json(URL, screenshot=True, browser_rendering=False)
    assert "browserRendering" not in calls[0].url.params
    assert calls[1].url.params["browserRendering"] == "false"


@pytest.mark.parametrize(
    "area", ["full", "top", "100x100", "1280x800", "3840x3840", "1280x800-25", "1920x1080-75"]
)
async def test_get_screenshot_sends_the_requested_area(recorded, area):
    client, calls = recorded
    await client.get_screenshot(URL, screenshot=area)
    assert list(calls[0].url.params.multi_items()) == [
        ("url", URL),
        ("screenshot", area),
        ("html", "false"),
        ("markdown", "false"),
        ("browserRendering", "true"),
        ("timeout", "300"),
        ("saveResult", "true"),
        ("maxAge", "0"),
    ]


async def test_get_screenshot_defaults_to_the_full_page(recorded):
    client, calls = recorded
    await client.get_screenshot(URL)
    assert calls[0].url.params["screenshot"] == "full"


@pytest.mark.parametrize(
    "area",
    [
        False,
        True,
        None,
        0,
        "",
        "FULL",
        "bottom",
        "99x800",
        "1280x3841",
        "12345x800",
        "1280x800-24",
        "1280x800-301",
        "1280x800-",
        "1280x800\n",
        "١٢٨٠x800",
    ],
)
async def test_get_screenshot_rejects_other_areas(recorded, area):
    client, calls = recorded
    with pytest.raises(ValueError, match="screenshot must be full, top, or WIDTHxHEIGHT"):
        await client.get_screenshot(URL, screenshot=area)
    assert calls == []


@pytest.mark.parametrize("method", PAGE_METHODS)
@pytest.mark.parametrize("token_cap", [1, 20, 2**53 - 1])
async def test_token_cap_follows_save_result(recorded, method, token_cap):
    client, calls = recorded
    await getattr(client, method)(URL, token_cap=token_cap)
    keys = list(calls[0].url.params)
    index = keys.index("tokenCap")
    assert keys[index - 1 : index + 2] == ["saveResult", "tokenCap", "maxAge"]
    assert calls[0].url.params["tokenCap"] == str(token_cap)
    fields = calls[0].url.query.decode().split("&")
    index = fields.index("saveResult=true")
    assert fields[index : index + 3] == ["saveResult=true", f"tokenCap={token_cap}", "maxAge=0"]


@pytest.mark.parametrize("method", PAGE_METHODS)
async def test_token_cap_and_cookies_are_omitted_unless_set(recorded, method):
    client, calls = recorded
    await getattr(client, method)(URL)
    assert "tokenCap" not in calls[0].url.params
    assert "cookies" not in calls[0].url.params


@pytest.mark.parametrize("method", COOKIE_METHODS)
async def test_cookies_are_trimmed_encoded_and_sent_last(recorded, method):
    client, calls = recorded
    await getattr(client, method)(URL, cookies="  cookie_name=value  ", token_cap=20)
    params = list(calls[0].url.params.multi_items())
    assert params[-1] == ("cookies", "cookie_name=value")
    assert [key for key, _ in params].count("cookies") == 1
    assert str(calls[0].url).endswith("&cookies=cookie_name%3Dvalue")


@pytest.mark.parametrize("method", COOKIE_METHODS)
@pytest.mark.parametrize(
    "cookies", ["", " ", "\t\n", 1, True, b"cookie_name=value", ["cookie_name=value"]]
)
async def test_invalid_cookies_do_not_send(recorded, method, cookies):
    client, calls = recorded
    with pytest.raises(ValueError, match="cookies must be a non-empty string"):
        await getattr(client, method)(URL, cookies=cookies)
    assert calls == []


@pytest.mark.parametrize("method", PAGE_METHODS)
@pytest.mark.parametrize(
    "options",
    [
        {"timeout": 0},
        {"timeout": 331},
        {"timeout": True},
        {"timeout": 1.5},
        {"timeout": None},
        {"max_age": -1},
        {"max_age": 604800001},
        {"max_age": 1.5},
        {"max_age": None},
        {"max_retries": -1},
        {"max_retries": 1.5},
        {"token_cap": 2**53},
        {"geo_code": "usa"},
        {"geo_code": "1a"},
        {"wait_for_selector": " "},
        {"wait_for_selector": "a" * 501},
        {"url": "file:///tmp/test"},
    ],
)
async def test_invalid_page_controls_do_not_send(recorded, method, options):
    client, calls = recorded
    options = dict(options)
    target = options.pop("url", URL)
    with pytest.raises(ValueError):
        await getattr(client, method)(target, **options)
    assert calls == []


@pytest.mark.parametrize("method", PAGE_METHODS)
@pytest.mark.parametrize("token_cap", [0, -1, True, False, 1.5, "20"])
async def test_token_cap_must_be_a_positive_integer(recorded, method, token_cap):
    client, calls = recorded
    with pytest.raises(ValueError, match="token_cap must be an integer from 1 to"):
        await getattr(client, method)(URL, token_cap=token_cap)
    assert calls == []


@pytest.mark.parametrize("method", LOADING_METHODS)
@pytest.mark.parametrize(
    "options",
    [
        {"browser_rendering": "true"},
        {"browser_rendering": 1},
        {"block_resources": 1},
        {"block_resources": None},
    ],
)
async def test_invalid_loading_controls_do_not_send(recorded, method, options):
    client, calls = recorded
    with pytest.raises(ValueError):
        await getattr(client, method)(URL, **options)
    assert calls == []


@pytest.mark.parametrize(
    "method,options",
    [
        ("scrape_json", {"prompt": " "}),
        ("scrape_json", {"html": "true"}),
        ("scrape_json", {"screenshot": "full"}),
        ("scrape_brand", {"url": "example.com"}),
    ],
)
async def test_invalid_service_controls_do_not_send(recorded, method, options):
    client, calls = recorded
    options = dict(options)
    target = options.pop("url", URL)
    with pytest.raises(ValueError):
        await getattr(client, method)(target, **options)
    assert calls == []


@pytest.mark.parametrize(
    "query,options",
    [
        (" ", {}),
        ("a" * 1001, {}),
        ("ok", {"country": "usa"}),
        ("ok", {"country": ""}),
        ("ok", {"num_results": 9}),
        ("ok", {"num_results": 101}),
        ("ok", {"num_results": True}),
        ("ok", {"num_results": 10.5}),
    ],
)
async def test_invalid_search_controls(recorded, query, options):
    client, calls = recorded
    with pytest.raises(ValueError):
        await client.web_search(query, **options)
    assert calls == []


async def test_unicode_query_boundary(recorded):
    client, calls = recorded
    await client.web_search("😀" * 1000, country="ID", num_results=100)
    assert calls[0].url.params["country"] == "id"
    assert calls[0].url.params["numResults"] == "100"


@pytest.mark.parametrize(
    "method,option",
    [
        (method, option)
        for method in PAGE_METHODS
        for option in (
            "super",
            "wait_until",
            "proxy_country",
            "proxy",
            "return_cookie",
            "save_result",
            "action",
        )
    ]
    + [
        ("scrape_markdown", "html"),
        ("scrape_markdown", "screenshot"),
        ("get_screenshot", "html"),
        ("get_screenshot", "markdown"),
        ("get_screenshot", "browser_rendering"),
        ("get_screenshot", "warm_start"),
        ("get_screenshot", "block_resources"),
        ("scrape_json", "cookies"),
    ],
)
async def test_undocumented_controls_are_not_accepted(recorded, method, option):
    client, calls = recorded
    with pytest.raises(TypeError):
        await getattr(client, method)(URL, **{option: "value"})
    assert calls == []


async def test_brand_sends_only_the_url(recorded):
    client, calls = recorded
    await client.scrape_brand(URL)
    assert list(calls[0].url.params.multi_items()) == [
        ("action", "brand-scraping"),
        ("url", URL),
        ("bundle", "none"),
    ]
    # Brand keeps the fixed 120-second deadline.
    assert calls[0].extensions["timeout"]["read"] == 120


@pytest.mark.parametrize(
    "option",
    [
        "timeout",
        "warm_start",
        "geo_code",
        "max_age",
        "save_result",
        "wait_for_selector",
        "browser_rendering",
        "block_resources",
        "token_cap",
        "cookies",
        "max_retries",
        "screenshot",
        "bundle",
        "action",
    ],
)
async def test_brand_rejects_other_controls(recorded, option):
    client, calls = recorded
    with pytest.raises(TypeError):
        await client.scrape_brand(URL, **{option: "value"})
    assert calls == []


@pytest.mark.parametrize("option", ["timeout", "token_cap", "cookies"])
async def test_status_and_search_controls_stay_minimal(recorded, option):
    client, calls = recorded
    with pytest.raises(TypeError):
        await client.status(**{option: 30})
    with pytest.raises(TypeError):
        await client.web_search("query", **{option: 30})
    assert calls == []


async def test_search_keeps_its_fixed_deadline(recorded):
    client, calls = recorded
    await client.web_search("query")
    assert calls[0].extensions["timeout"]["read"] == 120


@pytest.mark.parametrize("method", PAGE_METHODS)
async def test_page_deadline_is_the_timeout_plus_grace(recorded, method):
    client, calls = recorded
    await getattr(client, method)(URL, timeout=120, token_cap=20)
    assert calls[0].extensions["timeout"] == {
        "connect": 150,
        "read": 150,
        "write": 150,
        "pool": 150,
    }


@pytest.mark.parametrize("method", LOADING_METHODS)
async def test_warm_start_is_forwarded_and_strictly_boolean(recorded, method):
    client, calls = recorded
    operation = getattr(client, method)
    for value in [False, True]:
        await operation(URL, warm_start=value)
        assert calls[-1].url.params["warmStart"] == str(value).lower()
    sent = len(calls)
    for value in ["true", 1, None]:
        with pytest.raises(ValueError, match="warm_start must be a boolean"):
            await operation(URL, warm_start=value)
    assert len(calls) == sent
