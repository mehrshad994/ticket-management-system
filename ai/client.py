
import json
import logging
import os
import time

from dataclasses import dataclass, field
from pathlib import Path

import httpx

from utils.exceptions import (
    LLMConfigurationError,
    LLMRequestError
)


# Load environment variables from the project .env file.
# Values already present in the real environment take precedence.

try:
    from dotenv import load_dotenv

    load_dotenv(
        Path(__file__).resolve().parent.parent / ".env",
        override=False
    )

except ImportError:
    pass


logger = logging.getLogger("novastore")


# --------------------------------------------------
# PROVIDER SETTINGS
# --------------------------------------------------

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

GEMINI_BASE_URL = (
    "https://generativelanguage.googleapis.com/v1beta"
)

SUPPORTED_PROVIDERS = (
    "openrouter",
    "gemini"
)

DEFAULT_MODELS = {
    "openrouter": "openrouter/free",
    # flash-lite: 1s latency, large free daily quota,
    # best score on the triage eval. Set LLM_MODEL in
    # .env to override (e.g. gemini-3.8-flash, 20/day).
    "gemini": "gemini-flash-lite-latest"
}

TIMEOUT_SECONDS = 60.0
MAX_RETRIES = 4
RETRY_BACKOFF_SECONDS = 2.0

TRANSIENT_STATUS_CODES = (
    408,
    429,
    500,
    502,
    503,
    504
)


# --------------------------------------------------
# RESPONSE MODEL
# --------------------------------------------------

@dataclass
class ToolCall:

    id: str
    name: str
    arguments: dict
    thought_signature: str | None = None


@dataclass
class LLMResponse:

    content: str | None
    model: str
    tool_calls: list = field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int = 0

    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0


# --------------------------------------------------
# LLM CLIENT
# --------------------------------------------------

class LLMClient:
    """Minimal client for OpenAI-compatible and Gemini APIs."""

    def __init__(
        self,
        provider: str,
        model: str,
        api_key: str,
        base_url: str | None = None,
        timeout: float = TIMEOUT_SECONDS,
        max_retries: int = MAX_RETRIES,
        transport: httpx.BaseTransport | None = None
    ):

        if not isinstance(provider, str) or not provider.strip():
            raise LLMConfigurationError(
                "Provider must be a non-empty string."
            )

        provider = provider.strip().lower()

        if provider not in SUPPORTED_PROVIDERS:
            raise LLMConfigurationError(
                f"Unsupported provider: {provider}. "
                f"Use one of: {', '.join(SUPPORTED_PROVIDERS)}."
            )

        if not isinstance(model, str) or not model.strip():
            raise LLMConfigurationError(
                "Model must be a non-empty string."
            )

        if not isinstance(api_key, str) or not api_key.strip():
            raise LLMConfigurationError(
                "API key must be a non-empty string."
            )

        if base_url is None:
            base_url = (
                OPENROUTER_BASE_URL
                if provider == "openrouter"
                else GEMINI_BASE_URL
            )

        self.provider = provider
        self.model = model.strip()
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

        self._http = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            headers=self._default_headers()
        )

    # --------------------------------------------------
    # CONSTRUCTION
    # --------------------------------------------------

    @classmethod
    def from_environment(
        cls,
        provider: str | None = None,
        model: str | None = None,
        transport: httpx.BaseTransport | None = None
    ) -> "LLMClient":

        provider = (
            provider
            or os.getenv("LLM_PROVIDER")
            or cls._detect_provider()
        )

        provider = provider.strip().lower()

        if provider == "gemini":
            api_key = os.getenv("GEMINI_API_KEY")
        elif provider == "openrouter":
            api_key = os.getenv("OPENROUTER_API_KEY")
        else:
            raise LLMConfigurationError(
                f"Unsupported provider: {provider}."
            )

        if not api_key:
            variable = (
                "GEMINI_API_KEY"
                if provider == "gemini"
                else "OPENROUTER_API_KEY"
            )

            raise LLMConfigurationError(
                f"{variable} environment variable is required."
            )

        model = (
            model
            or os.getenv("LLM_MODEL")
            or DEFAULT_MODELS[provider]
        )

        return cls(
            provider=provider,
            model=model,
            api_key=api_key,
            transport=transport
        )

    @staticmethod
    def _detect_provider() -> str:

        if os.getenv("GEMINI_API_KEY"):
            return "gemini"

        if os.getenv("OPENROUTER_API_KEY"):
            return "openrouter"

        raise LLMConfigurationError(
            "No API key found. Set GEMINI_API_KEY or "
            "OPENROUTER_API_KEY in the .env file."
        )

    def _default_headers(self) -> dict:

        headers = {
            "Content-Type": "application/json"
        }

        if self.provider == "openrouter":
            headers["Authorization"] = f"Bearer {self.api_key}"

            application_name = os.getenv(
                "OPENROUTER_APP_NAME"
            )

            if application_name:
                headers["X-Title"] = application_name

        return headers

    # --------------------------------------------------
    # PUBLIC API
    # --------------------------------------------------

    def chat(
        self,
        messages: list,
        tools: list | None = None,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int | None = None
    ) -> LLMResponse:

        if not isinstance(messages, list) or not messages:
            raise LLMConfigurationError(
                "Messages must be a non-empty list."
            )

        if self.provider == "gemini":
            return self._chat_gemini(
                messages=messages,
                tools=tools,
                json_mode=json_mode,
                temperature=temperature,
                max_tokens=max_tokens
            )

        return self._chat_openai(
            messages=messages,
            tools=tools,
            json_mode=json_mode,
            temperature=temperature,
            max_tokens=max_tokens
        )

    def ping(self, prompt: str = "Reply with the single word: ok") -> dict:

        started_at = time.perf_counter()

        response = self.chat(
            messages=[
                {"role": "user", "content": prompt}
            ]
        )

        latency_ms = int(
            (time.perf_counter() - started_at) * 1000
        )

        return {
            "provider": self.provider,
            "model": response.model,
            "latency_ms": latency_ms,
            "content": response.content,
            "input_tokens": response.input_tokens,
            "output_tokens": response.output_tokens
        }

    def list_models(self) -> list:

        if self.provider == "gemini":
            endpoint = "/models"
            parameters = {"key": self.api_key}
            headers = {}

        else:
            endpoint = "/models"
            parameters = {}
            headers = self._default_headers()

        data = self._send(
            method="GET",
            endpoint=endpoint,
            parameters=parameters,
            headers=headers
        )

        if self.provider == "gemini":
            return [
                entry["name"].removeprefix("models/")
                for entry in data.get("models", [])
            ]

        return [
            entry["id"]
            for entry in data.get("data", [])
        ]

    def close(self):

        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):

        self.close()

    # --------------------------------------------------
    # OPENAI-COMPATIBLE PROVIDERS (OpenRouter)
    # --------------------------------------------------

    def _chat_openai(
        self,
        messages: list,
        tools: list | None,
        json_mode: bool,
        temperature: float,
        max_tokens: int | None
    ) -> LLMResponse:

        payload = {
            "model": self.model,
            "messages": self._sanitize_messages(messages),
            "temperature": temperature
        }

        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        if json_mode:
            payload["response_format"] = {
                "type": "json_object"
            }

        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        started_at = time.perf_counter()

        data = self._send(
            method="POST",
            endpoint="/chat/completions",
            payload=payload
        )

        latency_ms = int(
            (time.perf_counter() - started_at) * 1000
        )

        choice = self._first_choice(data)

        message = choice.get("message") or {}

        tool_calls = [
            self._openai_tool_call(entry)
            for entry in message.get("tool_calls") or []
        ]

        usage = data.get("usage") or {}

        return LLMResponse(
            content=message.get("content"),
            model=data.get("model", self.model),
            tool_calls=tool_calls,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            latency_ms=latency_ms
        )

    @staticmethod
    def _first_choice(data: dict) -> dict:

        choices = data.get("choices")

        if not choices:
            raise LLMRequestError(
                "Model returned no choices."
            )

        return choices[0]

    @staticmethod
    def _openai_tool_call(entry: dict) -> ToolCall:

        function = entry.get("function") or {}

        raw_arguments = function.get("arguments") or "{}"

        try:
            arguments = json.loads(raw_arguments)

        except ValueError:
            arguments = {"_raw": raw_arguments}

        return ToolCall(
            id=entry.get("id") or f"call_{function.get('name', 'unknown')}",
            name=function.get("name") or "",
            arguments=arguments
        )

    # --------------------------------------------------
    # MESSAGE SANITIZING
    # --------------------------------------------------

    @staticmethod
    def _sanitize_messages(messages: list) -> list:
        """Drop provider-specific fields before OpenAI calls."""

        cleaned = []

        for message in messages:

            tool_calls = message.get("tool_calls")

            if message.get("role") != "assistant" or not tool_calls:
                cleaned.append(message)
                continue

            without_tools = {
                key: value
                for key, value in message.items()
                if key != "tool_calls"
            }

            without_tools["tool_calls"] = [
                {
                    "id": tool_call.get("id"),
                    "type": "function",
                    "function": {
                        "name": (
                            tool_call.get("function") or {}
                        ).get("name"),
                        "arguments": (
                            tool_call.get("function") or {}
                        ).get("arguments")
                    }
                }
                for tool_call in tool_calls
            ]

            cleaned.append(without_tools)

        return cleaned

    # --------------------------------------------------
    # GEMINI
    # --------------------------------------------------

    def _chat_gemini(
        self,
        messages: list,
        tools: list | None,
        json_mode: bool,
        temperature: float,
        max_tokens: int | None
    ) -> LLMResponse:

        system_text, contents = self._to_gemini_contents(messages)

        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature
            }
        }

        if system_text:
            payload["systemInstruction"] = {
                "parts": [{"text": system_text}]
            }

        if tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        self._to_gemini_declaration(tool["function"])
                        for tool in tools
                        if tool.get("type") == "function"
                    ]
                }
            ]

        if json_mode:
            payload["generationConfig"]["responseMimeType"] = (
                "application/json"
            )

        if max_tokens is not None:
            payload["generationConfig"]["maxOutputTokens"] = max_tokens

        endpoint = (
            f"/models/{self.model}:generateContent"
        )

        started_at = time.perf_counter()

        data = self._send(
            method="POST",
            endpoint=endpoint,
            payload=payload,
            parameters={"key": self.api_key}
        )

        latency_ms = int(
            (time.perf_counter() - started_at) * 1000
        )

        return self._parse_gemini_response(data, latency_ms)

    def _to_gemini_contents(self, messages: list) -> tuple:

        system_parts = []
        contents = []

        for message in messages:

            role = message.get("role")
            content = message.get("content")

            if role == "system":
                if content:
                    system_parts.append(content)
                continue

            if role == "assistant":
                parts = []

                if content:
                    parts.append({"text": content})

                for tool_call in message.get("tool_calls") or []:
                    function = tool_call.get("function") or {}

                    function_part = {
                        "functionCall": {
                            "name": function.get("name"),
                            "args": self._safe_json(
                                function.get("arguments")
                            )
                        }
                    }

                    # Thinking models require the signature
                    # of a function call to be echoed back.
                    signature = tool_call.get(
                        "thought_signature"
                    )

                    if signature:
                        function_part["thoughtSignature"] = (
                            signature
                        )

                    parts.append(function_part)

                if parts:
                    contents.append({
                        "role": "model",
                        "parts": parts
                    })

                continue

            if role == "tool":
                contents.append({
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": message.get("name", "tool"),
                                "response": {
                                    "output": content
                                }
                            }
                        }
                    ]
                })

                continue

            contents.append({
                "role": "user",
                "parts": [{"text": content or ""}]
            })

        return "\n".join(system_parts), contents

    @staticmethod
    def _safe_json(value) -> dict:

        if isinstance(value, dict):
            return value

        if not isinstance(value, str):
            return {}

        try:
            parsed = json.loads(value)

            return parsed if isinstance(parsed, dict) else {}

        except ValueError:
            return {"_raw": value}

    @staticmethod
    def _to_gemini_declaration(function: dict) -> dict:

        return {
            "name": function.get("name"),
            "description": function.get("description", ""),
            "parameters": function.get("parameters") or {
                "type": "object",
                "properties": {}
            }
        }

    @staticmethod
    def _parse_gemini_response(data: dict, latency_ms: int) -> LLMResponse:

        candidates = data.get("candidates") or []

        if not candidates:
            raise LLMRequestError(
                "Gemini returned no candidates."
            )

        parts = (
            candidates[0]
            .get("content", {})
            .get("parts") or []
        )

        text_fragments = []
        tool_calls = []

        for index, part in enumerate(parts):

            if "text" in part:
                text_fragments.append(part["text"])
                continue

            function_call = part.get("functionCall")

            if function_call:
                signature = (
                    part.get("thoughtSignature")
                    or function_call.get("thoughtSignature")
                )

                tool_calls.append(
                    ToolCall(
                        id=f"call_{function_call.get('name', 'unknown')}"
                           f"_{index}",
                        name=function_call.get("name") or "",
                        arguments=function_call.get("args") or {},
                        thought_signature=signature
                    )
                )

        usage = data.get("usageMetadata") or {}

        return LLMResponse(
            content="\n".join(text_fragments) or None,
            model=data.get("modelVersion") or "",
            tool_calls=tool_calls,
            input_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount"),
            latency_ms=latency_ms
        )

    # --------------------------------------------------
    # HTTP
    # --------------------------------------------------

    def _send(
        self,
        method: str,
        endpoint: str,
        payload: dict | None = None,
        parameters: dict | None = None,
        headers: dict | None = None
    ) -> dict:

        attempt = 0
        last_error = None

        while attempt < self.max_retries:

            attempt += 1

            try:
                response = self._http.request(
                    method=method,
                    url=endpoint,
                    params=parameters,
                    json=payload,
                    headers=headers
                )

            except httpx.TimeoutException as error:
                last_error = error
                self._wait_before_retry(attempt)
                continue

            except httpx.TransportError as error:
                last_error = error
                self._wait_before_retry(attempt)
                continue

            if response.status_code in TRANSIENT_STATUS_CODES:

                # A daily quota is not transient: retrying
                # cannot succeed until the window resets.
                if (
                    response.status_code == 429
                    and "retry in" in response.text.lower()
                ):
                    raise LLMRequestError(
                        self._describe_failure(response)
                    )

                last_error = RuntimeError(
                    f"HTTP {response.status_code}"
                )

                self._wait_before_retry(attempt)
                continue

            if response.status_code >= 400:
                raise LLMRequestError(
                    self._describe_failure(response)
                )

            try:
                return response.json()

            except ValueError as error:
                raise LLMRequestError(
                    "Model provider returned invalid JSON."
                ) from error

        raise LLMRequestError(
            f"Request failed after {self.max_retries} attempts: "
            f"{last_error}"
        )

    @staticmethod
    def _wait_before_retry(attempt: int):

        time.sleep(
            RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
        )

    @staticmethod
    def _describe_failure(response: httpx.Response) -> str:

        body = response.text[:300]

        return (
            f"Model provider error "
            f"(HTTP {response.status_code}): {body}"
        )

    @staticmethod
    def log_call(response: LLMResponse, operation: str):

        logger.info(
            "%s | model=%s | latency=%sms | tokens=%s/%s | tool_calls=%s",
            operation,
            response.model or "unknown",
            response.latency_ms,
            response.input_tokens,
            response.output_tokens,
            len(response.tool_calls)
        )
