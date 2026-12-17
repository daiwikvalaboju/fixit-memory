"""
Talks to the LLM (Groq) and makes sure we always get valid JSON back.

WHY: the problem statement warns that models sometimes return broken output.
So we: ask for JSON -> try to parse it -> check it with Pydantic -> if wrong, tell the model
what was wrong and try again (up to 3 times).
"""

import json
import re

from pydantic import BaseModel, ValidationError

from .config import settings


class LLMError(Exception):
    pass


def extract_json(text: str) -> dict:
    """Models sometimes wrap JSON in ```json fences or add a sentence. Pull out the {...} part."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        raise ValueError("no JSON object found")
    return json.loads(match.group(0))


class GroqLLM:
    def __init__(self, model: str = settings.groq_model, api_key: str = settings.groq_api_key):
        from groq import Groq   # imported here so the tests can run without the package configured
        if not api_key:
            raise LLMError("GROQ_API_KEY is missing. Put it in your .env file.")
        self.client = Groq(api_key=api_key)
        self.model = model

    def complete(self, messages: list[dict]) -> str:
        response = self.client.chat.completions.create(
            model=self.model, messages=messages, temperature=0.2,
            response_format={"type": "json_object"},
        )
        return response.choices[0].message.content


def ask_json(llm, system: str, user: str, schema: type[BaseModel], check=None, retries: int = 3):
    """Ask the LLM, validate the answer, retry with the error message if it's wrong.
    `check` is an optional extra rule (e.g. "worker must be a plumber") that returns an
    error string or None."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    last_error = "unknown"
    for _ in range(retries):
        try:
            raw = llm.complete(messages)
        except Exception as e:          # network error, rate limit, etc.
            last_error = f"LLM call failed: {e}"
            continue
        try:
            parsed = schema.model_validate(extract_json(raw))
            problem = check(parsed) if check else None
            if problem is None:
                return parsed
            last_error = problem
        except (ValueError, ValidationError) as e:
            last_error = f"Invalid JSON: {e}"
        # Show the model its own answer and what was wrong, then ask again.
        messages += [{"role": "assistant", "content": raw},
                     {"role": "user", "content": f"That answer was not valid: {last_error}. "
                                                 f"Reply again with ONLY the corrected JSON."}]
    raise LLMError(last_error)
