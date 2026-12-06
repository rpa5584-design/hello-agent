"""Basic chat transport only; no database access or retrieval."""

import httpx
from urllib.parse import quote

from app.config import get_openrouter_api_key, get_openrouter_model


class ChatConfigurationError(RuntimeError):
    """Required backend configuration is absent."""


class ChatProviderError(RuntimeError):
    """Provider failed to return usable assistant text."""


DEFAULT_MAX_TOKENS = 2048


def complete_message(message: str) -> str:
    return complete_messages([{"role": "user", "content": message}])


def complete_messages(messages: list[dict[str, str]], *, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
    key, model = get_openrouter_api_key(), get_openrouter_model()
    if not key or not model:
        raise ChatConfigurationError("Chat is not configured.")
    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or not 1 <= max_tokens <= 8192:
        raise ValueError("max_tokens must be between 1 and 8192")
    request = httpx.Request(
        "POST", "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"model": model, "messages": messages, "max_tokens": max_tokens,
              "reasoning": {"enabled": False}},
        extensions={"timeout": httpx.Timeout(30.0).as_dict()},
    )
    try:
        # No redirects or retries; never log provider bodies or headers.
        with httpx.HTTPTransport(retries=0) as transport:
            response = transport.handle_request(request)
            try:
                response.read()
                if not 200 <= response.status_code < 300:
                    raise ChatProviderError("Chat service is unavailable. Please retry later.")
                payload = response.json()
            finally:
                response.close()
        answer = payload["choices"][0]["message"]
        text = answer["content"]
        if answer.get("role") != "assistant" or not isinstance(text, str) or not text.strip() or key in text:
            raise ValueError("Invalid assistant text")
        return text.strip()
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise ChatProviderError("Chat service returned no usable answer. Please retry later.") from None


def complete_vision(messages: list[dict], *, timeout_seconds: float = 45.0,
                    max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
    """Verify configured model image input support, then send one image prompt."""
    key, model = get_openrouter_api_key(), get_openrouter_model()
    if not key or not model:
        raise ChatConfigurationError("Chat is not configured.")
    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or not 1 <= max_tokens <= 8192:
        raise ValueError("max_tokens must be between 1 and 8192")
    if len(model.split("/")) != 2:
        raise ChatProviderError("Configured model capability could not be verified.")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    try:
        with httpx.HTTPTransport(retries=0) as transport:
            catalog = transport.handle_request(httpx.Request(
                "GET", "https://openrouter.ai/api/v1/models/" +
                quote(model, safe="/") + "/endpoints", headers=headers,
                extensions={"timeout": httpx.Timeout(10.0).as_dict()}))
            try:
                catalog.read()
                if not 200 <= catalog.status_code < 300:
                    raise ChatProviderError("Configured model capability could not be verified.")
                descriptor = catalog.json()["data"]["architecture"]["input_modalities"]
            finally:
                catalog.close()
            if not isinstance(descriptor, list) or "image" not in descriptor:
                raise ChatProviderError("Configured model does not support image input.")
            response = transport.handle_request(httpx.Request(
                "POST", "https://openrouter.ai/api/v1/chat/completions",
                headers=headers, json={"model": model, "messages": messages,
                                       "max_tokens": max_tokens,
                                       "reasoning": {"enabled": False}},
                extensions={"timeout": httpx.Timeout(timeout_seconds).as_dict()}))
            try:
                response.read()
                if not 200 <= response.status_code < 300:
                    raise ChatProviderError("Vision service is unavailable. Please retry later.")
                payload = response.json()
            finally:
                response.close()
        answer = payload["choices"][0]["message"]
        text = answer["content"]
        if answer.get("role") != "assistant" or not isinstance(text, str) or not text.strip() or key in text:
            raise ValueError("Invalid assistant text")
        return text.strip()
    except ChatProviderError:
        raise
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise ChatProviderError("Vision service returned no usable answer. Please retry later.") from None
