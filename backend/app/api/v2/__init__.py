"""Account platform API (/api/v2): every route requires a session except the public auth routes."""

from fastapi import APIRouter

from app.api.v2.account import router as account_router
from app.api.v2.applications import router as applications_router
from app.api.v2.auth import router as auth_router
from app.api.v2.candidate import overview_router as candidate_overview_router
from app.api.v2.candidate import router as candidate_router
from app.api.v2.discovery import candidate_router as recommendations_router
from app.api.v2.discovery import recruiter_router as discovery_router
from app.api.v2.mfa import router as mfa_router
from app.api.v2.notifications import router as notifications_router
from app.api.v2.pipeline import router as pipeline_router
from app.api.v2.recruiter import router as recruiter_router
from app.api.v2.spaces import router as spaces_router

router = APIRouter(prefix="/api/v2")
router.include_router(auth_router)
router.include_router(mfa_router)
router.include_router(account_router)
router.include_router(spaces_router)
router.include_router(candidate_router)
router.include_router(candidate_overview_router)
router.include_router(recruiter_router)
router.include_router(pipeline_router)
router.include_router(applications_router)
router.include_router(recommendations_router)
router.include_router(discovery_router)
router.include_router(notifications_router)

# Routes reachable without a session. Everything else answers 401 when signed out.
PUBLIC_ROUTES = frozenset({
    ("GET", "/api/v2/auth/csrf"),
    ("POST", "/api/v2/auth/register"),
    ("POST", "/api/v2/auth/verify-email"),
    ("POST", "/api/v2/auth/verify-email/resend"),
    ("POST", "/api/v2/auth/login"),
    ("POST", "/api/v2/auth/password/forgot"),
    ("POST", "/api/v2/auth/password/reset"),
    # Claim links for imported profiles (phase 8): the link itself is the credential.
    ("POST", "/api/v2/claims/inspect"),
    ("POST", "/api/v2/claims/delete"),
})
