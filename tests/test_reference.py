"""Public method descriptions match the common documentation reference."""

import inspect
import json
from pathlib import Path

import pytest

from mrscraper import MrScraper

REFERENCE = json.loads((Path(__file__).parents[1] / "docs/service-reference.json").read_text())
# Arguments that may be passed by position; every later argument is keyword-only.
POSITIONAL = {"scrape-json": ("url", "prompt"), "web-search": ("query",)}


def snake_case(name):
    return "".join("_" + char.lower() if char.isupper() else char for char in name)


@pytest.mark.parametrize("service", REFERENCE["services"], ids=lambda service: service["name"])
def test_method_and_parameter_descriptions(service):
    method = getattr(MrScraper, service["name"].replace("-", "_"))
    doc = inspect.getdoc(method)
    assert doc.split("\n\n")[0] == service["description"]
    for key in service["parameters"]:
        parameter = REFERENCE["parameters"][key]
        name = snake_case(parameter["name"])
        assert f"{name}: {parameter['description']}" in doc


def test_token_argument_starts_with_the_reference_text():
    doc = " ".join(inspect.getdoc(MrScraper).split())
    entry = doc[doc.index("token: ") : doc.index("http_client: ")]
    assert entry.startswith(f"token: {REFERENCE['parameters']['token']['description']} ")
    # The environment fallback follows: MRSCRAPER_API_TOKEN, then MRSCRAPER_API_KEY.
    assert -1 < entry.find("MRSCRAPER_API_TOKEN") < entry.find("MRSCRAPER_API_KEY")


@pytest.mark.parametrize("service", REFERENCE["services"], ids=lambda service: service["name"])
def test_documented_arguments_are_exactly_the_reference_parameters(service):
    doc = inspect.getdoc(getattr(MrScraper, service["name"].replace("-", "_")))
    expected = [
        f"{snake_case(parameter['name'])}: {parameter['description']}"
        for parameter in (REFERENCE["parameters"][key] for key in service["parameters"])
    ]
    blocks = [block for block in doc.split("\n\n") if block.startswith("Args:\n")]
    assert [line.strip() for block in blocks for line in block.splitlines()[1:]] == expected


@pytest.mark.parametrize("service", REFERENCE["services"], ids=lambda service: service["name"])
def test_signature_follows_the_reference_order_and_defaults(service):
    method = getattr(MrScraper, service["name"].replace("-", "_"))
    arguments = list(inspect.signature(method).parameters.values())[1:]
    references = [REFERENCE["parameters"][key] for key in service["parameters"]]
    assert [argument.name for argument in arguments] == [
        snake_case(reference["name"]) for reference in references
    ]
    positional = POSITIONAL.get(service["name"], ("url",))
    for argument, reference in zip(arguments, references):
        expected_kind = (
            inspect.Parameter.POSITIONAL_OR_KEYWORD
            if argument.name in positional
            else inspect.Parameter.KEYWORD_ONLY
        )
        assert argument.kind is expected_kind
        if reference["required"]:
            assert argument.default is inspect.Parameter.empty
        else:
            assert type(argument.default) is type(reference["default"])
            assert argument.default == reference["default"]
