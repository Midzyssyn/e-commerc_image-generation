"""Smoke tests for package imports."""

import pytest


@pytest.mark.unit
class TestSmokeImports:
    """Smoke tests to verify key packages are importable."""

    def test_import_backend_app(self) -> None:
        import backend.app

        assert backend.app is not None

    def test_import_domain_settings(self) -> None:
        from backend.app.domain.shared import settings

        assert settings.load_settings is not None

    def test_import_domain_llm(self) -> None:
        from backend.app.domain.shared import llm

        assert llm is not None

    def test_import_image_generation_domain(self) -> None:
        from backend.app.domain import image_generation

        assert image_generation is not None

    def test_import_image_provider_factory(self) -> None:
        from backend.app.domain.image_generation.providers.image_provider_factory import (
            ImageProviderFactory,
        )

        assert ImageProviderFactory is not None

    def test_import_product_image_pipeline(self) -> None:
        from backend.app.domain.image_generation.product_image_pipeline import (
            run_product_image_generation,
        )

        assert callable(run_product_image_generation)

    def test_import_fastapi_app(self) -> None:
        from backend.app.main import app

        assert app.title
