from fastapi import APIRouter

from app.routers.absensi_router import router as absensi_router
from app.routers.admin_router import router as admin_router
from app.routers.admin_ws_router import router as admin_ws_router
from app.routers.auth_router import router as auth_router
from app.routers.face_router import router as face_router
from app.routers.internal_router import router as internal_router
from app.routers.lembur_router import router as lembur_router
from app.routers.pengajuan_router import router as pengajuan_router
from app.routers.subscription_router import router as subscription_router
from app.routers.user_router import router as user_router

api_router = APIRouter(prefix="/api")
api_router.include_router(internal_router)
api_router.include_router(subscription_router)
api_router.include_router(auth_router)
api_router.include_router(admin_ws_router)
api_router.include_router(admin_router)
api_router.include_router(user_router)
api_router.include_router(absensi_router)
api_router.include_router(face_router)
api_router.include_router(pengajuan_router)
api_router.include_router(lembur_router)
