import logging
import os

from openai import OpenAI

logger = logging.getLogger(__name__)


class LLMClient:
    """Тонкая обёртка над OpenAI-совместимым Chat Completions API.

    Если OPENAI_API_KEY не задан, клиент считается недоступным и бот
    работает в деградированном режиме (память хранится, но ответы
    не генерируются).
    """

    def __init__(self) -> None:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        base_url = os.getenv("OPENAI_BASE_URL", "").strip() or None
        self.model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
        self._client: OpenAI | None = None
        if api_key:
            self._client = OpenAI(api_key=api_key, base_url=base_url)
        else:
            logger.warning("OPENAI_API_KEY не задан: LLM-ответы отключены.")

    @property
    def available(self) -> bool:
        return self._client is not None

    def generate(self, messages: list[dict[str, str]]) -> str | None:
        """Вернуть текст ответа модели или None при любой ошибке API."""
        if self._client is None:
            return None
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.7,
            )
        except Exception:
            logger.exception("Ошибка запроса к LLM")
            return None
        content = response.choices[0].message.content
        return content.strip() if content else None
