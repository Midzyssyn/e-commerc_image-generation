"""Parallel VLM analysis for reference images with a process-wide concurrency cap."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, List, Optional, Sequence

from src.libs.llm.base_vision_llm import BaseVisionLLM, ImageInput
from src.listing.image_generation.image_loader import ResolvedImage

logger = logging.getLogger(__name__)

DEFAULT_VLM_MAX_CONCURRENCY = 3
_VLM_SEMAPHORE: Optional[threading.Semaphore] = None
_VLM_SEMAPHORE_CAP = DEFAULT_VLM_MAX_CONCURRENCY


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
) -> tuple[int, Optional[str]]:
    semaphore = _get_vlm_semaphore()
    semaphore.acquire()
    try:
        response = vision_llm.chat_with_image(
            text=prompt,
            image=ImageInput(data=resolved.data, mime_type=resolved.mime_type),
        )
        note = (response.content or "").strip()
        return index, note or None
    except Exception as exc:
        logger.warning("VLM analysis failed for image %d: %s", index + 1, exc)
        return index, None
    finally:
        semaphore.release()


def analyze_images_parallel(
    vision_llm: BaseVisionLLM,
    images: Sequence[ResolvedImage],
    prompt: str,
    *,
    max_concurrency: int = DEFAULT_VLM_MAX_CONCURRENCY,
    on_image_done: Optional[Callable[[int, int], None]] = None,
) -> List[Optional[str]]:
    """Run VLM on each image; return notes in input order (None = failed)."""
    if not images:
        return []

    cap = clamp_vlm_concurrency(max_concurrency)
    configure_vlm_concurrency(cap)
    total = len(images)

    if total == 1:
        _, note = _analyze_single_image(vision_llm, images[0], prompt, 0)
        if on_image_done:
            on_image_done(1, total)
        return [note]

    if cap <= 1:
        results: List[Optional[str]] = []
        for index, resolved in enumerate(images):
            _, note = _analyze_single_image(vision_llm, resolved, prompt, index)
            results.append(note)
            if on_image_done:
                on_image_done(index + 1, total)
        return results

    results = [None] * total
    workers = min(cap, total)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_analyze_single_image, vision_llm, resolved, prompt, index): index
            for index, resolved in enumerate(images)
        }
        completed = 0
        for future in as_completed(futures):
            index, note = future.result()
            results[index] = note
            completed += 1
            if on_image_done:
                on_image_done(completed, total)

    return results
