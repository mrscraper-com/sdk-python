"""Manual runner dispatch remains aligned with the SDK."""

import json
from pathlib import Path

import httpx
import pytest

runner = pytest.importorskip("file", reason="Manual runner is only available in the checkout")
REFERENCE = json.loads((Path(__file__).parents[1] / "docs/service-reference.json").read_text())


@pytest.mark.parametrize("name", runner.METHOD_ORDER)
async def test_manual_dispatch(recorded, name):
    client, calls = recorded
    args = runner.build_parser().parse_args([name])
    result = await runner.run_method(client, args)
    assert result["status_code"] == 200
    assert len(calls) == 1


def test_manual_services():
    assert runner.METHOD_ORDER == (
        "status",
        "scrape-html",
        "scrape-markdown",
        "get-screenshot",
        "scrape-brand",
        "scrape-json",
        "web-search",
    )


def test_manual_flag_help_uses_the_reference_texts():
    texts = {key: value["description"] for key, value in REFERENCE["parameters"].items()}
    helps = {
        option: action.help
        for action in runner.build_parser()._actions
        for option in action.option_strings
    }
    assert helps["--token-cap"] == texts["tokenCap"]
    assert helps["--cookies"] == texts["cookies"]
    # One flag serves both services, so it carries both standard texts.
    assert helps["--screenshot"] == (
        f"Scrape HTML: {texts['screenshotCapture']} Scrape JSON: {texts['includeScreenshot']}"
    )


async def test_manual_flags_set_scrape_html_options(recorded):
    client, calls = recorded
    args = runner.build_parser().parse_args(
        ["scrape-html", "--screenshot", "--token-cap", "20", "--cookies", "cookie_name=value"]
    )
    await runner.run_method(client, args)
    params = list(calls[0].url.params.multi_items())
    assert ("browserRendering", "true") in params
    assert ("tokenCap", "20") in params
    assert params[-2:] == [("screenshot", "true"), ("cookies", "cookie_name=value")]


@pytest.mark.parametrize(
    "name,flags,expected",
    [
        ("scrape-markdown", ["--token-cap", "20"], {"tokenCap": "20"}),
        ("get-screenshot", ["--cookies", "cookie_name=value"], {"cookies": "cookie_name=value"}),
        ("scrape-json", ["--screenshot", "--token-cap", "20"], {"screenshot": "true"}),
    ],
)
async def test_manual_flags_apply_where_accepted(recorded, name, flags, expected):
    client, calls = recorded
    await runner.run_method(client, runner.build_parser().parse_args([name, *flags]))
    params = calls[0].url.params
    assert {key: params[key] for key in expected} == expected


@pytest.mark.parametrize(
    "argv",
    [
        ["scrape-json", "--cookies", "cookie_name=value"],
        ["scrape-brand", "--token-cap", "20"],
        ["web-search", "--cookies", "cookie_name=value"],
        ["get-screenshot", "--screenshot"],
        ["scrape-markdown", "--screenshot"],
        ["status", "--token-cap", "20"],
        ["--token-cap", "20"],
        ["scrape-html", "--token-cap", "20", "--args", '{"token_cap": 30}'],
        ["scrape-html", "--args", "[]"],
        ["scrape-html", "--args", "{"],
    ],
)
async def test_manual_flags_are_rejected_elsewhere(recorded, argv):
    client, calls = recorded
    with pytest.raises(ValueError):
        await runner.run_method(client, runner.build_parser().parse_args(argv))
    assert calls == []


def test_manual_results_redact_cookies():
    url = httpx.URL(
        "https://api.mrscraper.com?url=https%3A%2F%2Fexample.com&saveResult=true"
        "&tokenCap=20&maxAge=0&cookies=cookie_name%3Dvalue"
    )
    redacted = str(runner.redact_url(url))
    assert "cookie_name" not in redacted
    assert redacted.endswith("&tokenCap=20&maxAge=0&cookies=%5BREDACTED%5D")
    assert runner.redact_url(httpx.URL("https://api.mrscraper.com?url=x")) == httpx.URL(
        "https://api.mrscraper.com?url=x"
    )
    assert runner.redact_options({"token_cap": 20, "cookies": "cookie_name=value"}) == {
        "token_cap": 20,
        "cookies": "[REDACTED]",
    }
