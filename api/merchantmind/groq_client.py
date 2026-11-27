from typing import TypeVar

from groq import Groq
from groq.types.chat import ChatCompletion, ChatCompletionMessage
from pydantic import BaseModel


DEFAULT_MODEL = "openai/gpt-oss-20b"
Output = TypeVar("Output", bound=BaseModel)


def completed_message(response: ChatCompletion, *, allow_truncated: bool = False) -> ChatCompletionMessage:
    choice = next(iter(response.choices), None)
    finishes = ("stop", "length") if allow_truncated else ("stop",)
    if choice is None or choice.finish_reason not in finishes or getattr(choice.message, "refusal", None):
        raise ValueError("Groq did not return a complete result.")
    return choice.message


def complete_structured(
    client: Groq,
    model: str,
    output: type[Output],
    *,
    instructions: str,
    payload: str,
    max_tokens: int,
    timeout: float,
) -> Output:
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": instructions},
            {"role": "user", "content": payload},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": output.__name__,
                "strict": True,
                "schema": output.model_json_schema(),
            },
        },
        reasoning_effort="low",
        max_completion_tokens=max_tokens,
        timeout=timeout,
    )
    message = completed_message(response)
    if not message.content:
        raise ValueError("Groq did not return structured content.")
    return output.model_validate_json(message.content)
