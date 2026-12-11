import asyncio
from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Request
import httpx
from fastapi.exceptions import RequestValidationError
from app.api import account_deletion, agent, behavior, collections, conferences, discovery, history, identity, interactions, knowledge, library, maintenance, paper_annotations, paper_audio_guide, paper_resource, paper_translation, private_papers, profile, recommendations, settings, stats
from app.core.config import paper_translation_config
from app.core.logging import configure_logging, http_logging_middleware, log_exception, request_duration_ms
from app.core.errors import BusinessError, INTERNAL_ERROR_CODE, INTERNAL_ERROR_MESSAGE
from app.core.responses import fail
from app.core.request_context import (
    REQUEST_ID_HEADER,
    get_request_id,
)
from app.core.database import dispose_engine
from app.api.agent_control import router as agent_control_router
from app.api.admin_console import router as admin_console_router
from app.api.agent_management import router as agent_management_router
from app.api.billing import router as billing_router
from app.api.entitlements import router as entitlements_router
from app.api.payment_webhooks import router as payment_webhooks_router
from app.services.agent_entitlements.service import EntitlementError
from app.services.agent_sessions.repository import agent_session_repository
from app.integrations.translation.baidu import BaiduTranslationProvider
from app.integrations.translation.microsoft import MicrosoftTranslationProvider
from app.integrations.translation.youdao import YoudaoTranslationProvider
from app.services.paper_translation import PaperTranslationService


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from app.services.discovery_pool.scheduler import scheduler_enabled, start_home_feed_scheduler, stop_home_feed_scheduler
    from app.services.knowledge.funding_sync import run_funding_scheduler
    await agent_session_repository.recover()
    home_feed_scheduler = start_home_feed_scheduler()
    translation_config = paper_translation_config()
    if not translation_config.supported_provider:
        raise RuntimeError('PAPER_TRANSLATION_PROVIDER must be baidu, youdao, or microsoft')
    translation_client = httpx.AsyncClient(
        timeout=translation_config.active_timeout_seconds,
        trust_env=False,
    )
    translation_providers = {
        'baidu': BaiduTranslationProvider,
        'youdao': YoudaoTranslationProvider,
        'microsoft': MicrosoftTranslationProvider,
    }
    translation_provider = translation_providers[translation_config.provider](
        translation_config, translation_client,
    )
    _app.state.paper_translation_service = PaperTranslationService(
        translation_config,
        translation_provider,
    )
    funding_scheduler = (
        asyncio.create_task(run_funding_scheduler(), name='funding-scheduler') if scheduler_enabled() else None
    )
    yield
    if funding_scheduler is not None:
        funding_scheduler.cancel()
        await asyncio.gather(funding_scheduler, return_exceptions=True)
    await stop_home_feed_scheduler(home_feed_scheduler)
    await translation_client.aclose()
    del _app.state.paper_translation_service
    await agent_session_repository.close()
    await dispose_engine()


app = FastAPI(title='ShenZhi AI API', version='1.0.0', lifespan=lifespan)
app.include_router(agent_control_router)
app.include_router(admin_console_router)
app.include_router(agent_management_router)
app.include_router(billing_router)
app.include_router(entitlements_router)
app.include_router(payment_webhooks_router)
configure_logging()
logger = logging.getLogger(__name__)
for router in (
    account_deletion.router,
    behavior.router,
    recommendations.router,
    maintenance.router,
    agent.router,
    conferences.router,
    discovery.router,
    knowledge.papers_router,
    paper_annotations.router,
    paper_audio_guide.router,
    paper_translation.router,
    collections.router,
    library.router,
    interactions.router,
    history.router,
    identity.router,
    knowledge.router,
    paper_resource.router,
    private_papers.router,
    profile.router,
    settings.router,
    stats.router,
):
    app.include_router(router)


app.middleware('http')(http_logging_middleware)


@app.exception_handler(BusinessError)
async def business_error(_request: Request, error: BusinessError):
    return fail(error.code, error.message, error.status)


@app.exception_handler(EntitlementError)
async def entitlement_error(_request: Request, error: EntitlementError):
    return fail(20004, error.reason, error.status)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, _error: RequestValidationError):
    if _request.url.path.startswith('/api/v1/admin-console/'):
        # Report field locations only, never raw submitted values or payloads.
        fields = list(dict.fromkeys('.'.join(str(part) for part in error['loc'])
                                    for error in _error.errors()))[:8]
        return fail(20001, '请求参数不合法：' + '、'.join(fields), 422)
    return fail(20001, '请求参数不合法，请检查字段格式与长度', 422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    request_id = getattr(request.state, 'request_id', None) or get_request_id() or '-'
    log_exception(
        logger,
        'exception.unexpected',
        {
            'request_id': request_id,
            'route': request.url.path,
            'method': request.method,
            'status_code': 500,
            'duration_ms': request_duration_ms(request),
            'error_type': type(error).__name__,
            'error_code': INTERNAL_ERROR_CODE,
        },
        error,
    )
    response = fail(INTERNAL_ERROR_CODE, INTERNAL_ERROR_MESSAGE, 500)
    if request.url.path.startswith('/api/v1/admin-console'):
        response.headers['Cache-Control'] = 'no-store'
    response.headers[REQUEST_ID_HEADER] = request_id
    return response


@app.get('/health')
def health() -> dict[str, str]:
    return {'status': 'ok'}


@app.get('/api/v1/health')
def versioned_health() -> dict[str, str]:
    """Expose the health probe under the same prefix used by the Web BFF."""
    return health()


@app.middleware('http')
async def admin_console_no_store(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith('/api/v1/admin-console'):
        response.headers['Cache-Control'] = 'no-store'
    return response
