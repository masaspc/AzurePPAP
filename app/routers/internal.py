"""内部API（ヘルスチェック）ルーター"""

import logging

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.schemas.internal import HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", tags=["internal"])


@router.get("/health", response_model=HealthResponse)
async def health_check(db: AsyncSession = Depends(get_db)):
    """ヘルスチェック（Azure Front Door / App Service用）"""
    # DB接続確認
    db_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    # Blob Storage接続確認
    storage_status = "ok"
    try:
        from app.services.blob_storage import BlobStorageManager
        blob_manager = BlobStorageManager()
        # 接続性の簡易チェック（コンテナの存在確認）
        async with blob_manager._get_blob_service_client() as client:
            container_client = client.get_container_client(blob_manager.container_name)
            await container_client.get_container_properties()
    except Exception:
        storage_status = "warning"

    overall = "ok" if db_status == "ok" else "error"

    return HealthResponse(
        status=overall,
        database=db_status,
        storage=storage_status,
    )
