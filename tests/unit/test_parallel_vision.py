"""Unit tests for parallel_vision helper."""

from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.generation.image_loader import ResolvedImage
from backend.app.domain.image_generation.planning.parallel_vision import (
    analyze_images_parallel,
    clamp_vlm_concurrency,
    configure_vlm_concurrency,
    first_vlm_failure_detail,
)


def _resolved(index: int) -> ResolvedImage:
    return ResolvedImage(data=f"img-{index}".encode(), mime_type="image/png", source=f"/tmp/{index}.png")


@pytest.fixture(autouse=True)
def reset_vlm_semaphore() -> None:
    configure_vlm_concurrency(3)
    yield
    configure_vlm_concurrency(3)


class TestClampVlmConcurrency:
    def test_clamps_to_range(self) -> None:
        assert clamp_vlm_concurrency(0) == 1
        assert clamp_vlm_concurrency(3) == 3
        assert clamp_vlm_concurrency(99) == 10


class TestFirstVlmFailureDetail:
    def test_prefers_first_non_empty_error(self) -> None:
        assert first_vlm_failure_detail([None, "boom", "other"]) == "boom"

    def test_empty_content_fallback(self) -> None:
        assert first_vlm_failure_detail([None, None]) == "模型返回空内容"


class TestAnalyzeImagesParallel:
    def test_empty_returns_empty_lists(self) -> None:
        vision_llm = MagicMock()
        assert analyze_images_parallel(vision_llm, [], "prompt") == ([], [])
        vision_llm.chat_with_image.assert_not_called()

    def test_single_image_no_thread_pool(self) -> None:
        vision_llm = MagicMock()
        vision_llm.chat_with_image.return_value = ChatResponse(content="note-0", model="vlm")

        with patch("backend.app.domain.image_generation.planning.parallel_vision.ThreadPoolExecutor") as pool_cls:
            notes, errors = analyze_images_parallel(
                vision_llm, [_resolved(0)], "prompt", max_concurrency=3
            )

        pool_cls.assert_not_called()
        assert notes == ["note-0"]
        assert errors == [None]
        vision_llm.chat_with_image.assert_called_once()

    def test_cap_one_serial_for_multiple_images(self) -> None:
        vision_llm = MagicMock()
        vision_llm.chat_with_image.side_effect = [
            ChatResponse(content="a", model="vlm"),
            ChatResponse(content="b", model="vlm"),
        ]

        with patch("backend.app.domain.image_generation.planning.parallel_vision.ThreadPoolExecutor") as pool_cls:
            notes, errors = analyze_images_parallel(
                vision_llm,
                [_resolved(0), _resolved(1)],
                "prompt",
                max_concurrency=1,
            )

        pool_cls.assert_not_called()
        assert notes == ["a", "b"]
        assert errors == [None, None]
        assert vision_llm.chat_with_image.call_count == 2

    def test_preserves_order_with_parallel_calls(self) -> None:
        vision_llm = MagicMock()
        lock = threading.Lock()
        in_flight = {"count": 0, "peak": 0}

        def _slow_chat(**kwargs) -> ChatResponse:
            data = kwargs["image"].data.decode()
            index = int(data.split("-")[1])
            with lock:
                in_flight["count"] += 1
                in_flight["peak"] = max(in_flight["peak"], in_flight["count"])
            time.sleep(0.05 * (5 - index))
            with lock:
                in_flight["count"] -= 1
            return ChatResponse(content=f"note-{index}", model="vlm")

        vision_llm.chat_with_image.side_effect = _slow_chat
        images = [_resolved(i) for i in range(5)]

        notes, errors = analyze_images_parallel(vision_llm, images, "prompt", max_concurrency=3)

        assert notes == [f"note-{i}" for i in range(5)]
        assert errors == [None] * 5
        assert in_flight["peak"] <= 3
        assert vision_llm.chat_with_image.call_count == 5

    def test_partial_failure_returns_none_slots_and_error(self) -> None:
        vision_llm = MagicMock()

        def _maybe_fail(**kwargs) -> ChatResponse:
            data = kwargs["image"].data.decode()
            if data.endswith("1"):
                raise RuntimeError("boom")
            return ChatResponse(content=data, model="vlm")

        vision_llm.chat_with_image.side_effect = _maybe_fail
        notes, errors = analyze_images_parallel(
            vision_llm,
            [_resolved(0), _resolved(1), _resolved(2)],
            "prompt",
            max_concurrency=3,
        )

        assert notes[0] == "img-0"
        assert notes[1] is None
        assert notes[2] == "img-2"
        assert errors[0] is None
        assert errors[1] == "boom"
        assert errors[2] is None

    def test_empty_content_returns_none_without_error(self) -> None:
        vision_llm = MagicMock()
        vision_llm.chat_with_image.return_value = ChatResponse(content="  ", model="vlm")

        notes, errors = analyze_images_parallel(
            vision_llm, [_resolved(0)], "prompt", max_concurrency=1
        )

        assert notes == [None]
        assert errors == [None]
        assert first_vlm_failure_detail(errors) == "模型返回空内容"

    def test_on_image_done_callback(self) -> None:
        vision_llm = MagicMock()
        vision_llm.chat_with_image.return_value = ChatResponse(content="ok", model="vlm")
        seen: list[tuple[int, int]] = []

        analyze_images_parallel(
            vision_llm,
            [_resolved(0), _resolved(1)],
            "prompt",
            max_concurrency=2,
            on_image_done=lambda done, total: seen.append((done, total)),
        )

        assert seen == [(1, 2), (2, 2)]
