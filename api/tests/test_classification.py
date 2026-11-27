import json

import httpx
import pytest
from groq import Groq

from merchantmind.classification import Category, CategoryUnavailable, GroqCategoryClassifier
from merchantmind.groq_client import DEFAULT_MODEL


@pytest.mark.parametrize("category_id", ["bakery", None])
def test_groq_adapter_parses_a_structured_category(category_id):
    description = "We bake bread and cakes."
    categories = [Category(id="bakery", name="Bakery", parent_id=None, selectable=True)]

    def respond(request):
        assert request.url.host == "api.groq.com"
        assert request.url.path == "/openai/v1/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == DEFAULT_MODEL
        schema = body["response_format"]["json_schema"]
        assert schema["strict"] is True
        assert schema["schema"]["required"] == ["category_id"]
        assert schema["schema"]["additionalProperties"] is False
        assert json.loads(body["messages"][1]["content"]) == {
            "description": description,
            "categories": [item.model_dump() for item in categories],
        }
        return httpx.Response(200, json={
            "id": "chat_demo", "object": "chat.completion", "created": 0, "model": DEFAULT_MODEL,
            "choices": [{
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps({"category_id": category_id})},
            }],
        })

    with Groq(
        api_key="testing", base_url="https://api.groq.com",
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    ) as client:
        assert GroqCategoryClassifier(DEFAULT_MODEL, client).suggest(description, categories) == category_id


def test_groq_rate_limit_triggers_classification_fallback():
    def respond(_request):
        return httpx.Response(429, json={"error": {"message": "Free plan limit reached"}})

    with Groq(
        api_key="testing", max_retries=0, base_url="https://api.groq.com",
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    ) as client, pytest.raises(CategoryUnavailable):
        GroqCategoryClassifier(DEFAULT_MODEL, client).suggest("We bake bread.", [])
