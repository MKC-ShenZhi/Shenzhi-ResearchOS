"""Read-only projections of the Agent API process configuration."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from agent_contracts.canonical import digest, request_digest_v1
from agent_contracts.management import Document, Evidence, Model, Provider, Resource, Skill, States, Tool

from agent_app.capabilities.ask_user import ask_user_tool
from agent_app.capabilities.chart_tools import chart_tool, image_search_tool
from agent_app.capabilities.fetch_url import fetch_url_tool
from agent_app.capabilities.knowledge import knowledge_tools
from agent_app.capabilities.read_paper import read_paper_tool
from agent_app.capabilities.web_search import web_search_tool
from agent_app.control.metering import GateDenied, now_utc
from agent_app.errors import BusinessError
from agent_app.execution.metering import controlled_resource_digest, model_identity, tool_identity
from agent_app.extensions.skills import (
    _parse_frontmatter,
    default_store,
    inspect_skill_tool_specs,
    read_skill_tool,
)
from agent_app.extensions.workspace import WORKSPACE_ROOT, Workspace, build_workspace_tools
from agent_app.integrations.llm.registry import ResolvedModel
from agent_app.integrations.llm.resolver import load_registry


def observed(state, source, *, config_revision=None):
    return Evidence(state=state, source=source, observed_at=now_utc(), config_revision=config_revision)


def llm_catalog():
    registry = load_registry()
    revision = os.getenv('AGENT_MODEL_ROUTE_REVISION', '').strip()[:255] or None
    defaults = {}
    for purpose in ('chat', 'agent'):
        try:
            defaults[purpose] = registry.default_model(purpose).id
        except BusinessError:
            continue
    providers = {}
    for provider_id, provider in registry.providers.items():
        url = urlsplit(provider.spec.base_url)
        # Leave out endpoint paths, queries and credentials.
        host = url.hostname
        origin = f'{url.scheme}://{host}' + (f':{url.port}' if url.port else '') if host else None
        providers[provider_id] = Provider(
            provider_id=provider_id, protocol=provider.spec.protocol, base_url=origin,
            credential_present=bool(provider.key.get_secret_value()), enabled=provider.spec.enabled,
            model_ids=sorted(m.id for m in registry.models.values() if m.provider_id == provider_id),
            states=States(registered=observed('yes', 'api_registry'),
                          loaded=observed('yes', 'api_registry'),
                          configured=observed('yes' if provider.configured else 'no', 'api_registry')),
        )
    models = {}
    for model_id, spec in registry.models.items():
        version = None
        try:
            definition = ResolvedModel(spec, registry.providers[spec.provider_id])
            version = digest(model_identity(definition).model_dump(mode='json'))
        except BusinessError:
            pass
        configured = registry.providers[spec.provider_id].configured and spec.enabled
        models[model_id] = Model(
            model_id=model_id, provider_id=spec.provider_id, upstream_model_id=spec.upstream_model,
            label=spec.label, brand=spec.brand, description=spec.description,
            request_params=spec.request_params, capabilities=spec.capabilities.model_dump(),
            default_purposes=[purpose for purpose, default in defaults.items() if default == model_id],
            enabled=spec.enabled, config_revision=revision, capability_version=version,
            states=States(registered=observed('yes', 'api_registry', config_revision=revision),
                          loaded=observed('yes', 'api_registry', config_revision=revision),
                          configured=observed('yes' if configured else 'no', 'api_registry', config_revision=revision)),
        )
    return providers, models


def _skill_frontmatter(skill):
    try:
        integrity = 'yes' if controlled_resource_digest(skill.root) == skill.resource_content_digest else 'no'
        if integrity != 'yes':
            return integrity, None
        metadata, _ = _parse_frontmatter(skill.path.read_text(encoding='utf-8'))
        return integrity, metadata if isinstance(metadata, dict) else None
    except (OSError, ValueError):
        return 'no', None


def _extract_dependencies(metadata):
    if not isinstance(metadata, dict) or 'dependencies' not in metadata or metadata['dependencies'] is None:
        return None, None
    raw = metadata['dependencies']
    if isinstance(raw, list) and all(isinstance(item, str) and item.strip() for item in raw):
        return [item.strip() for item in raw], None
    return None, 'dependencies 格式无效：必须为非空字符串列表（如 tool:paper_search）'


def _registered_tools(store):
    # Factories define ToolSpecs without running tools or creating a Runtime.
    # Inspect the existing factory without creating a session or workspace.
    # The fallback is only captured by closures; tools are never executed here.
    factory_root = WORKSPACE_ROOT if WORKSPACE_ROOT.is_dir() else Path(__file__).parent
    groups = [
        ('core', 'shared', [], [web_search_tool(), read_paper_tool(), fetch_url_tool()]),
        ('knowledge', 'shared', [], knowledge_tools()),
        ('core', 'platform', ['non_fast'], [ask_user_tool()]),
        ('workspace', 'shared', ['non_fast', 'workspace_or_session'],
         [chart_tool(workspace_root=None), image_search_tool(workspace_root=None)]),
        ('workspace', 'platform', ['workspace_or_session'],
         build_workspace_tools(Workspace(factory_root), allow_shell=False)),
    ]
    if store.names():
        groups.append(('skill', 'platform', ['nonempty_skill_store'], [read_skill_tool(store)]))
    tools = {}
    for source, layer, conditions, specs in groups:
        for tool in specs:
            spec = tool.spec
            tool_id = 'tool:' + spec.name
            required = conditions or (['non_fast'] if spec.name == 'citation_graph' else [])
            try:
                version = digest(tool_identity(tool).model_dump(mode='json'))
            except BusinessError:
                version = None
            tools[tool_id] = Tool(
                tool_id=tool_id, name=spec.name, description=spec.description, source=source,
                layer=layer, owner_skill=None, used_by_skills=[],
                parameters_schema=spec.parameters, schema_digest=request_digest_v1(spec.parameters),
                capability_version=version, conditions=required,
                registration='conditional' if required else 'base',
                states=States(registered=observed('yes', 'api_tool_factory')),
            )
    owned_by_skill: dict[str, list[str]] = {}
    inspection_by_skill: dict[str, str] = {}
    for skill_name in store.names():
        skill = store.get(skill_name)
        if skill is None:
            continue
        static_specs, status = inspect_skill_tool_specs(skill)
        inspection_by_skill[skill_name] = status
        owned: list[str] = []
        for tool_name, description in static_specs:
            tool_id = 'tool:' + tool_name
            owned.append(tool_id)
            if tool_id not in tools:
                tools[tool_id] = Tool(
                    tool_id=tool_id, name=tool_name, description=description,
                    source='skill:' + skill_name, layer='skill_local', owner_skill=skill_name,
                    used_by_skills=[], parameters_schema=None, schema_digest=None,
                    capability_version=None, conditions=['skill:' + skill_name],
                    registration='conditional',
                    states=States(registered=observed('yes', 'api_skill_tool_static')),
                )
        if owned:
            owned_by_skill[skill_name] = sorted(owned)
    return tools, owned_by_skill, inspection_by_skill


def tool_catalog():
    store = default_store()
    tools, _, _ = _registered_tools(store)
    used_by: dict[str, set[str]] = {}
    for skill_name in store.names():
        skill = store.get(skill_name)
        if skill is None:
            continue
        _, metadata = _skill_frontmatter(skill)
        deps, _ = _extract_dependencies(metadata)
        for dep in deps or ():
            if dep in tools:
                used_by.setdefault(dep, set()).add(skill_name)
    for tool_id, entry in tools.items():
        if tool_id in used_by:
            entry.used_by_skills = sorted(used_by[tool_id])
    return tools


def skill_catalog():
    store = default_store()
    tools, owned_by_skill, inspection_by_skill = _registered_tools(store)
    registered_ids = set(tools)
    return {
        name: skill_summary(
            store.get(name),
            registered_tool_ids=registered_ids,
            owned_tools=owned_by_skill.get(name, []),
            tool_inspection_status=inspection_by_skill.get(name, 'not_applicable'),
        )
        for name in store.names()
    }


def skill_summary(skill, *, registered_tool_ids=None, owned_tools=None, tool_inspection_status=None):
    resources = []
    integrity, metadata = _skill_frontmatter(skill)
    if integrity == 'yes':
        try:
            for folder, kind in [('references', 'reference'), ('scripts', 'script')]:
                for path in sorted((skill.root / folder).rglob('*')):
                    if path.is_file() and len(resources) < 100:
                        resources.append(Resource(name=path.relative_to(skill.root).as_posix(),
                                                  kind=kind, size=path.stat().st_size))
        except (OSError, ValueError):
            integrity = 'no'
            metadata = None
    dependencies, dependency_error = _extract_dependencies(metadata)
    if owned_tools is not None and tool_inspection_status is not None:
        owned = sorted(owned_tools)
        inspection_status = tool_inspection_status
    else:
        static_specs, inspection_status = inspect_skill_tool_specs(skill)
        owned = sorted('tool:' + name for name, _ in static_specs)
    missing_dependencies: list[str] = []
    if integrity != 'yes':
        dependency_healthy = 'unknown'
        dependency_error = None
    elif dependency_error is not None:
        dependency_healthy = 'no'
    elif not dependencies:
        dependency_healthy = 'not_applicable'
    else:
        known = registered_tool_ids if registered_tool_ids is not None else set(_registered_tools(default_store())[0])
        missing_dependencies = [dep for dep in dependencies if dep not in known]
        dependency_healthy = 'no' if missing_dependencies else 'yes'
    return Skill(
        name=skill.name, description=skill.description[:1024],
        source='builtin' if skill.executable else 'vendor',
        configuration_source='skill_store',
        resource_digest=skill.resource_content_digest, integrity=integrity,
        discovered='yes', activated='unknown', executable='yes' if skill.executable else 'no',
        dependency_healthy=dependency_healthy, resources=resources,
        metadata={key: metadata[key] for key in ('name', 'description', 'references', 'scripts', 'dependencies')
                  if key in metadata} if isinstance(metadata, dict) else None,
        dependencies=dependencies,
        owned_tools=owned,
        missing_dependencies=missing_dependencies,
        dependency_error=dependency_error,
        tool_inspection_status=inspection_status,
        states=States(registered=observed('yes', 'api_skill_store'), loaded=observed('yes', 'api_skill_store')),
    )


def skill_document(name, expected_digest):
    skill = default_store().get(name)
    if not skill:
        raise GateDenied('RESOURCE_NOT_FOUND', 404)
    if skill.resource_content_digest != expected_digest:
        raise GateDenied('RESOURCE_REVISION_CHANGED', 409)
    path = skill.root / 'SKILL.md'
    try:
        if path.is_symlink() or path.resolve().parent != skill.root.resolve():
            raise GateDenied('RESOURCE_NOT_AVAILABLE', 404)
        with path.open('rb') as file:
            body = file.read(65_537)
        if len(body) > 65_536:
            raise GateDenied('RESOURCE_TOO_LARGE', 422)
        if controlled_resource_digest(skill.root) != expected_digest or path.is_symlink():
            raise GateDenied('RESOURCE_REVISION_CHANGED', 409)
        with path.open('rb') as file:
            if file.read(65_537) != body:
                raise GateDenied('RESOURCE_REVISION_CHANGED', 409)
        content = body.decode('utf-8')
    except (OSError, ValueError):
        raise GateDenied('RESOURCE_NOT_AVAILABLE', 404) from None
    # Displayed as literal text by Admin, never interpreted as HTML or links.
    return Document(name=name, resource_digest=expected_digest, render_safe_markdown=content)
