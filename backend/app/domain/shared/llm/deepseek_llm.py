"""DeepSeek LLM implementation.

This module provides the DeepSeek LLM implementation that works with
DeepSeek's API. DeepSeek uses an OpenAI-compatible API format but with
its own endpoint and authentication.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from backend.app.domain.shared.llm.base_llm import BaseLLM, ChatResponse, Message


class DeepSeekLLMError(RuntimeError):
    """Raised when DeepSeek API call fails."""


class DeepSeekLLM(BaseLLM):
    """DeepSeek LLM provider implementation.
    
    This class implements the BaseLLM interface for DeepSeek's chat API.
    DeepSeek provides an OpenAI-compatible API with its own endpoint.
    
    Attributes:
        api_key: The API key for authentication.
        base_url: The base URL for the API.
        model: The model identifier to use.
        default_temperature: Default temperature for generation.
        default_max_tokens: Default max tokens for generation.
    
    Example:
        >>> from backend.app.domain.shared.settings import load_settings
        >>> settings = load_settings('config/settings.yaml')
        >>> llm = DeepSeekLLM(settings)
        >>> response = llm.chat([Message(role='user', content='Hello')])
    """
    
    DEFAULT_BASE_URL = "https://api.deepseek.com"
    
    def __init__(
        self,
        settings: Any,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the DeepSeek LLM provider.
        
        Args:
            settings: Application settings containing LLM configuration.
            api_key: Optional API key override (falls back to env var DEEPSEEK_API_KEY).
            base_url: Optional base URL override.
            **kwargs: Additional configuration overrides.
        
        Raises:
            ValueError: If API key is not provided and not found in environment.
        """
        self.model = settings.llm.model
        self.default_temperature = settings.llm.temperature
        self.default_max_tokens = settings.llm.max_tokens
        
        # API key: explicit > settings.yaml > env var
        self.api_key = (
            api_key
            or getattr(settings.llm, "api_key", None)
            or os.environ.get("DEEPSEEK_API_KEY")
        )
        if not self.api_key:
            raise ValueError(
                "DeepSeek API key not provided. Set llm.api_key in settings.yaml, "
                "DEEPSEEK_API_KEY in .env, or pass api_key parameter."
            )

        # Base URL: explicit > settings > default
        self.base_url = (
            base_url
            or getattr(settings.llm, "base_url", None)
            or self.DEFAULT_BASE_URL
        )
        
        # Store any additional kwargs for future use
        self._extra_config = kwargs
    
    def chat(
        self,
        messages: List[Message],
        trace: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResponse:
        """Generate a chat completion using DeepSeek API.
        
        Args:
            messages: List of conversation messages.
            trace: Optional TraceContext for observability (reserved for Stage F).
            **kwargs: Override parameters (temperature, max_tokens, thinking_disabled, etc.).
                thinking_disabled defaults to True for V4: thinking shares the output
                budget with content and can exhaust max_tokens. Pass False to enable.
        
        Returns:
            ChatResponse with generated content and metadata.
        
        Raises:
            ValueError: If messages are invalid.
            DeepSeekLLMError: If API call fails or content is empty after thinking truncation.
        """
        # Validate input
        self.validate_messages(messages)
        
        # Prepare request parameters
        temperature = kwargs.get("temperature", self.default_temperature)
        max_tokens = kwargs.get("max_tokens", self.default_max_tokens)
        model = kwargs.get("model", self.model)
        # V4 thinking is on by API default; disable unless caller opts in.
        thinking_disabled = bool(kwargs.get("thinking_disabled", True))
        response_format = kwargs.get("response_format")
        
        # Convert messages to API format
        api_messages = [{"role": m.role, "content": m.content} for m in messages]
        
        # Make API call
        try:
            response_data = self._call_api(
                messages=api_messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                thinking_disabled=thinking_disabled,
                response_format=response_format,
            )
            
            choice = response_data["choices"][0]
            message = choice["message"]
            content = message.get("content")
            usage = response_data.get("usage")
            finish_reason = choice.get("finish_reason")
            reasoning_content = message.get("reasoning_content")

            if content is None or (isinstance(content, str) and not content.strip()):
                raise DeepSeekLLMError(
                    self._empty_content_error(
                        finish_reason=finish_reason,
                        has_reasoning=bool(
                            isinstance(reasoning_content, str) and reasoning_content.strip()
                        ),
                        thinking_disabled=thinking_disabled,
                        max_tokens=max_tokens,
                    )
                )
            
            return ChatResponse(
                content=content,
                model=response_data.get("model", model),
                usage=usage,
                raw_response=response_data,
            )
        except KeyError as e:
            raise DeepSeekLLMError(
                f"[DeepSeek] Unexpected response format: missing key {e}"
            ) from e
        except Exception as e:
            if isinstance(e, DeepSeekLLMError):
                raise
            raise DeepSeekLLMError(
                f"[DeepSeek] API call failed: {type(e).__name__}: {e}"
            ) from e

    @staticmethod
    def _empty_content_error(
        *,
        finish_reason: Any,
        has_reasoning: bool,
        thinking_disabled: bool,
        max_tokens: int,
    ) -> str:
        parts = [
            "[DeepSeek] API 返回空 content，无法使用模型输出。",
            f"finish_reason={finish_reason!r}",
            f"max_tokens={max_tokens}",
        ]
        if has_reasoning and not thinking_disabled:
            parts.append(
                "检测到 reasoning_content 非空：V4 thinking 可能占满输出预算；"
                "请对该任务传 thinking_disabled=True，或提高 max_tokens。"
            )
        elif has_reasoning:
            parts.append("检测到 reasoning_content 非空，但 content 仍为空。")
        elif finish_reason == "length":
            parts.append("输出被截断（finish_reason=length），请提高 max_tokens。")
        return " ".join(parts)
    
    def _call_api(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float,
        max_tokens: int,
        *,
        thinking_disabled: bool = True,
        response_format: Any = None,
    ) -> Dict[str, Any]:
        """Make the actual API call to DeepSeek.
        
        This method is separated to allow easy mocking in tests.
        
        Args:
            messages: Messages in API format.
            model: Model identifier.
            temperature: Generation temperature.
            max_tokens: Maximum tokens to generate.
            thinking_disabled: When True, send thinking.type=disabled (chat() default).
            response_format: Optional OpenAI-compatible response_format (e.g. json_object).
        
        Returns:
            Raw API response as dictionary.
        
        Raises:
            DeepSeekLLMError: If the API call fails.
        """
        import httpx
        
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if thinking_disabled:
            payload["thinking"] = {"type": "disabled"}
        if response_format is not None:
            payload["response_format"] = response_format
        
        try:
            with httpx.Client(timeout=60.0) as client:
                response = client.post(url, json=payload, headers=headers)
                
                if response.status_code != 200:
                    error_detail = self._parse_error_response(response)
                    raise DeepSeekLLMError(
                        f"[DeepSeek] API error (HTTP {response.status_code}): {error_detail}"
                    )
                
                return response.json()
        except httpx.TimeoutException as e:
            raise DeepSeekLLMError(
                f"[DeepSeek] Request timed out after 60 seconds"
            ) from e
        except httpx.RequestError as e:
            raise DeepSeekLLMError(
                f"[DeepSeek] Connection failed: {type(e).__name__}: {e}"
            ) from e
    
    def _parse_error_response(self, response: Any) -> str:
        """Parse error details from API response.
        
        Args:
            response: The HTTP response object.
        
        Returns:
            Human-readable error message.
        """
        try:
            error_data = response.json()
            if "error" in error_data:
                error = error_data["error"]
                if isinstance(error, dict):
                    return error.get("message", str(error))
                return str(error)
            return response.text
        except Exception:
            return response.text or "Unknown error"
