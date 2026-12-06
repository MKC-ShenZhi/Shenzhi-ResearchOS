"""Single source of truth for built-in Agent tools (runtime assembly & read-only catalog)."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from agent_app.capabilities.ask_user import ask_user_tool
from agent_app.capabilities.chart_tools import chart_tool, image_search_tool
from agent_app.capabilities.fetch_url import fetch_url_tool
from agent_app.capabilities.knowledge import knowledge_tools
from agent_app.capabilities.read_paper import read_paper_tool
from agent_app.capabilities.web_search import web_search_tool
from agent_app.execution.tools import Tool
from agent_app.extensions.workspace import WORKSPACE_ROOT, Workspace, build_workspace_tools

ToolLayer = Literal['platform', 'shared']


@dataclass(frozen=True)
class RuntimeToolContext:
    fast: bool = True
    knowledge: Any = None
    workspace_root: Path | None = None
    session_id: str | None = None
    allow_shell: bool = False


@dataclass(frozen=True)
class ToolRegistration:
    source: str
    layer: ToolLayer
    conditions: tuple[str, ...]
    build_for_runtime: Callable[[RuntimeToolContext], Sequence[Tool]]
    build_for_catalog: Callable[[], Sequence[Tool]]
    condition_for_tool: Callable[[str], Sequence[str]] | None = None
    include_in_build_runtime: bool = True


def _catalog_workspace_root() -> Path:
    return WORKSPACE_ROOT if WORKSPACE_ROOT.is_dir() else Path(__file__).parent


BUILTIN_TOOL_REGISTRATIONS: tuple[ToolRegistration, ...] = (
    ToolRegistration(
        source='core',
        layer='shared',
        conditions=(),
        build_for_runtime=lambda ctx: (
            web_search_tool(),
            read_paper_tool(knowledge=ctx.knowledge),
            fetch_url_tool(),
        ),
        build_for_catalog=lambda: (
            web_search_tool(),
            read_paper_tool(),
            fetch_url_tool(),
        ),
    ),
    ToolRegistration(
        source='knowledge',
        layer='shared',
        conditions=(),
        build_for_runtime=lambda ctx: tuple(
            item for item in knowledge_tools(ctx.knowledge)
            if not ctx.fast or item.spec.name != 'citation_graph'
        ),
        build_for_catalog=lambda: knowledge_tools(),
        condition_for_tool=lambda name: ('non_fast',) if name == 'citation_graph' else (),
    ),
    ToolRegistration(
        source='core',
        layer='platform',
        conditions=('non_fast',),
        build_for_runtime=lambda _ctx: (),
        build_for_catalog=lambda: (ask_user_tool(),),
        include_in_build_runtime=False,
    ),
    ToolRegistration(
        source='workspace',
        layer='shared',
        conditions=('workspace_or_session',),
        build_for_runtime=lambda ctx: (
            (
                chart_tool(workspace_root=ctx.workspace_root, session_id=ctx.session_id),
                image_search_tool(workspace_root=ctx.workspace_root, session_id=ctx.session_id),
            )
            if ctx.workspace_root is not None
            else ()
        ),
        build_for_catalog=lambda: (
            chart_tool(workspace_root=None),
            image_search_tool(workspace_root=None),
        ),
    ),
    ToolRegistration(
        source='workspace',
        layer='platform',
        conditions=('workspace_or_session',),
        build_for_runtime=lambda ctx: (
            build_workspace_tools(Workspace(ctx.workspace_root), allow_shell=ctx.allow_shell,
                                  session_id=ctx.session_id)
            if ctx.workspace_root is not None
            else ()
        ),
        build_for_catalog=lambda: build_workspace_tools(
            Workspace(_catalog_workspace_root()),
            allow_shell=False,
        ),
    ),
)


def build_runtime_builtin_tools(ctx: RuntimeToolContext) -> list[Tool]:
    """Build all built-in tools eligible for a single Runtime execution."""
    tools: list[Tool] = []
    for reg in BUILTIN_TOOL_REGISTRATIONS:
        if reg.include_in_build_runtime:
            tools.extend(reg.build_for_runtime(ctx))
    return tools


def iter_catalog_builtin_tools() -> list[tuple[str, ToolLayer, list[str], Tool]]:
    """Inspect built-in tools without creating a session, workspace, or Runtime."""
    entries: list[tuple[str, ToolLayer, list[str], Tool]] = []
    for reg in BUILTIN_TOOL_REGISTRATIONS:
        for tool in reg.build_for_catalog():
            conditions = list(reg.conditions)
            if not conditions and reg.condition_for_tool is not None:
                conditions = list(reg.condition_for_tool(tool.spec.name))
            entries.append((reg.source, reg.layer, conditions, tool))
    return entries
