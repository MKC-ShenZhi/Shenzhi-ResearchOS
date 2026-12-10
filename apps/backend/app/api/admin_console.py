import os
from fastapi import APIRouter, Depends, Query, Request
from app.core import admin_auth
from app.core.database import session_scope
from app.core.responses import ok
from app.schemas.admin import AdminUsersResponse
from app.schemas.admin_console import AdminLogin
from app.services.admin_users import list_users
from app.integrations.admin_console.capabilities import get_capabilities

router = APIRouter(prefix=admin_auth.PATH, tags=['admin-console'])


@router.post('/auth/login')
def login(body: AdminLogin, request: Request):
    token, ttl = admin_auth.login(request, body.username, body.password)
    response = ok({'username': body.username})
    response.set_cookie(admin_auth.COOKIE, token, max_age=ttl, httponly=True,
                        samesite='strict', secure=request.url.scheme == 'https', path=admin_auth.PATH)
    return response


@router.post('/auth/logout')
def logout(_admin=Depends(admin_auth.require_admin)):
    response = ok({})
    response.delete_cookie(admin_auth.COOKIE, path=admin_auth.PATH, httponly=True, samesite='strict')
    return response


@router.get('/auth/me')
def me(request: Request):
    if os.getenv('ADMIN_AUTH_MODE') == 'ssh_tunnel':
        username, token, ttl = admin_auth.tunnel_session(request)
        response = ok({'username': username, 'mode': 'ssh_tunnel'})
        response.set_cookie(admin_auth.COOKIE, token, max_age=ttl, httponly=True, samesite='strict',
                            secure=request.url.scheme == 'https', path=admin_auth.PATH)
        response.headers['Cache-Control'] = 'no-store'
        return response
    return ok({'username': admin_auth.require_admin(request), 'mode': 'local_password'})


@router.get('/users')
async def users(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                search: str = Query('', max_length=255), plan_id: str | None = Query(None, max_length=255),
                _admin=Depends(admin_auth.require_admin)):
    async with session_scope() as db:
        result = await list_users(db, page=page, page_size=page_size, search=search.strip(), plan_id=plan_id)
    return ok(AdminUsersResponse.model_validate(result).model_dump(mode='json'))


@router.get('/capabilities')
async def capabilities(_admin=Depends(admin_auth.require_admin)):
    return ok(await get_capabilities())


from app.schemas.admin_plans import PublishPlans, AssignPlans, MigrationPreview, VisualPublishPreview, VisualPublishPlans
from app.schemas.admin_plans import ReconcileGrant
from app.schemas.billing import AdminBillingCatalogUpdate
from app.integrations.agent_management import read_capability_export
from app.services.agent_entitlements.reconciliation import reconcile
from app.services.agent_entitlements import admin as plan_admin
from app.services.billing import service as billing_service


@router.get('/plans')
async def plans(_admin=Depends(admin_auth.require_admin)):
    async with session_scope() as db:
        return ok(await plan_admin.plans_view(db))


@router.get('/plans/editor')
async def plans_editor(_admin=Depends(admin_auth.require_admin)):
    export = await read_capability_export()
    async with session_scope() as db:
        return ok(await plan_admin.editor_state(db, export))


@router.post('/plans/preview-publish')
async def preview_publish_plans(body: VisualPublishPreview, _admin=Depends(admin_auth.require_admin_write)):
    export = await read_capability_export()
    async with session_scope() as db:
        return ok(await plan_admin.preview_visual_publish(db, body, export))


@router.post('/plans/publish-visual')
async def publish_visual_plans(body: VisualPublishPlans, principal=Depends(admin_auth.require_admin_write)):
    export = await read_capability_export()
    async with session_scope() as db:
        return ok(await plan_admin.publish_visual(db, body, principal, export))


@router.get('/billing/catalog')
async def billing_catalog(_admin=Depends(admin_auth.require_admin)):
    async with session_scope() as db:
        return ok(await billing_service.get_admin_catalog(db))


@router.put('/billing/catalog')
async def update_billing_catalog(body: AdminBillingCatalogUpdate, principal=Depends(admin_auth.require_admin_write)):
    async with session_scope() as db:
        return ok(await billing_service.update_admin_catalog(db, body, principal))


@router.get('/billing/orders')
async def billing_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str = Query('', max_length=255),
    payment_status: str | None = Query(None, max_length=16),
    fulfillment_status: str | None = Query(None, max_length=16),
    _admin=Depends(admin_auth.require_admin),
):
    async with session_scope() as db:
        return ok(await billing_service.list_admin_orders(
            db, page=page, page_size=page_size, search=search.strip(),
            payment_status=payment_status or None, fulfillment_status=fulfillment_status or None,
        ))


@router.post('/plans/publish')
async def publish_plans(body: PublishPlans, principal=Depends(admin_auth.require_admin_write)):
    runtime = await get_capabilities()
    async with session_scope() as db:
        return ok(await plan_admin.publish(db, body, principal, runtime))


@router.post('/entitlements/assign')
async def assign_plans(body: AssignPlans, principal=Depends(admin_auth.require_admin_write)):
    async with session_scope() as db:
        return ok(await plan_admin.assign(db, body, principal))


@router.post('/migration/preview')
async def migration_preview(body: MigrationPreview, _admin=Depends(admin_auth.require_admin_write)):
    async with session_scope() as db:
        return ok(await plan_admin.migration_preview(db, body.before, body.limit))


@router.post('/grants/{grant_id}/reconcile-close')
async def reconcile_close(grant_id: str, body: ReconcileGrant,
                          principal=Depends(admin_auth.require_admin_write)):
    result = await reconcile(grant_id, body, principal)
    if not result['eligible']:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=409, content={'data': result})
    return ok(result)


@router.get('/audit')
async def audit(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                _admin=Depends(admin_auth.require_admin)):
    async with session_scope() as db:
        return ok(await plan_admin.list_audit(db, page=page, page_size=page_size))
