"""Unit tests for constrained scene enrichment (PromptAgent multi-panel locks)."""

from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock, patch

from backend.app.domain.shared.settings import resolve_path
from backend.app.domain.shared.llm.base_llm import ChatResponse
from backend.app.domain.image_generation.dto import (
    CreativePlanningResult,
    ImagePlanItem,
    LayoutReferenceResult,
    ProductAnalysis,
    ProductImageRequest,
    StyleProfile,
)
from backend.app.domain.image_generation.prompt.prompt_agent import PROMPT_PATH, PromptAgent
from backend.app.domain.image_generation.workflow import _plan_driven_layout_and_prompt


LONG_PROMPT = " ".join(["word"] * 120)

_MULTI_SCENE_PLAN = """【主体位置】
产品约占各面板高度30%。

【产品展示角度】
场景1：玄关正面；场景2：客厅侧面；场景3：厨房俯拍；场景4：浴室略俯。

【背景元素】
场景1：木质边桌与干薰衣草；场景2：咖啡桌与书；场景3：大理石台面；场景4：白色台面。

【氛围】
场景1：左侧暖光；场景2：顶部中性光；场景3：顶部中性光；场景4：左侧中性光。

【人物】
场景1：女性侧身放置；场景2：男性背影调整；场景3：手部点燃；场景4：手部放置。
"""


class TestPromptAgentConstrainedEnrichment(unittest.TestCase):
    def test_prompt_template_contains_enrichment_and_layout_locks(self) -> None:
        text = resolve_path(PROMPT_PATH).read_text(encoding="utf-8")
        self.assertIn("Layout lock", text)
        self.assertIn("Narrative lock", text)
        self.assertIn("Enrichment allowed", text)
        self.assertIn("不得发明坐标", text)
        self.assertIn("panel_content_locked", text)
        self.assertIn("同场景加密度", text)

    def test_run_context_locks_multi_panel_when_markers_present(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "title": "标题",
                    "subtitle": "副标题",
                    "prompt": f"CRITICAL PRODUCT FIDELITY: lock.\n\n{LONG_PROMPT}",
                }
            ),
            model="test",
        )
        agent = PromptAgent(settings=MagicMock(), llm=mock_llm)
        agent.run(
            ProductAnalysis(category="c", material="m", benefit="b"),
            image_type="usage_scenario",
            plan_description=_MULTI_SCENE_PLAN,
            photo_panel_count=4,
            panel_content_locked=True,
        )
        user_message = mock_llm.chat.call_args[0][0][1].content
        self.assertIn("Layout lock", user_message)
        self.assertIn("Enrichment allowed", user_message)
        # JSON context payload
        self.assertIn('"photo_panel_count": 4', user_message)
        self.assertIn('"panel_content_locked": true', user_message)

    def test_run_does_not_lock_when_panel_count_below_two(self) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(
            content=json.dumps(
                {
                    "title": "标题",
                    "subtitle": "副标题",
                    "prompt": f"CRITICAL PRODUCT FIDELITY: lock.\n\n{LONG_PROMPT}",
                }
            ),
            model="test",
        )
        agent = PromptAgent(settings=MagicMock(), llm=mock_llm)
        agent.run(
            ProductAnalysis(category="c", material="m", benefit="b"),
            image_type="white_bg",
            plan_description="【主体位置】居中产品",
            photo_panel_count=1,
            panel_content_locked=True,  # ignored when count < 2
        )
        user_message = mock_llm.chat.call_args[0][0][1].content
        self.assertIn('"photo_panel_count": 1', user_message)
        self.assertIn('"panel_content_locked": false', user_message)


class TestWorkflowPassesPanelLockMeta(unittest.TestCase):
    def test_plan_driven_prompt_passes_panel_content_locked(self) -> None:
        mock_llm = MagicMock()
        mock_agent = MagicMock()
        mock_agent.run.return_value = MagicMock(prompt="ok", title="t", subtitle="s")
        planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(category="c", material="m", benefit="b"),
            personas=[],
            scenes=[],
            image_plan=[],
            layout_reference_by_type={
                "usage_scenario": LayoutReferenceResult(
                    layout_reference_brief_zh="四面板",
                    photo_panel_count=4,
                    source_asset_ids=["asset_a"],
                ),
            },
        )
        request = ProductImageRequest(
            product_name="Candle",
            selected_layout_assets_by_type={"usage_scenario": "asset_a"},
        )
        plan_item = ImagePlanItem(
            image_type="usage_scenario",
            description=_MULTI_SCENE_PLAN,
            persona="gift buyer",
            scene="home",
        )
        with patch(
            "backend.app.domain.image_generation.workflow._layout_en_block_for_slot",
            return_value="LAYOUT REQUIREMENTS\nCOORDINATE GRID",
        ), patch(
            "backend.app.domain.image_generation.workflow.resolve_generation_ref_paths",
            return_value=([], "detail"),
        ), patch(
            "backend.app.domain.image_generation.workflow._resolve_slot_copy_context",
            return_value=("", {}, [], ""),
        ), patch(
            "backend.app.domain.image_generation.workflow._resolve_forbidden_elements",
            return_value="",
        ):
            _plan_driven_layout_and_prompt(
                request=request,
                planning_result=planning,
                style_profile=StyleProfile(),
                plan_item=plan_item,
                prompt_agent=mock_agent,
            )
        kwargs = mock_agent.run.call_args.kwargs
        self.assertEqual(kwargs["photo_panel_count"], 4)
        self.assertTrue(kwargs["panel_content_locked"])


if __name__ == "__main__":
    unittest.main()
