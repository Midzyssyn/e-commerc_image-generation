"""Parallel VLM analysis for reference images with a process-wide concurrency cap."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, List, Optional, Sequence, Tuple

from backend.app.domain.shared.llm.base_vision_llm import BaseVisionLLM, ImageInput
from backend.app.domain.image_generation.generation.image_loader import ResolvedImage

logger = logging.getLogger(__name__)

DEFAULT_VLM_MAX_CONCURRENCY = 3
_VLM_SEMAPHORE: Optional[threading.Semaphore] = None
_VLM_SEMAPHORE_CAP = DEFAULT_VLM_MAX_CONCURRENCY

VlmAnalysisResult = Tuple[List[Optional[str]], List[Optional[str]]]


def clamp_vlm_concurrency(value: int) -> int:
    return max(1, min(int(value), 10))


def configure_vlm_concurrency(cap: int) -> None:
    """Initialize or replace the process-wide VLM concurrency semaphore."""
    global _VLM_SEMAPHORE, _VLM_SEMAPHORE_CAP
    clamped = clamp_vlm_concurrency(cap)
    _VLM_SEMAPHORE_CAP = clamped
    _VLM_SEMAPHORE = threading.Semaphore(clamped)


def _get_vlm_semaphore() -> threading.Semaphore:
    global _VLM_SEMAPHORE
    if _VLM_SEMAPHORE is None:
        configure_vlm_concurrency(_VLM_SEMAPHORE_CAP)
    assert _VLM_SEMAPHORE is not None
    return _VLM_SEMAPHORE


def _analyze_single_image(
    vision_llm: BaseVisionLLM,
    resolved: ResolvedImage,
    prompt: str,
    index: int,
) -> tuple[int, Optional[str], Optional[str]]:
    semaphore = _get_vlm_semaphore()
    semaphore.acquire()
    try:
        response = vision_llm.chat_with_image(
            text=prompt,
            image=ImageInput(data=resolved.data, mime_type=resolved.mime_type),
        )
        note = (response.content or "").strip()
        if note:
            return index, note, None
        return index, None, None
    except Exception as exc:
        logger.warning("VLM analysis failed for image %d: %s", index + 1, exc)
        return index, None, str(exc)
    finally:
        semaphore.release()


def first_vlm_failure_detail(errors: Sequence[Optional[str]]) -> str:
    """Pick the first non-empty error, or a fallback for empty model content."""
    for err in errors:
        if err:
            return err
    return "模型返回空内容"


def analyze_images_parallel(
    vision_llm: BaseVisionLLM,
    images: Sequence[ResolvedImage],
    prompt: str,
    *,
    max_concurrency: int = DEFAULT_VLM_MAX_CONCURRENCY,
    on_image_done: Optional[Callable[[int, int], None]] = None,
) -> VlmAnalysisResult:
    """Run VLM on each image; return (notes, errors) in input order (None = failed/ok)."""
    if not images:
        return [], []

    cap = clamp_vlm_concurrency(max_concurrency)
    configure_vlm_concurrency(cap)
    total = len(images)

    if total == 1:
        _, note, error = _analyze_single_image(vision_llm, images[0], prompt, 0)
        if on_image_done:
            on_image_done(1, total)
        return [note], [error]

    if cap <= 1:
        notes: List[Optional[str]] = []
        errors: List[Optional[str]] = []
        for index, resolved in enumerate(images):
            _, note, error = _analyze_single_image(vision_llm, resolved, prompt, index)
            notes.append(note)
            errors.append(error)
            if on_image_done:
                on_image_done(index + 1, total)
        return notes, errors

    notes = [None] * total
    errors = [None] * total
    workers = min(cap, total)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_analyze_single_image, vision_llm, resolved, prompt, index): index
            for index, resolved in enumerate(images)
        }
        completed = 0
        for future in as_completed(futures):
            index, note, error = future.result()
            notes[index] = note
            errors[index] = error
            completed += 1
            if on_image_done:
                on_image_done(completed, total)

    return notes, errors
