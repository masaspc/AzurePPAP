"""メール受信・添付分離・再構築サービス（Azure版 - Graph API対応）"""

import base64
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.attachment import Attachment
from app.models.recipient import Recipient
from app.models.transfer import Transfer
from app.services.blob_storage import BlobStorageManager
from app.services.notification import NotificationService

logger = logging.getLogger(__name__)


def _format_file_size(size_bytes: int) -> str:
    """ファイルサイズを人間が読みやすい形式に変換"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def _extract_email_address(address_info: dict) -> str:
    """Graph APIのアドレスオブジェクトからメールアドレスを抽出"""
    email_address = address_info.get("emailAddress", {})
    return email_address.get("address", "").lower()


class EmailProcessor:
    """Graph API経由でのメール処理"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.blob_manager = BlobStorageManager()
        self.notification = NotificationService()

    async def process_graph_message(
        self, message: dict, attachments: list[dict]
    ) -> uuid.UUID:
        """Graph APIから取得したメッセージと添付ファイルを処理する

        Args:
            message: Graph APIのメッセージオブジェクト
            attachments: Graph APIの添付ファイルオブジェクトリスト

        Returns:
            作成されたTransferのID
        """
        # 送信者情報
        from_info = message.get("from", {})
        sender_email = _extract_email_address(from_info)

        subject = message.get("subject", "(件名なし)")
        message_id = message.get("id", str(uuid.uuid4()))

        # 受信者情報
        to_addrs = [
            _extract_email_address(r) for r in message.get("toRecipients", [])
        ]
        cc_addrs = [
            _extract_email_address(r) for r in message.get("ccRecipients", [])
        ]
        bcc_addrs = [
            _extract_email_address(r) for r in message.get("bccRecipients", [])
        ]

        # 空のアドレスを除外
        to_addrs = [a for a in to_addrs if a]
        cc_addrs = [a for a in cc_addrs if a]
        bcc_addrs = [a for a in bcc_addrs if a]

        expires_at = datetime.now(timezone.utc) + timedelta(
            days=settings.download_expiry_days
        )

        # Transfer作成
        transfer = Transfer(
            original_message_id=message_id,
            sender_email=sender_email,
            subject=subject,
            expires_at=expires_at,
        )
        self.db.add(transfer)
        await self.db.flush()

        # 受信者登録
        for addr in to_addrs:
            self.db.add(
                Recipient(
                    transfer_id=transfer.id, email=addr, recipient_type="to"
                )
            )
        for addr in cc_addrs:
            self.db.add(
                Recipient(
                    transfer_id=transfer.id, email=addr, recipient_type="cc"
                )
            )
        for addr in bcc_addrs:
            self.db.add(
                Recipient(
                    transfer_id=transfer.id, email=addr, recipient_type="bcc"
                )
            )
        await self.db.flush()

        # 添付ファイル処理
        attachments_data = []
        for att in attachments:
            # インライン画像や小さなファイルは除外可能
            if att.get("@odata.type") == "#microsoft.graph.itemAttachment":
                continue

            filename = att.get("name", "unnamed_file")
            content_bytes = att.get("contentBytes")
            if not content_bytes:
                continue

            file_data = base64.b64decode(content_bytes)
            content_type = att.get("contentType", "application/octet-stream")

            blob_name, file_size = await self.blob_manager.store_file(
                file_data, filename
            )
            download_token = uuid.uuid4()

            attachment = Attachment(
                transfer_id=transfer.id,
                original_filename=filename,
                stored_filename=blob_name,
                file_size=file_size,
                mime_type=content_type,
                download_url_token=download_token,
                max_downloads=settings.max_downloads,
            )
            self.db.add(attachment)

            attachments_data.append(
                {
                    "filename": filename,
                    "size": _format_file_size(file_size),
                    "token": str(download_token),
                }
            )

        await self.db.flush()

        # メール本文の取得
        body = message.get("body", {})
        body_content = body.get("content", "")

        # 再構築メール送信
        if attachments_data:
            await self.notification.send_download_notification(
                to_recipients=to_addrs,
                cc_recipients=cc_addrs,
                bcc_recipients=bcc_addrs,
                original_subject=subject,
                original_body=body_content,
                sender_email=sender_email,
                download_links=attachments_data,
            )

        logger.info(
            "Processed Graph message from %s with %d attachments (transfer_id=%s)",
            sender_email,
            len(attachments_data),
            transfer.id,
        )

        return transfer.id
