import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TypeVar

from openai import OpenAI
from openai.types.responses import Response, ResponseOutputText
from pydantic import BaseModel


DEFAULT_MODEL = "gpt-6-luna"
Output = TypeVar("Output", bound=BaseModel)


def configured_model() -> str:
    return os.getenv("OPENAI_MODEL", "").strip() or DEFAULT_MODEL


@contextmanager
def openai_client() -> Iterator[OpenAI | None]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        yield None
        return
    with OpenAI(api_key=api_key, max_retries=0) as client:
        yield client


def response_text_parts(response: Response, *, allow_truncated: bool = False) -> list[ResponseOutputText]:
    truncated = (
        allow_truncated and response.status == "incomplete"
        and response.incomplete_details is not None
        and response.incomplete_details.reason == "max_output_tokens"
    )
    if response.status != "completed" and not truncated:
        raise ValueError("OpenAI did not return a complete result.")

    parts = []
    for item in response.output:
        if item.type != "message":
            continue
        for part in item.content:
            if part.type == "refusal":
                raise ValueError("OpenAI declined the request.")
            if part.type == "output_text":
                parts.append(part)
    if not parts:
        raise ValueError("OpenAI did not return text.")
    return parts


def complete_structured(
    client: OpenAI,
    model: str,
    output: type[Output],
    *,
    instructions: str,
    payload: str,
    max_tokens: int,
    timeout: float,
) -> Output:
    response = client.responses.create(
        model=model,
        instructions=instructions,
        input=payload,
        text={"format": {
            "type": "json_schema",
            "name": output.__name__,
            "strict": True,
            "schema": output.model_json_schema(),
        }},
        reasoning={"effort": "none"},
        max_output_tokens=max_tokens,
        store=False,
        timeout=timeout,
    )
    return output.model_validate_json("".join(part.text for part in response_text_parts(response)))
