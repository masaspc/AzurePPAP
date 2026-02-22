"""期限切れデータクリーンアップ（Azure Functions Timer Trigger用）"""

import logging
import os

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

logger = logging.getLogger(__name__)


async def run_cleanup() -> int:
    """期限切れのTransferとファイルを削除

    Returns:
        削除したTransfer数
    """
    db_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://app_user:password@localhost:5432/secure_download",
    )

    engine = create_async_engine(db_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )

    async with session_factory() as session:
        try:
            from app.services.cleanup import CleanupService

            cleanup = CleanupService(session)
            deleted_count = await cleanup.cleanup_expired_transfers()
            await session.commit()

            logger.info("Cleaned up %d expired transfers", deleted_count)
            return deleted_count
        except Exception:
            await session.rollback()
            logger.exception("Cleanup failed")
            raise
        finally:
            await engine.dispose()
