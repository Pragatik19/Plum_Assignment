"""Thin Groq client wrapper that enforces validated, structured output.

Responsibilities:
* Build the Groq client lazily from settings.
* Provide a single ``structured_completion`` that returns a validated Pydantic
  model, with bounded retries on transport errors and on schema-validation
  failures (the validation error is fed back to the model on retry).
* Support both text-only and vision (image) prompts.

Every public method raises :class:`LLMError` on unrecoverable failure so callers
(agents) can degrade gracefully rather than crash.
"""

from __future__ import annotations

import json
import logging
from typing import Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from ..config import Settings, get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Raised when the LLM call cannot produce a valid result."""


class LLMUnavailable(LLMError):
    """Raised when the LLM is intentionally disabled (offline / no key)."""


class GroqClient:
    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self._client = None

    @property
    def enabled(self) -> bool:
        return self.settings.llm_enabled

    def _get_client(self):
        if self._client is None:
            if not self.settings.groq_api_key:
                raise LLMUnavailable("GROQ_API_KEY not configured")
            from groq import Groq  # imported lazily so offline runs need no key

            self._client = Groq(
                api_key=self.settings.groq_api_key,
                timeout=self.settings.llm_timeout_seconds,
                max_retries=0,  # we manage retries ourselves
            )
        return self._client

    # ------------------------------------------------------------------ #
    def structured_completion(
        self,
        *,
        schema: Type[T],
        system_prompt: str,
        user_prompt: str,
        image_data_url: Optional[str] = None,
        temperature: float = 0.0,
    ) -> T:
        """Call Groq and return a validated instance of ``schema``.

        Raises :class:`LLMUnavailable` if disabled, :class:`LLMError` on
        exhausted retries.
        """
        if not self.enabled:
            raise LLMUnavailable("LLM disabled (offline mode or missing key)")

        model = self.settings.groq_vision_model if image_data_url else self.settings.groq_text_model
        schema_hint = json.dumps(_simplified_schema(schema), indent=2)

        base_system = (
            f"{system_prompt}\n\n"
            "You MUST respond with a single JSON object that conforms exactly to "
            "this schema (no markdown, no commentary):\n"
            f"{schema_hint}"
        )

        user_content: object
        if image_data_url:
            user_content = [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ]
        else:
            user_content = user_prompt

        last_err: Optional[Exception] = None
        retry_suffix = ""
        for attempt in range(self.settings.llm_max_retries + 1):
            try:
                client = self._get_client()
                resp = client.chat.completions.create(
                    model=model,
                    temperature=temperature,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": base_system + retry_suffix},
                        {"role": "user", "content": user_content},
                    ],
                )
                raw = resp.choices[0].message.content or "{}"
                data = json.loads(raw)
                return schema.model_validate(data)
            except (ValidationError, json.JSONDecodeError) as e:
                last_err = e
                retry_suffix = (
                    f"\n\nYour previous response was invalid: {e}. "
                    "Return ONLY valid JSON matching the schema."
                )
                logger.warning("LLM schema validation failed (attempt %s): %s", attempt + 1, e)
            except Exception as e:  # transport / API errors
                last_err = e
                logger.warning("LLM call failed (attempt %s): %s", attempt + 1, e)

        raise LLMError(f"LLM failed after {self.settings.llm_max_retries + 1} attempts: {last_err}")


def _simplified_schema(schema: Type[BaseModel]) -> dict:
    """A compact field->type hint map; cheaper for the model than full JSONSchema."""
    out: dict[str, str] = {}
    for name, field in schema.model_fields.items():
        ann = field.annotation
        out[name] = getattr(ann, "__name__", str(ann))
    return out


_default_client: Optional[GroqClient] = None


def get_groq_client() -> GroqClient:
    global _default_client
    if _default_client is None:
        _default_client = GroqClient()
    return _default_client
