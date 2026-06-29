"""
MCP Server Tools.

This package contains the MCP tool definitions exposed to clients.
"""

from src.mcp_server.tools.query_knowledge_hub import (
    TOOL_NAME as QUERY_KNOWLEDGE_HUB_NAME,
    TOOL_DESCRIPTION as QUERY_KNOWLEDGE_HUB_DESCRIPTION,
    TOOL_INPUT_SCHEMA as QUERY_KNOWLEDGE_HUB_SCHEMA,
    QueryKnowledgeHubTool,
    query_knowledge_hub_handler,
    register_tool as register_query_knowledge_hub,
)
from src.mcp_server.tools.listing_optimizer import (
    TOOL_NAME as LISTING_OPTIMIZER_NAME,
    TOOL_DESCRIPTION as LISTING_OPTIMIZER_DESCRIPTION,
    TOOL_INPUT_SCHEMA as LISTING_OPTIMIZER_SCHEMA,
    ListingOptimizerTool,
    listing_optimizer_handler,
    register_tool as register_listing_optimizer,
)
from src.mcp_server.tools.copy_analysis import (
    TOOL_NAME as COPY_ANALYSIS_NAME,
    TOOL_DESCRIPTION as COPY_ANALYSIS_DESCRIPTION,
    TOOL_INPUT_SCHEMA as COPY_ANALYSIS_SCHEMA,
    CopyAnalysisTool,
    register_tool as register_copy_analysis,
)

__all__ = [
    "QUERY_KNOWLEDGE_HUB_NAME",
    "QUERY_KNOWLEDGE_HUB_DESCRIPTION",
    "QUERY_KNOWLEDGE_HUB_SCHEMA",
    "QueryKnowledgeHubTool",
    "query_knowledge_hub_handler",
    "register_query_knowledge_hub",
    "LISTING_OPTIMIZER_NAME",
    "LISTING_OPTIMIZER_DESCRIPTION",
    "LISTING_OPTIMIZER_SCHEMA",
    "ListingOptimizerTool",
    "listing_optimizer_handler",
    "register_listing_optimizer",
    "COPY_ANALYSIS_NAME",
    "COPY_ANALYSIS_DESCRIPTION",
    "COPY_ANALYSIS_SCHEMA",
    "CopyAnalysisTool",
    "register_copy_analysis",
]
