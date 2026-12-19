"""Application factory. Module routers are added in later stages with `include_router`."""

from collections.abc import Mapping

from fastapi import FastAPI

from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.health import Check, db_check, health_router
from app.core.http import ErrorBoundaryMiddleware, ProblemCORSMiddleware, SecurityHeadersMiddleware
from app.core.logs import configure_logging
from app.core.mail import MailSender, SesMailSender, SmtpMailSender
from app.core.queue import JobQueue
from app.core.ratelimit import RateLimiter
from app.core.scanner import Clamd
from app.core.session import install_session_handlers
from app.core.storage import Storage
from app.core.stores import PgRateLimitStore
from app.modules.audit_log.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.documents.reader import DocumentFileReader
from app.modules.documents.router import router as documents_router
from app.modules.erp.router import router as erp_router
from app.modules.library.router import router as library_router
from app.modules.me.router import router as me_router
from app.modules.policies.router import router as policies_router
from app.modules.privacy.router import router as privacy_router
from app.modules.support.router import router as support_router
from app.modules.tenancy.router import router as tenancy_router
from app.modules.users.router import router as users_router


def create_app(settings: Settings | None = None, checks: Mapping[str, Check] | None = None) -> FastAPI:
    """`checks` are the readiness probes (default: database only). Pass S3 and SQS probes in addition."""
    s = settings or get_settings()
    configure_logging()
    app = FastAPI(
        title="Insure-IT API",
        version="1.0.0",
        docs_url=None,  # the interactive docs load scripts from a CDN, which the strict CSP forbids
        redoc_url=None,
        openapi_url=None if s.env == "production" else "/api/v1/openapi.json",
    )
    install_error_handlers(app)
    install_session_handlers(app)
    app.state.limiter = RateLimiter(PgRateLimitStore())
    mailer: MailSender = SesMailSender(s) if s.mail_backend == "ses" else SmtpMailSender(s)
    app.state.mailer = mailer
    app.state.storage = Storage(s)
    app.state.queue = JobQueue(s)
    app.state.erp_files = DocumentFileReader(app.state.storage)
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(me_router, prefix="/api/v1")
    app.include_router(privacy_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(tenancy_router, prefix="/api/v1")
    app.include_router(support_router, prefix="/api/v1")
    app.include_router(audit_router, prefix="/api/v1")
    app.include_router(documents_router, prefix="/api/v1")
    app.include_router(erp_router, prefix="/api/v1")
    app.include_router(library_router, prefix="/api/v1")
    app.include_router(policies_router, prefix="/api/v1")
    probes: dict[str, Check] = {"db": db_check}
    if s.sqs_jobs_queue_url:  # a deployment with the file pipeline configured also needs S3, SQS and clamd
        probes |= {"s3": app.state.storage.ping, "sqs": app.state.queue.ping, "clamd": Clamd(s).ping}
    app.include_router(health_router(checks if checks is not None else probes))
    # Innermost first. Preflight and CORS headers sit inside the security headers layer.
    app.add_middleware(ErrorBoundaryMiddleware)
    app.add_middleware(
        ProblemCORSMiddleware,
        allow_origins=[s.app_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID", "X-Company-Id"],
        expose_headers=["X-Request-ID", "Retry-After"],
        max_age=600,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    return app


app = create_app()
