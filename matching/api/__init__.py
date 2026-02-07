from fastapi import APIRouter

router = APIRouter(prefix="/api")

from .services import router as services_router
from .vms import router as vms_router

router.include_router(services_router)
router.include_router(vms_router)