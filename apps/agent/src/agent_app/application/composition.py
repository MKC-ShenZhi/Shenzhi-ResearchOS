"""Build one Agent Runtime from Agent-owned model and skill configuration."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from agent_app.execution.runtime import PINNED_CONTEXT_RATIO, AgentRuntime
from agent_app.execution.tools import Tool, ToolPolicy
from agent_app.errors import BusinessError
from agent_app.extensions.skills import (
    SkillPolicy, SkillStore, SkillToolContext, default_store, read_skill_tool,
    sync_loaded_skill_scripts, sync_skill_scripts,
)
from agent_app.application.policies import (
    TEMPERATURE, MAX_EXECUTION_TURNS, compose_agent_system, run_deadline_s, tool_call_budget,
)
from agent_app.application.tool_registry import RuntimeToolContext, build_runtime_builtin_tools
from agent_app.capabilities.ask_user import ask_user_tool
from agent_app.extensions.workspace import (
    Workspace, ensure_session_workspace, mount_workspace, mount_workspace_into,
)
from agent_app.integrations.llm.agent_stream import OpenAICompatProvider
from agent_app.integrations.llm.resolver import load_registry
from agent_app.integrations.backend.knowledge import BackendKnowledgeClient

PROJECT_CONTEXT_FILES = ('AGENTS.md', 'CLAUDE.md')
MAX_PROJECT_CONTEXT_CHARS = 60_000
_UNSET = object()


def load_project_context(root: Path) -> str:
    sections = []
    for name in PROJECT_CONTEXT_FILES:
        target = root / name
        if not target.is_file():
            continue
        content = target.read_text(encoding='utf-8', errors='replace')[:MAX_PROJECT_CONTEXT_CHARS]
        sections.append(f'<project_instructions path="{name}">\n{content}\n</project_instructions>')
    if not sections:
        return ''
    return ('<project_context>\n\nProject-specific instructions and guidelines:\n\n'
            + '\n\n'.join(sections) + '\n</project_context>')


def assemble_capabilities(
    *,
    tools: Sequence[Tool] = (),
    skills: SkillStore | None = None,
    skill_tool_ctx: SkillToolContext | None = None,
    ask_user: bool = False,
    tool_policy: ToolPolicy | None = None,
    system_suffix: str = '',
    max_context_chars: int = 180_000,
    max_pinned_chars: int | None = None,
) -> tuple[list[Tool], ToolPolicy | None, str]:
    """Assemble skill tools, read_skill, SkillPolicy, skill listing, and ask_user at the composition root."""
    assembled_tools = list(tools)
    resolved_policy = tool_policy
    suffix = system_suffix
    pinned_budget = (max_pinned_chars if max_pinned_chars is not None
                     else int(max_context_chars * PINNED_CONTEXT_RATIO))
    if skills is not None and skills.names():
        assembled_tools.extend(skills.tools(skill_tool_ctx))
        assembled_tools.append(read_skill_tool(skills))
        if resolved_policy is None:
            resolved_policy = SkillPolicy(skills, pinned_budget)
        listing = skills.listing_prompt()
        if listing:
            suffix = f'{suffix}\n\n{listing}' if suffix else listing
    if ask_user:
        assembled_tools.append(ask_user_tool())
    return assembled_tools, resolved_policy, suffix


def assemble_runtime(
    *,
    runtime_cls: Callable[..., AgentRuntime] = AgentRuntime,
    skills: SkillStore | None = None,
    skill_tool_ctx: SkillToolContext | None = None,
    ask_user: bool = False,
    **overrides: Any,
) -> AgentRuntime:
    """Assemble capability-layer extensions onto a pure AgentRuntime kernel."""
    tools = list(overrides.pop('tools', ()))
    tool_policy = overrides.pop('tool_policy', None)
    system_suffix = overrides.pop('system_suffix', '')
    assembled_tools, resolved_policy, suffix = assemble_capabilities(
        tools=tools,
        skills=skills,
        skill_tool_ctx=skill_tool_ctx,
        ask_user=ask_user,
        tool_policy=tool_policy,
        system_suffix=system_suffix,
        max_context_chars=overrides.get('max_context_chars', 180_000),
        max_pinned_chars=overrides.get('max_pinned_chars'),
    )
    return runtime_cls(
        tools=assembled_tools,
        tool_policy=resolved_policy,
        system_suffix=suffix,
        **overrides,
    )


def default_runtime(
    *,
    skills: SkillStore | None | object = _UNSET,
    ask_user: bool = False,
    **overrides: Any,
) -> AgentRuntime:
    model = overrides.get('model')
    overrides['model'] = load_registry().resolve_model(
        model, 'agent', require_configured=False).spec.id
    overrides.setdefault('provider', OpenAICompatProvider())
    store = default_store() if skills is _UNSET else skills
    return assemble_runtime(
        runtime_cls=AgentRuntime,
        skills=store if isinstance(store, SkillStore) else None,
        ask_user=ask_user,
        **overrides,
    )


def build_runtime(*, runtime_factory: Callable[..., AgentRuntime] | None = None,
                  skills: SkillStore | None = None, mode: str = 'fast',
                  owner: str = 'system', workspace_id: str | None = None,
                  session_id: str | None = None, allow_shell: bool = False,
                  forced_skills: Sequence[str] = (),
                  **overrides: Any) -> AgentRuntime:
    """Assemble Agent-owned web evidence tools; product data adapters are injected separately."""
    forced_skills = tuple(dict.fromkeys(forced_skills))
    fast = mode == 'fast' and not forced_skills
    source_store = skills if skills is not None else default_store()
    if forced_skills:
        for name in forced_skills:
            if source_store.get(name) is None:
                raise BusinessError(20001, f'技能不存在: {name}')
        active_store = source_store.subset(forced_skills)
    else:
        active_store = SkillStore({})
    knowledge = BackendKnowledgeClient()
    root = None
    after_tool_call = None
    sections = []
    if session_id or workspace_id:
        root = (ensure_session_workspace(owner, session_id) if session_id
                else mount_workspace(workspace_id, owner).root)
        mounted_files = mount_workspace_into(root, workspace_id, owner) if workspace_id else 0
        if forced_skills:
            sync_skill_scripts(active_store, root, forced_skills)
        after_tool_call = sync_loaded_skill_scripts(active_store, root)
        project_context = load_project_context(root)
        capabilities = 'read_file / write_file / edit_file'
        if allow_shell:
            capabilities += ' / run_command'
        else:
            capabilities += '；Web 安全策略已关闭任意 shell 执行'
        sections.append(
            f'工作区已就绪（{capabilities}）。中间状态与成果都写成工作区文件，完成后交付并给出文件路径。'
            + (f'\n已挂载上传工作区的 {mounted_files} 个文件。' if workspace_id else '')
            + '\n技能脚本在装载该技能后同步到 <技能名>/scripts/（在工作区根下执行）。'
            + (f'\n\n{project_context}' if project_context else '')
        )
    tools = build_runtime_builtin_tools(RuntimeToolContext(
        fast=fast,
        knowledge=knowledge,
        workspace_root=root,
        session_id=session_id,
        allow_shell=allow_shell,
    ))
    if forced_skills:
        selected = []
        for name in forced_skills:
            skill = active_store.get(name)
            if skill is None:
                raise BusinessError(20001, f'技能不存在: {name}')
            selected.append(f'用户显式选择了技能「{name}」，本轮必须遵循：\n\n{skill.body}')
        sections.append('\n\n'.join(selected))
    extra_sections = (
        '当前是科研与实时信息 Agent。需要外部证据时使用联网搜索、网页抓取或论文全文工具；'
        '只陈述工具实际返回的来源，不虚构来源。',
        *sections,
    )
    if fast:
        extra_sections += ('''当前是「智能搜索」快速模式：目标是在 1 分钟内、控制在 2–6 次工具调用内给出准确、有引用的直接回答。
- 查论文用 paper_search（1–2 次不同角度检索）；查学者用 scholar_search（优先传纯英文名如 "Fei-Fei Li"，避免中英混拼），命中后调 scholar_detail / scholar_papers 即停；查主题用 topic_search（传简洁核心词），命中后调 topic_detail / topic_papers 即停；查基金/国自然项目用 funding_search / funding_papers，1–2 次内无结果即如实说明。
- 只有回答依赖具体数字、实验结果或方法细节时，才用 read_paper 读 1–2 篇核心论文的相关页（用 page_from/page_to 定位章节）。
- 非学术时效信息用 web_search；若返回未配置或连续失败，立即停止重试，切勿反复调用 web_search。
- 不写 report.md 等工作区文件，答案直接写在回复里。
- 回答结构：第一段直接回答问题 → 3–6 条要点（每条承重主张带 [[cite:r1]] 等引用标记）→ 代表论文（标题、年份、venue，一句话贡献）。末尾按消息输出格式单独提交 references JSON，只列正文实际引用的来源，不自行生成编号或参考文献列表。
- 来源依据当前工具结果或会话历史中已获取的真实资料，不凭记忆补充论文或数字；证据不足就直说。paper_id 等内部标识只放在来源 JSON 的 entity_id 中，不写进正文。
- 如果问题明显需要系统性综述，先给出简要回答，并在结尾建议用户切换到深度模式。''',)
    system = lambda specs: compose_agent_system(specs, extra_sections=extra_sections)
    ask_user = overrides.pop('ask_user', not fast)
    overrides.setdefault('temperature', TEMPERATURE.get(mode, TEMPERATURE['fast']))
    overrides.setdefault('deadline_s', run_deadline_s(mode))
    overrides.setdefault('max_turns', MAX_EXECUTION_TURNS)
    overrides.setdefault('max_tool_calls', tool_call_budget(mode))
    overrides.setdefault('tool_budget', tool_call_budget(mode))
    overrides.setdefault('compaction', True)
    skill_tool_ctx = SkillToolContext(
        workspace_root=root,
        session_id=session_id,
        owner=owner,
        mode=mode,
    )
    assembled_tools, tool_policy, system_suffix = assemble_capabilities(
        tools=tools,
        skills=active_store,
        skill_tool_ctx=skill_tool_ctx,
        ask_user=ask_user,
        tool_policy=overrides.pop('tool_policy', None),
        system_suffix=overrides.pop('system_suffix', ''),
        max_context_chars=overrides.get('max_context_chars', 180_000),
        max_pinned_chars=overrides.get('max_pinned_chars'),
    )
    if forced_skills:
        assembled_ids = {'tool:' + tool.spec.name for tool in assembled_tools}
        for name in forced_skills:
            skill = active_store.get(name)
            if skill is None:
                continue
            missing = [dep for dep in skill.dependencies if dep not in assembled_ids]
            if missing:
                raise BusinessError(20001, f'技能「{name}」缺少必需工具依赖: {", ".join(missing)}')
    kernel_kwargs = dict(
        system=system,
        tools=assembled_tools,
        tool_policy=tool_policy,
        system_suffix=system_suffix,
        after_tool_call=after_tool_call,
        **overrides,
    )
    if runtime_factory is None or runtime_factory is default_runtime:
        return default_runtime(skills=None, ask_user=False, **kernel_kwargs)
    return runtime_factory(**kernel_kwargs)
