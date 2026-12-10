"""Read-only projections of the Agent API process configuration."""
import os
from urllib.parse import urlsplit

from agent_contracts.canonical import digest, request_digest_v1
from agent_contracts.management import Document, Evidence, Model, Provider, Resource, Skill, States, Tool

from agent_app.application.tool_registry import iter_catalog_builtin_tools
from agent_app.control.metering import GateDenied, now_utc
from agent_app.errors import BusinessError
from agent_app.execution.metering import controlled_resource_digest, model_identity, skill_identity, tool_identity
from agent_app.extensions.skills import (
    _parse_frontmatter,
    default_store,
    inspect_skill_tool_specs,
    read_skill_tool,
)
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


def _extract_dep_list(metadata, key: str = 'dependencies'):
    if not isinstance(metadata, dict) or key not in metadata or metadata[key] is None:
        return None, None
    raw = metadata[key]
    if isinstance(raw, list) and all(isinstance(item, str) and item.strip() for item in raw):
        return [item.strip() for item in raw], None
    return None, f'{key} 格式无效：必须为非空字符串列表（如 tool:paper_search）'


def _registered_tools(store):
    # Factories define ToolSpecs without running tools or creating a Runtime.
    # Inspect the existing factory without creating a session or workspace.
    entries = list(iter_catalog_builtin_tools())
    if store.names():
        entries.append(('skill', 'platform', ['nonempty_skill_store'], read_skill_tool(store)))
    tools = {}
    for source, layer, required, tool in entries:
        spec = tool.spec
        tool_id = 'tool:' + spec.name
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
    tool_owners: dict[str, str] = {tool_id: 'builtin' for tool_id in tools}
    owned_by_skill: dict[str, list[str]] = {}
    inspection_by_skill: dict[str, str] = {}
    conflict_errors: dict[str, str] = {}
    for skill_name in store.names():
        skill = store.get(skill_name)
        if skill is None:
            continue
        if not skill.executable:
            inspection_by_skill[skill_name] = 'not_applicable'
            continue
        static_specs, status = inspect_skill_tool_specs(skill)
        inspection_by_skill[skill_name] = status
        owned: list[str] = []
        conflicts: list[str] = []
        for tool_name, description in static_specs:
            tool_id = 'tool:' + tool_name
            if tool_id in tool_owners:
                conflicts.append(f'{tool_id}（与 {tool_owners[tool_id]} 冲突）')
                continue
            tool_owners[tool_id] = 'skill:' + skill_name
            owned.append(tool_id)
            tools[tool_id] = Tool(
                tool_id=tool_id, name=tool_name, description=description,
                source='skill:' + skill_name, layer='skill_local', owner_skill=skill_name,
                used_by_skills=[], parameters_schema=None, schema_digest=None,
                capability_version=None, conditions=['skill:' + skill_name],
                registration='conditional',
                states=States(registered=observed('yes', 'api_skill_tool_static')),
            )
        if conflicts:
            inspection_by_skill[skill_name] = 'failed'
            conflict_errors[skill_name] = '专属工具命名冲突：' + '；'.join(conflicts)
        elif owned:
            owned_by_skill[skill_name] = sorted(owned)
    return tools, owned_by_skill, inspection_by_skill, conflict_errors


def tool_catalog():
    store = default_store()
    tools, _, _, _ = _registered_tools(store)
    used_by: dict[str, set[str]] = {}
    for skill_name in store.names():
        skill = store.get(skill_name)
        if skill is None:
            continue
        _, metadata = _skill_frontmatter(skill)
        deps, _ = _extract_dep_list(metadata, 'dependencies')
        opt_deps, _ = _extract_dep_list(metadata, 'optional_dependencies')
        for dep in [*(deps or ()), *(opt_deps or ())]:
            if dep in tools:
                used_by.setdefault(dep, set()).add(skill_name)
    for tool_id, entry in tools.items():
        if tool_id in used_by:
            entry.used_by_skills = sorted(used_by[tool_id])
    return tools


def skill_catalog():
    store = default_store()
    tools, owned_by_skill, inspection_by_skill, conflict_errors = _registered_tools(store)
    registered_ids = set(tools)
    return {
        name: skill_summary(
            store.get(name),
            registered_tool_ids=registered_ids,
            owned_tools=owned_by_skill.get(name, []),
            tool_inspection_status=inspection_by_skill.get(name, 'not_applicable'),
            conflict_error=conflict_errors.get(name),
        )
        for name in store.names()
    }


def skill_summary(skill, *, registered_tool_ids=None, owned_tools=None, tool_inspection_status=None, conflict_error=None):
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
    dependencies, dependency_error = _extract_dep_list(metadata, 'dependencies')
    optional_deps, _ = _extract_dep_list(metadata, 'optional_dependencies')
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
    elif conflict_error is not None:
        dependency_healthy = 'no'
        dependency_error = f'{dependency_error}；{conflict_error}' if dependency_error else conflict_error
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
        metadata={key: metadata[key] for key in ('name', 'label', 'description', 'references', 'scripts', 'dependencies', 'optional_dependencies')
                  if key in metadata} if isinstance(metadata, dict) else None,
        dependencies=dependencies,
        optional_dependencies=optional_deps or [],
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


def capability_export() -> dict:
    """Export real capability identities, SHA256 versions, and layering metadata for plan publishing."""
    registry = load_registry()
    capabilities: list[dict] = []
    models: list[dict] = []
    for model_id in sorted(registry.models):
        spec = registry.models[model_id]
        provider = registry.providers.get(spec.provider_id)
        if not spec.enabled or not spec.capabilities.tool_calling or provider is None or not provider.configured:
            continue
        definition = ResolvedModel(spec, provider)
        identity = model_identity(definition)
        identity_dict = identity.model_dump(mode='json')
        version = digest(identity_dict)
        capabilities.append({'identity': identity_dict, 'version': version})
        models.append({
            'capability_id': identity.capability_id,
            'model_id': model_id,
            'label': spec.label,
            'provider_id': spec.provider_id,
            'enabled': True,
            'version': version,
        })

    store = default_store()
    entries = list(iter_catalog_builtin_tools())
    if store.names():
        entries.append(('skill', 'platform', ['nonempty_skill_store'], read_skill_tool(store)))
    tools: list[dict] = []
    seen_tool_ids: set[str] = set()
    for _source, layer, _required, tool in entries:
        if tool.spec.name == 'run_command':
            continue
        identity = tool_identity(tool)
        if identity.capability_id in seen_tool_ids:
            continue
        seen_tool_ids.add(identity.capability_id)
        identity_dict = identity.model_dump(mode='json')
        version = digest(identity_dict)
        capabilities.append({'identity': identity_dict, 'version': version})
        tools.append({
            'capability_id': identity.capability_id,
            'name': tool.spec.name,
            'layer': layer,
            'description': tool.spec.description,
            'version': version,
        })

    skills_out: list[dict] = []
    skill_metadata: dict[str, dict] = {}
    for skill_name in sorted(store.names()):
        skill = store.get(skill_name)
        if skill is None:
            continue
        integrity, metadata = _skill_frontmatter(skill)
        if integrity != 'yes':
            continue
        identity = skill_identity(skill)
        identity_dict = identity.model_dump(mode='json')
        version = digest(identity_dict)
        capabilities.append({'identity': identity_dict, 'version': version})
        deps, _ = _extract_dep_list(metadata, 'dependencies')
        owned_ids: list[str] = []
        if skill.executable:
            try:
                loaded_tools = store.tools_for(skill_name)
            except (ImportError, OSError, ValueError, RuntimeError):
                loaded_tools = []
            for skill_tool in loaded_tools:
                t_identity = tool_identity(skill_tool)
                if t_identity.capability_id in seen_tool_ids:
                    continue
                seen_tool_ids.add(t_identity.capability_id)
                t_dict = t_identity.model_dump(mode='json')
                t_ver = digest(t_dict)
                capabilities.append({'identity': t_dict, 'version': t_ver})
                owned_ids.append(t_identity.capability_id)
                tools.append({
                    'capability_id': t_identity.capability_id,
                    'name': skill_tool.spec.name,
                    'layer': 'skill_local',
                    'owner_skill': skill_name,
                    'description': skill_tool.spec.description,
                    'version': t_ver,
                })
        skill_metadata[identity.capability_id] = {
            'owned_tools': sorted(owned_ids),
            'dependencies': sorted(deps or []),
            'description': skill.description[:500],
        }
        skills_out.append({
            'capability_id': identity.capability_id,
            'name': skill.name,
            'label': metadata.get('label') if isinstance(metadata, dict) and isinstance(metadata.get('label'), str) else None,
            'description': skill.description[:500],
            'owned_tools': sorted(owned_ids),
            'dependencies': sorted(deps or []),
            'version': version,
        })

    return {
        'schema_version': 1,
        'capabilities': capabilities,
        'skill_metadata': skill_metadata,
        'models': models,
        'tools': tools,
        'skills': skills_out,
    }
