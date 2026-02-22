"""期限切れファイル・DB自動削除サービス（Azure Blob Storage版）"""

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.attachment import Attachment
from app.models.transfer import Transfer
from app.services.blob_storage import BlobStorageManager

logger = logging.getLogger(__name__)


class CleanupService:
    """期限切れデータのクリーンアップ"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.blob_manager = BlobStorageManager()

    async def cleanup_expired_transfers(self) -> int:
        """期限切れのTransferとそれに紐づくファイルを削除

        Returns:
            削除したTransfer数
        """
        now = datetime.now(timezone.utc)

        result = await self.db.execute(
            select(Transfer).where(Transfer.expires_at < now)
        )
        expired_transfers = result.scalars().all()

        deleted_count = 0
        for transfer in expired_transfers:
            attachments_result = await self.db.execute(
                select(Attachment).where(Attachment.transfer_id == transfer.id)
            )
            attachments = attachments_result.scalars().all()

            for attachment in attachments:
                try:
                    await self.blob_manager.delete_file(attachment.stored_filename)
                except Exception:
                    logger.warning(
                        "Failed to delete blob: %s", attachment.stored_filename
                    )

            await self.db.delete(transfer)
            deleted_count += 1

        await self.db.flush()
        logger.info("Cleaned up %d expired transfers", deleted_count)
        return deleted_count
