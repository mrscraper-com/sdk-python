"""Manual live smoke tests. Set MRSCRAPER_API_TOKEN; calls spend API quota.

Results are saved under manual_results/ (git-ignored): one JSON file per call,
decoded screenshots, and summary.json with each call's status, options, and request
line. Credentials travel in headers and never appear in the request line, and
cookie values are redacted from the saved options and request line.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from mrscraper import APIError, MrScraper

METHOD_ORDER = (
    "status",
    "scrape-html",
    "scrape-markdown",
    "get-screenshot",
    "scrape-brand",
    "scrape-json",
    "web-search",
)

# Option flags and the services that accept each one.
FLAG_SERVICES = {
    "token_cap": ("scrape-html", "scrape-markdown", "get-screenshot", "scrape-json"),
    "cookies": ("scrape-html", "scrape-markdown", "get-screenshot"),
    "screenshot": ("scrape-html", "scrape-json"),
}
REDACTED = "[REDACTED]"


EXAMPLES = """examples:
  python file.py                                   # all seven services with defaults
  python file.py scrape-html --screenshot --args '{"max_age": 3600000, "geo_code": "gb"}'
  python file.py scrape-html --token-cap 20 --cookies 'cookie_name=value'
  python file.py scrape-html --args '{"browser_rendering": true, "wait_for_selector": "body"}'
  python file.py scrape-markdown --args '{"browser_rendering": false, "block_resources": true}'
  python file.py get-screenshot --args '{"wait_for_selector": "body", "timeout": 120}'
  python file.py get-screenshot --args '{"screenshot": "top"}' --token-cap 20
  python file.py get-screenshot --args '{"screenshot": "1920x1080-75"}'
  python file.py scrape-brand --url https://mrscraper.com/
  python file.py scrape-json --url https://books.toscrape.com/ --screenshot \\
      --args '{"prompt": "Extract the first 3 books", "html": false}'
  python file.py web-search --query "running shoes" --args '{"country": "id", "num_results": 20}'

Options use the SDK's snake_case argument names. --token-cap applies to scrape-html,
scrape-markdown, get-screenshot, and scrape-json; --cookies to scrape-html,
scrape-markdown, and get-screenshot; --screenshot to scrape-html and scrape-json.
Set the get-screenshot area with --args. wait_for_selector, and a scrape-html
screenshot, also send browserRendering=true.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "method",
        nargs="?",
        default="all",
        type=lambda s: s.replace("_", "-"),
        choices=("all", *METHOD_ORDER),
    )
    parser.add_argument("--url", default="https://example.com")
    parser.add_argument("--query", default="python web scraping")
    parser.add_argument(
        "--args", default="{}", help="JSON keyword options, using Python snake_case names"
    )
    parser.add_argument(
        "--token-cap",
        type=int,
        help=(
            "Maximum total tokens the scrape and its retries can use. Automatic retries "
            "are bounded by this cap, so the total tokens for a single run stay at or "
            "below the value you set. Omit for no limit."
        ),
    )
    parser.add_argument(
        "--cookies",
        help=(
            "Cookies to send to the target site, as name=value pairs separated by "
            "semicolons (URL-encoded), for pages behind a login session. The gateway "
            "sends them as the Cookie header and never forwards the parameter itself. "
            "A standard Cookie request header works too; this parameter wins when both "
            "are sent. Requests with cookies skip the result cache."
        ),
    )
    parser.add_argument(
        "--screenshot",
        action="store_true",
        help=(
            "Scrape HTML: Capture a screenshot too (forces browser rendering). Set to "
            "true to include a screenshot, or false (default) for none. "
            "Scrape JSON: Whether to include a base64 screenshot in the response."
        ),
    )
    parser.add_argument("--save-dir", type=Path, default=Path("manual_results"))
    return parser


def collect_options(args: argparse.Namespace) -> dict[str, Any]:
    """Return the keyword options from --args plus --token-cap, --cookies, and --screenshot."""
    try:
        options = json.loads(args.args)
    except ValueError:
        raise ValueError("--args must be valid JSON") from None
    if not isinstance(options, dict):
        raise ValueError("--args must be a JSON object")
    flags = {
        "token_cap": args.token_cap,
        "cookies": args.cookies,
        "screenshot": True if args.screenshot else None,
    }
    for name, value in flags.items():
        if value is None:
            continue
        flag = "--" + name.replace("_", "-")
        if args.method not in FLAG_SERVICES[name]:
            raise ValueError(f"{flag} applies only to {', '.join(FLAG_SERVICES[name])}")
        if name in options:
            raise ValueError(f"Set {name} with {flag} or --args, not both")
        options[name] = value
    return options


def redact_options(options: dict[str, Any]) -> dict[str, Any]:
    """Return options with the cookies value redacted."""
    return {key: REDACTED if key == "cookies" else value for key, value in options.items()}


def redact_url(url: httpx.URL) -> httpx.URL:
    """Return url with the cookies query value redacted, keeping the parameter order."""
    return url.copy_set_param("cookies", REDACTED) if "cookies" in url.params else url


async def run_method(client: MrScraper, args: argparse.Namespace) -> dict[str, Any]:
    options = collect_options(args)
    method = getattr(client, args.method.replace("-", "_"))
    if args.method == "status":
        return await method(**options)
    return await method(args.query if args.method == "web-search" else args.url, **options)


async def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    token = os.getenv("MRSCRAPER_API_TOKEN") or os.getenv("MRSCRAPER_API_KEY")
    if not token:
        parser.error("Set MRSCRAPER_API_TOKEN or MRSCRAPER_API_KEY")
    try:
        options = collect_options(args)
    except ValueError as error:
        parser.error(str(error))
    if args.method == "all" and options:
        parser.error("Select one service when using --args")
    sent: list[str] = []

    async def record(request: httpx.Request) -> None:
        sent.append(f"{request.method} {redact_url(request.url)}")

    out = args.save_dir / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    async with httpx.AsyncClient(event_hooks={"request": [record]}) as http_client:
        client = MrScraper(token, http_client=http_client)
        for method in METHOD_ORDER if args.method == "all" else (args.method,):
            args.method = method
            summary.append(await run_and_save(client, args, options, out, token, sent))
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(f"{sum(row['passed'] for row in summary)}/{len(summary)} passed")
    return int(any(not row["passed"] for row in summary))


async def run_and_save(
    client: MrScraper,
    args: argparse.Namespace,
    options: dict[str, Any],
    out: Path,
    token: str,
    sent: list[str],
) -> dict[str, Any]:
    """Call one service, save its response and screenshot, and return a summary row."""
    method = args.method
    started = time.monotonic()
    sent.clear()
    row: dict[str, Any] = {"service": method, "options": redact_options(options)}
    try:
        result = await run_method(client, args)
        row["status_code"] = result["status_code"]
        raw = json.dumps(
            result,
            indent=2,
            default=lambda b: {"encoding": "base64", "base64": base64.b64encode(b).decode()},
        )
        (out / f"{method}.json").write_text(raw)
        data = result.get("data")
        if (
            isinstance(data, dict)
            and isinstance(data.get("screenshot"), str)
            and data["screenshot"]
        ):
            image = base64.b64decode(data["screenshot"].split(",")[-1])
            # The API documents PNG, but Scrape HTML has also returned JPEG.
            extension = "jpg" if image[:3] == b"\xff\xd8\xff" else "png"
            (out / f"{method}.{extension}").write_bytes(image)
        if isinstance(data, dict) and data.get("success") is False:
            raise RuntimeError(data.get("message", "Unsuccessful response"))
        print(f"PASS {method} (HTTP {result['status_code']}): {out / (method + '.json')}")
        row["passed"] = True
    except Exception as exc:
        message = str(exc).replace(token, "[REDACTED]")
        print(f"FAIL {method}: {message}")
        row.update(passed=False, error=message)
        if isinstance(exc, APIError):
            row["status_code"] = exc.status_code
    row["request"] = sent[-1] if sent else None
    row["seconds"] = round(time.monotonic() - started, 2)
    return row


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
