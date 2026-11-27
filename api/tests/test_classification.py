import json

import httpx
from openai import OpenAI

from merchantmind.classification import Category, OpenAICategoryClassifier


def test_openai_adapter_parses_a_structured_category():
    description = "We bake bread and cakes."
    categories = [Category(id="bakery", name="Bakery", parent_id=None, selectable=True)]

    def respond(request):
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        assert body["store"] is False
        assert body["text"]["format"]["strict"] is True
        assert json.loads(body["input"]) == {
            "description": description,
            "categories": [item.model_dump() for item in categories],
        }
        return httpx.Response(200, json={
            "id": "resp_demo",
            "object": "response",
            "status": "completed",
            "output": [{
                "type": "message",
                "id": "msg_demo",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": '{"category_id":"bakery"}', "annotations": []}],
            }],
        })

    with OpenAI(
        api_key="testing",
        base_url="https://example.test/v1",
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    ) as client:
        assert OpenAICategoryClassifier("gpt-4.1-mini", client).suggest(description, categories) == "bakery"
