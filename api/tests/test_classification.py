import json
from contextlib import closing

import httpx
import pytest

from merchantmind.classification import Category, CategoryUnavailable, OpenAICategoryClassifier, get_classifier
from merchantmind.localized_copy import get_copy_writer
from merchantmind.openai_client import DEFAULT_MODEL
from merchantmind.research_provider import get_research_provider


@pytest.mark.parametrize("category_id", ["bakery", None])
def test_openai_adapter_parses_a_structured_category(category_id, openai_client_for, openai_response):
    description = "We bake bread and cakes."
    categories = [Category(id="bakery", name="Bakery", parent_id=None, selectable=True)]

    def respond(request):
        assert request.url.host == "api.openai.com"
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        assert body["model"] == DEFAULT_MODEL
        assert body["store"] is False
        schema = body["text"]["format"]
        assert schema["type"] == "json_schema"
        assert schema["strict"] is True
        assert schema["schema"]["required"] == ["category_id"]
        assert schema["schema"]["additionalProperties"] is False
        assert json.loads(body["input"]) == {
            "description": description,
            "categories": [item.model_dump() for item in categories],
        }
        return openai_response(data={"category_id": category_id})

    with openai_client_for(respond) as client:
        assert OpenAICategoryClassifier(DEFAULT_MODEL, client).suggest(description, categories) == category_id


@pytest.mark.parametrize("failure", ["rate_limit", "refusal", "incomplete", "invalid_schema"])
def test_openai_classification_failures_use_fallback(failure, openai_client_for, openai_response):
    def respond(_request):
        if failure == "rate_limit":
            return httpx.Response(429, json={"error": {"message": "Rate limit reached"}})
        if failure == "refusal":
            return openai_response(content=[{"type": "refusal", "refusal": "Request declined"}])
        if failure == "incomplete":
            return openai_response(status="incomplete", incomplete_reason="max_output_tokens")
        return openai_response(data={"category_id": ["bakery"]})

    with openai_client_for(respond) as client, pytest.raises(CategoryUnavailable):
        OpenAICategoryClassifier(DEFAULT_MODEL, client).suggest("We bake bread.", [])


def test_openai_providers_share_the_default_model_and_allow_a_research_override(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", " ")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_RESEARCH_MODEL", raising=False)
    factories = (get_classifier, get_copy_writer, get_research_provider)
    for factory in factories:
        with closing(factory()) as provider:
            assert next(provider) is None

    monkeypatch.setenv("OPENAI_API_KEY", "testing")
    for factory in factories:
        with closing(factory()) as provider:
            assert next(provider).model == DEFAULT_MODEL

    monkeypatch.setenv("OPENAI_MODEL", " gpt-5.4-mini ")
    monkeypatch.setenv("OPENAI_RESEARCH_MODEL", " gpt-6.1-terra ")
    for factory, model in zip(factories, ("gpt-5.4-mini", "gpt-5.4-mini", "gpt-6.1-terra"), strict=True):
        with closing(factory()) as provider:
            assert next(provider).model == model
