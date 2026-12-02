from fastapi import APIRouter

from holdledger.api.v1.routes import admin, auth, commerce, payment, reliability, system

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(commerce.router)
api_router.include_router(payment.router)
api_router.include_router(reliability.router)
