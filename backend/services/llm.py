class LLMError(RuntimeError):
    pass


class LLMNotConfiguredError(LLMError):
    pass


class GeminiLLM:
    def __init__(
        self,
        api_key: str | None,
        model: str = "gemini-3.5-flash",
        temperature: float = 0.0,
        max_output_tokens: int = 2048,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self._client = None

    def _get_client(self):
        if not self.api_key:
            raise LLMNotConfiguredError(
                "GEMINI_API_KEY n'est pas configurée. Copiez .env.example vers .env "
                "et renseignez votre clé personnelle."
            )

        if self._client is None:
            try:
                from google import genai
            except ImportError as exc:
                raise LLMError("Le paquet google-genai n'est pas installé.") from exc
            self._client = genai.Client(api_key=self.api_key)

        return self._client

    def generate(self, prompt: str) -> str:
        client = self._get_client()

        try:
            from google.genai import types

            response = client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=self.temperature,
                    max_output_tokens=self.max_output_tokens,
                    thinking_config=types.ThinkingConfig(thinking_budget=0),
                ),
            )
        except Exception as exc:
            raise LLMError(f"Erreur de l'API Gemini : {exc}") from exc

        text = (response.text or "").strip()
        if not text:
            raise LLMError("Gemini a renvoyé une réponse vide.")
        return text
