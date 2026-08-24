"""Unit tests for LLM Factory.

Tests the factory pattern implementation, provider routing logic,
and error handling for the LLM abstraction layer.
"""

import pytest

from backend.app.domain.shared.settings import load_settings
from backend.app.domain.shared.llm.base_llm import BaseLLM, ChatResponse, Message
from backend.app.domain.shared.llm.llm_factory import LLMFactory


def create_test_config(provider="fake", **overrides):
    """Helper to create complete test configuration."""
    base_config = {
        "llm": {
            "provider": provider,
            "model": "fake-model",
            "temperature": 0.0,
            "max_tokens": 1000,
        },
        "vision_llm": {
            "enabled": True,
            "provider": "openai",
            "model": "fake-vlm",
            "max_image_size": 2048,
        },
        "observability": {
            "log_level": "INFO",
            "trace_enabled": False,
            "trace_file": "./logs/traces.jsonl",
            "structured_logging": False,
        },
        "image_generation": {
            "provider": "gpt_image",
            "model": "gpt-image-2",
            "size": "1024x1024",
            "output_collection": "product_generation",
        },
    }
    
    # Apply overrides
    for key, value in overrides.items():
        if "." in key:
            section, field = key.split(".", 1)
            if section in base_config:
                base_config[section][field] = value
        else:
            base_config[key] = value
    
    # Convert to YAML string
    import yaml
    return yaml.dump(base_config)


class FakeLLM(BaseLLM):
    """Mock LLM implementation for testing."""
    
    def __init__(self, settings, **kwargs):
        self.settings = settings
        self.kwargs = kwargs
    
    def chat(self, messages, trace=None, **kwargs):
        """Return deterministic test response."""
        self.validate_messages(messages)
        return ChatResponse(
            content="fake response",
            model="fake-model",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        )


class TestLLMFactory:
    """Test suite for LLMFactory."""
    
    def setup_method(self):
        """Clear provider registry before each test."""
        LLMFactory._PROVIDERS.clear()
    
    def test_register_provider_success(self):
        """Test successful provider registration."""
        LLMFactory.register_provider("fake", FakeLLM)
        assert "fake" in LLMFactory._PROVIDERS
        assert LLMFactory._PROVIDERS["fake"] == FakeLLM
    
    def test_register_provider_case_insensitive(self):
        """Test provider registration normalizes to lowercase."""
        LLMFactory.register_provider("FAKE", FakeLLM)
        assert "fake" in LLMFactory._PROVIDERS
        assert "FAKE" not in LLMFactory._PROVIDERS
    
    def test_register_provider_invalid_class(self):
        """Test registration rejects non-BaseLLM classes."""
        class NotAnLLM:
            pass
        
        with pytest.raises(ValueError, match="must inherit from BaseLLM"):
            LLMFactory.register_provider("invalid", NotAnLLM)
    
    def test_create_success(self, tmp_path):
        """Test successful LLM creation from settings."""
        # Register test provider
        LLMFactory.register_provider("fake", FakeLLM)
        
        # Create minimal config
        config_file = tmp_path / "settings.yaml"
        config_file.write_text(create_test_config(provider="fake"))
        
        settings = load_settings(str(config_file))
        llm = LLMFactory.create(settings)
        
        assert isinstance(llm, FakeLLM)
        assert llm.settings == settings
    
    def test_create_provider_case_insensitive(self, tmp_path):
        """Test factory handles provider name case-insensitively."""
        LLMFactory.register_provider("fake", FakeLLM)
        
        config_file = tmp_path / "settings.yaml"
        config_file.write_text(create_test_config(provider="FAKE"))
        
        settings = load_settings(str(config_file))
        llm = LLMFactory.create(settings)
        
        assert isinstance(llm, FakeLLM)
    
    def test_create_unknown_provider(self, tmp_path):
        """Test factory raises clear error for unknown provider."""
        config_file = tmp_path / "settings.yaml"
        config_file.write_text(create_test_config(provider="unknown_provider"))
        
        settings = load_settings(str(config_file))
        
        with pytest.raises(ValueError) as exc_info:
            LLMFactory.create(settings)
        
        error_msg = str(exc_info.value)
        assert "unknown_provider" in error_msg
        assert "Unsupported LLM provider" in error_msg
        assert "Available providers" in error_msg
    
    def test_create_missing_provider_config(self, tmp_path):
        """Test factory raises error when provider config is missing."""
        config_file = tmp_path / "settings.yaml"
        # Create config without provider field
        config_text = create_test_config(provider="fake")
        # Remove llm.provider line only (keep vision_llm / image_generation providers)
        lines = config_text.split("\n")
        cleaned = []
        in_llm = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("llm:"):
                in_llm = True
            elif stripped and not line.startswith(" ") and not line.startswith("\t"):
                in_llm = False
            if in_llm and stripped.startswith("provider:"):
                continue
            cleaned.append(line)
        config_text = "\n".join(cleaned)
        config_file.write_text(config_text)
        
        with pytest.raises(Exception):  # Either SettingsError or ValueError
            settings = load_settings(str(config_file))
            LLMFactory.create(settings)
    
    def test_list_providers_empty(self):
        """Test listing providers when none registered."""
        assert LLMFactory.list_providers() == []
    
    def test_list_providers_sorted(self):
        """Test providers are listed in sorted order."""
        LLMFactory.register_provider("zebra", FakeLLM)
        LLMFactory.register_provider("alpha", FakeLLM)
        LLMFactory.register_provider("beta", FakeLLM)
        
        providers = LLMFactory.list_providers()
        assert providers == ["alpha", "beta", "zebra"]


class TestBaseLLM:
    """Test suite for BaseLLM validation logic."""
    
    def test_validate_messages_success(self):
        """Test validation passes for valid messages."""
        llm = FakeLLM(settings=None)
        messages = [
            Message(role="system", content="You are helpful"),
            Message(role="user", content="Hello"),
            Message(role="assistant", content="Hi there"),
        ]
        
        # Should not raise
        llm.validate_messages(messages)
    
    def test_validate_messages_empty_list(self):
        """Test validation rejects empty message list."""
        llm = FakeLLM(settings=None)
        
        with pytest.raises(ValueError, match="Messages list cannot be empty"):
            llm.validate_messages([])
    
    def test_validate_messages_invalid_role(self):
        """Test validation rejects invalid roles."""
        llm = FakeLLM(settings=None)
        messages = [Message(role="invalid_role", content="test")]
        
        with pytest.raises(ValueError, match="invalid role 'invalid_role'"):
            llm.validate_messages(messages)
    
    def test_validate_messages_empty_content(self):
        """Test validation rejects empty content."""
        llm = FakeLLM(settings=None)
        messages = [Message(role="user", content="   ")]
        
        with pytest.raises(ValueError, match="empty content"):
            llm.validate_messages(messages)
    
    def test_validate_messages_not_message_instance(self):
        """Test validation rejects non-Message objects."""
        llm = FakeLLM(settings=None)
        messages = [{"role": "user", "content": "test"}]
        
        with pytest.raises(ValueError, match="not a Message instance"):
            llm.validate_messages(messages)


class TestFakeLLMIntegration:
    """Integration tests for FakeLLM mock."""
    
    def test_chat_returns_expected_response(self):
        """Test FakeLLM chat returns proper ChatResponse."""
        llm = FakeLLM(settings=None)
        messages = [Message(role="user", content="test")]
        
        response = llm.chat(messages)
        
        assert isinstance(response, ChatResponse)
        assert response.content == "fake response"
        assert response.model == "fake-model"
        assert response.usage["total_tokens"] == 15
    
    def test_chat_validates_messages(self):
        """Test FakeLLM validates messages before processing."""
        llm = FakeLLM(settings=None)
        
        with pytest.raises(ValueError, match="Messages list cannot be empty"):
            llm.chat([])
