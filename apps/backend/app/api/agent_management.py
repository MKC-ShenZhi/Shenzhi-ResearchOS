"""Same-origin read-only Agent Registry catalog & usage summary, protected by existing Admin auth."""
from datetime import datetime

from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel, ValidationError
from agent_contracts.management import CatalogQuery, Document, Key, Model, Page, Provider, Skill, Tool
from app.core.admin_auth import PATH, require_admin, require_admin_write
from app.core.database import session_scope
from app.core.errors import BusinessError
from app.core.responses import ok
from app.integrations import agent_management as agent
from app.schemas.model_metadata import ModelMetadataRefreshRequest
from app.services import agent_usage_cost
from app.services.model_metadata import (
    get_model_metadata,
    get_model_metadata_catalog,
    refresh_provider_metadata,
)

router = APIRouter(prefix=PATH + '/agent', tags=['agent-catalog'], dependencies=[Depends(require_admin)])


def response(data):
    result = ok(data.model_dump(mode='json'))
    result.headers['Cache-Control'] = 'no-store'
    return result


@router.get('/model-metadata')
async def list_model_metadata():
    return response(get_model_metadata_catalog())


@router.post('/model-metadata/refresh', dependencies=[Depends(require_admin_write)])
async def refresh_model_metadata_batch(body: ModelMetadataRefreshRequest | None = Body(default=None)):
    return response(await refresh_provider_metadata(body.provider_id if body else None))


@router.get('/model-metadata/{model_id:path}')
async def model_metadata(model_id: Key):
    return response(get_model_metadata(model_id))


@router.get('/usage/summary')
async def usage_summary(
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    provider_id: str | None = Query(None, max_length=100),
    model_id: str | None = Query(None, max_length=255),
    purpose: str | None = Query(None, max_length=32),
    price_mode: str | None = Query(None, max_length=32),
    usd_to_cny: float | None = Query(None, gt=0, le=1000),
    provider_groups: str | None = Query(None, max_length=255),
):
    agent_usage_cost.validate_usage_params(
        from_at=from_at,
        to_at=to_at,
        purpose=purpose,
        price_mode=price_mode,
        usd_to_cny=usd_to_cny,
        provider_groups=provider_groups,
    )
    async with session_scope() as db:
        data = await agent_usage_cost.usage_summary(
            db,
            from_at=from_at,
            to_at=to_at,
            provider_id=provider_id,
            model_id=model_id,
            purpose=purpose,
            price_mode=price_mode,
            usd_to_cny=usd_to_cny,
            provider_groups=provider_groups,
        )
    return response(data)


@router.get('/usage/users')
async def usage_users(
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    provider_id: str | None = Query(None, max_length=100),
    model_id: str | None = Query(None, max_length=255),
    purpose: str | None = Query(None, max_length=32),
    price_mode: str | None = Query(None, max_length=32),
    usd_to_cny: float | None = Query(None, gt=0, le=1000),
    provider_groups: str | None = Query(None, max_length=255),
    search: str = Query('', max_length=255),
    sort_by: str = Query('estimated_cost_cny', max_length=40),
    order: str = Query('desc', max_length=10),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    agent_usage_cost.validate_usage_params(
        from_at=from_at,
        to_at=to_at,
        purpose=purpose,
        price_mode=price_mode,
        usd_to_cny=usd_to_cny,
        provider_groups=provider_groups,
        sort_by=sort_by,
        order=order,
    )
    async with session_scope() as db:
        data = await agent_usage_cost.usage_users(
            db,
            from_at=from_at,
            to_at=to_at,
            provider_id=provider_id,
            model_id=model_id,
            purpose=purpose,
            price_mode=price_mode,
            usd_to_cny=usd_to_cny,
            provider_groups=provider_groups,
            search=search,
            sort_by=sort_by,
            order=order,
            page=page,
            page_size=page_size,
        )
    return response(data)


class SkillDocument(BaseModel):
    resource_digest: Key


def read_endpoint(path, response_type, query_type):
    async def endpoint(request: Request):
        try:
            query = query_type.model_validate(dict(request.query_params)) if query_type else None
        except ValidationError:
            raise BusinessError(20001, '请求参数不合法', 422) from None
        values = query.model_dump(mode='json', exclude_none=True) if query else {}
        return response(await agent.read(agent.management_path(path, request.path_params), response_type, values))
    return endpoint


for path, response_type, query_type in (
    ('/providers', Page[Provider], CatalogQuery), ('/providers/{provider_id}', Provider, None),
    ('/models', Page[Model], CatalogQuery), ('/models/{model_id:path}', Model, None),
    ('/tools', Page[Tool], CatalogQuery), ('/tools/{tool_id}', Tool, None),
    ('/skills', Page[Skill], CatalogQuery), ('/skills/{skill_name}/document', Document, SkillDocument),
    ('/skills/{skill_name}', Skill, None),
):
    router.add_api_route(path, read_endpoint(path, response_type, query_type), methods=['GET'], name='agent_catalog' + path)
