"""Graph API Webhook 経由のメール処理"""

import logging
import os

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

logger = logging.getLogger(__name__)


def _get_db_url() -> str:
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://app_user:password@localhost:5432/secure_download",
    )


class MailProcessor:
    """Graph API経由で受信したメールを処理"""

    def __init__(self) -> None:
        self.engine = create_async_engine(_get_db_url(), pool_pre_ping=True)
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

    async def process_from_resource(self, resource: str) -> None:
        """Graph API resourceパスからメッセージを取得して処理

        resource format: "users/{mailbox}/messages/{message_id}"
        """
        parts = resource.split("/")
        if len(parts) < 4:
            logger.error("Invalid resource path: %s", resource)
            return

        mailbox = parts[1]
        message_id = parts[3]

        # Graph APIクライアントの初期化（Functions用の環境変数を使用）
        os.environ.setdefault("AZURE_TENANT_ID", os.environ.get("AZURE_TENANT_ID", ""))
        os.environ.setdefault("AZURE_CLIENT_ID", os.environ.get("AZURE_CLIENT_ID", ""))
        os.environ.setdefault("AZURE_CLIENT_SECRET", os.environ.get("AZURE_CLIENT_SECRET", ""))

        from app.services.graph_api import GraphAPIClient

        graph_client = GraphAPIClient()

        # メッセージ詳細を取得
        import httpx
        token = await graph_client._get_access_token()

        async with httpx.AsyncClient() as client:
            # メッセージ本体
            msg_url = (
                f"https://graph.microsoft.com/v1.0/users/{mailbox}"
                f"/messages/{message_id}"
            )
            msg_response = await client.get(
                msg_url,
                headers={"Authorization": f"Bearer {token}"},
                params={
                    "$select": "id,subject,from,toRecipients,ccRecipients,"
                               "bccRecipients,body,hasAttachments,receivedDateTime"
                },
                timeout=30.0,
            )

            if msg_response.status_code != 200:
                logger.error(
                    "Failed to get message %s: %d",
                    message_id,
                    msg_response.status_code,
                )
                return

            message = msg_response.json()

            # 添付ファイルがない場合はスキップ
            if not message.get("hasAttachments"):
                logger.info("Message %s has no attachments, skipping", message_id)
                await graph_client.mark_message_as_read(mailbox, message_id)
                return

            # 添付ファイル取得
            att_url = (
                f"https://graph.microsoft.com/v1.0/users/{mailbox}"
                f"/messages/{message_id}/attachments"
            )
            att_response = await client.get(
                att_url,
                headers={"Authorization": f"Bearer {token}"},
                timeout=60.0,
            )

            if att_response.status_code != 200:
                logger.error(
                    "Failed to get attachments for %s: %d",
                    message_id,
                    att_response.status_code,
                )
                return

            attachments = att_response.json().get("value", [])

        # ファイル添付のみフィルタ（インライン画像を除外）
        file_attachments = [
            att for att in attachments
            if att.get("@odata.type") == "#microsoft.graph.fileAttachment"
            and att.get("contentBytes")
        ]

        if not file_attachments:
            logger.info("Message %s has no file attachments, skipping", message_id)
            await graph_client.mark_message_as_read(mailbox, message_id)
            return

        # DB セッションを作成してメール処理
        async with self.session_factory() as session:
            try:
                from app.services.email_processor import EmailProcessor

                processor = EmailProcessor(session)
                transfer_id = await processor.process_graph_message(
                    message, file_attachments
                )
                await session.commit()

                logger.info(
                    "Successfully processed message %s -> transfer %s",
                    message_id,
                    transfer_id,
                )
            except Exception:
                await session.rollback()
                logger.exception("Failed to process message %s", message_id)
                raise

        # 処理済みのメッセージを既読にマーク
        await graph_client.mark_message_as_read(mailbox, message_id)

        # エンジンの接続プールを解放
        await self.engine.dispose()
