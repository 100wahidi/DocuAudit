import asyncio
import random
import time
from collections.abc import Sequence
from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncGroq,
    Groq,
    RateLimitError,
)
from modules.core.Secrets import Settings



class GroqProvider:
    """Groq provider with model fallback and retry handling."""

    DEFAULT_MODELS = (
                        "llama-3.1-8b-instant",

                        "llama-3.3-70b-versatile",

                        "openai/gpt-oss-20b",

                        "openai/gpt-oss-120b",

                        "qwen/qwen3-32b",

                        "groq/compound",

                        "groq/compound-mini",
                        
                    )

    RETRYABLE_ERRORS = (
        RateLimitError,
        APITimeoutError,
        APIConnectionError,
    )

    def __init__(
        self,
        settings: Settings,
        *,
        models: Sequence[str] | None = None,
        max_retries: int = 3,
        base_delay: float = 1.0,
        timeout: float = 60.0,
    ) -> None:
        self.settings=settings
        self.api_key = self.settings.GROQ_API_KEY
        if not self.api_key:
            raise ValueError("GROQ_API_KEY is required.")

        self.operational_llms = list(models or self.DEFAULT_MODELS)
        if not self.operational_llms:
            raise ValueError("At least one Groq model is required.")

        self.model = self.operational_llms[0]
        self.max_retries = max_retries
        self.base_delay = base_delay

        self.client = Groq(
            api_key=self.api_key,
            timeout=timeout,
            max_retries=0,
        )

    def get_llm_client(self) -> Groq:
        return self.client

    def get_available_models(self) -> list[str]:
        return self.operational_llms.copy()

    def handlel_llm(self) -> str:
        """Backward-compatible misspelled method."""
        return self.model

    @staticmethod
    def _messages(
        system_prompt: str,
        user_prompt: str,
    ) -> list[dict[str, str]]:
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    @staticmethod
    def _is_retryable(exc: Exception) -> bool:
        if isinstance(exc, GroqProvider.RETRYABLE_ERRORS):
            return True

        return isinstance(exc, APIStatusError) and exc.status_code >= 500

    def _sleep(self, attempt: int) -> None:
        delay = self.base_delay * (2**attempt)
        delay += random.uniform(0, 0.25)
        time.sleep(delay)

    async def _async_sleep(self, attempt: int) -> None:
        delay = self.base_delay * (2**attempt)
        delay += random.uniform(0, 0.25)
        await asyncio.sleep(delay)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model: str | None = None,
    ) -> str:
        selected_models = [model] if model else self.operational_llms
        last_error: Exception | None = None

        for selected_model in selected_models:
            for attempt in range(self.max_retries + 1):
                try:
                    response = self.client.chat.completions.create(
                        model=selected_model,
                        messages=self._messages(system_prompt, user_prompt),
                    )

                    self.model = selected_model
                    return response.choices[0].message.content or ""

                except Exception as exc:
                    last_error = exc

                    if not self._is_retryable(exc):
                        break

                    if attempt < self.max_retries:
                        self._sleep(attempt)

        raise RuntimeError(
            f"All Groq models failed. Last error: {last_error!r}"
        ) from last_error