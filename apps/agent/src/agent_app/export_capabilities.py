"""Export current product identities offline; never invoke models or tools.

Run on the exact deployed Worker build with its environment and credentials.
The output contains identities/digests only, never credentials or endpoints.
"""
import argparse
import json
import uuid
from pathlib import Path

from agent_contracts.canonical import digest
from agent_app.application.composition import build_runtime
from agent_app.execution.metering import model_identity, tool_identity, skill_identity, implementation_digest
from agent_app.extensions.skills import SkillStore, SkillToolContext, default_store, read_skill_tool
from agent_app.extensions.workspace import cleanup_session_workspace, ensure_session_workspace
from agent_app.integrations.llm.resolver import load_registry


def export(store: SkillStore | None = None):
    registry = load_registry()
    identities = [model_identity(registry.resolve_model(model['value'], 'agent'))
                  for model in registry.public_models('agent') if model['enabled']]
    if not identities:
        raise ValueError('No configured public Agent models; cannot create an approved snapshot')
    # Same assembly as the product Worker, with shell disabled. The empty export
    # workspace contains no user data. Runtime construction sends no requests.
    resolved_store = store if store is not None else default_store()
    export_owner = 'system:policy-export'
    export_session_id = 'export-' + uuid.uuid4().hex
    try:
        runtime = build_runtime(owner=export_owner, session_id=export_session_id,
                                skills=resolved_store, mode='deep', allow_shell=False)
        tools_by_id = {tool.spec.name: tool for tool in runtime.registry.tools.values()}
        if resolved_store.names() and 'read_skill' not in tools_by_id:
            tools_by_id['read_skill'] = read_skill_tool(resolved_store)
        export_ctx = SkillToolContext(
            workspace_root=ensure_session_workspace(export_owner, export_session_id),
            session_id=export_session_id,
            owner=export_owner,
            mode='deep',
        )
        by_skill = resolved_store.tools_by_skill(export_ctx)
    finally:
        cleanup_session_workspace(export_owner, export_session_id)
    for skill_name, skill_tools in by_skill.items():
        for tool in skill_tools:
            if tool.spec.name in tools_by_id:
                raise ValueError(f'工具名冲突: tool:{tool.spec.name}（来自 skill:{skill_name}）与已注册工具重复，禁止导出')
            tools_by_id[tool.spec.name] = tool
    identities.extend(tool_identity(tool) for tool in tools_by_id.values())
    skill_metadata: dict[str, dict[str, list[str]]] = {}
    for name in resolved_store.names():
        skill = resolved_store.get(name)
        if skill and not skill.disable_model_invocation:
            identities.append(skill_identity(skill))
            skill_metadata[skill_identity(skill).capability_id] = {
                'owned_tools': [f'tool:{tool.spec.name}' for tool in by_skill.get(name, [])],
                'dependencies': list(skill.dependencies),
                'optional_dependencies': list(skill.optional_dependencies),
            }
    if any(identity.capability_id == 'tool:run_command' for identity in identities):
        raise ValueError('Shell cannot be exported for Free users')
    return {'implementation_build_digest': implementation_digest(),
            'skill_metadata': skill_metadata,
            'capabilities': [dict(identity=identity.model_dump(mode='json'),
                                   version=digest(identity.model_dump(mode='json'))) for identity in identities]}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(export(), ensure_ascii=False, indent=2), encoding='utf-8')
