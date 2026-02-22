"""Microsoft Graph API連携サービス"""

import logging

import httpx
import msal

from app.config import settings

logger = logging.getLogger(__name__)


class GraphAPIClient:
    """Microsoft Graph APIを使用したメール送信・読取"""

    def __init__(self) -> None:
        self.app = msal.ConfidentialClientApplication(
            settings.azure_client_id,
            authority=f"https://login.microsoftonline.com/{settings.azure_tenant_id}",
            client_credential=settings.azure_client_secret,
        )
        self._token_cache: dict[str, str] = {}

    async def _get_access_token(self) -> str:
        """Graph APIのアクセストークンを取得（クライアント資格情報フロー）"""
        result = self.app.acquire_token_for_client(
            scopes=["https://graph.microsoft.com/.default"]
        )
        if "access_token" not in result:
            error = result.get("error_description", "Unknown error")
            raise RuntimeError(f"Failed to acquire Graph API token: {error}")
        return result["access_token"]

    async def send_email(
        self,
        to_recipients: list[str],
        subject: str,
        body_html: str,
        cc_recipients: list[str] | None = None,
        bcc_recipients: list[str] | None = None,
    ) -> bool:
        """Graph APIでメールを送信"""
        token = await self._get_access_token()

        message = {
            "message": {
                "subject": subject,
                "body": {"contentType": "HTML", "content": body_html},
                "toRecipients": [
                    {"emailAddress": {"address": addr}} for addr in to_recipients
                ],
            },
            "saveToSentItems": "true",
        }

        if cc_recipients:
            message["message"]["ccRecipients"] = [
                {"emailAddress": {"address": addr}} for addr in cc_recipients
            ]
        if bcc_recipients:
            message["message"]["bccRecipients"] = [
                {"emailAddress": {"address": addr}} for addr in bcc_recipients
            ]

        sender = settings.graph_sender_email
        url = f"https://graph.microsoft.com/v1.0/users/{sender}/sendMail"

        async with httpx.AsyncClient() as client:
            response = await client.post(
                url,
                json=message,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                timeout=30.0,
            )

        if response.status_code == 202:
            logger.info("Email sent successfully to %s", to_recipients)
            return True

        logger.error(
            "Failed to send email: %d %s", response.status_code, response.text
        )
        return False

    async def get_messages(
        self, mailbox: str, top: int = 10, filter_unread: bool = True
    ) -> list[dict]:
        """メールボックスからメッセージを取得"""
        token = await self._get_access_token()
        url = f"https://graph.microsoft.com/v1.0/users/{mailbox}/messages"
        params = {
            "$top": str(top),
            "$orderby": "receivedDateTime desc",
            "$select": "id,subject,from,toRecipients,ccRecipients,bccRecipients,"
                       "body,hasAttachments,receivedDateTime,isRead",
        }
        if filter_unread:
            params["$filter"] = "isRead eq false"

        async with httpx.AsyncClient() as client:
            response = await client.get(
                url,
                params=params,
                headers={"Authorization": f"Bearer {token}"},
                timeout=30.0,
            )

        if response.status_code != 200:
            logger.error(
                "Failed to get messages: %d %s", response.status_code, response.text
            )
            return []

        return response.json().get("value", [])

    async def get_message_attachments(
        self, mailbox: str, message_id: str
    ) -> list[dict]:
        """メッセージの添付ファイルを取得"""
        token = await self._get_access_token()
        url = (
            f"https://graph.microsoft.com/v1.0/users/{mailbox}"
            f"/messages/{message_id}/attachments"
        )

        async with httpx.AsyncClient() as client:
            response = await client.get(
                url,
                headers={"Authorization": f"Bearer {token}"},
                timeout=60.0,
            )

        if response.status_code != 200:
            logger.error(
                "Failed to get attachments: %d %s", response.status_code, response.text
            )
            return []

        return response.json().get("value", [])

    async def mark_message_as_read(self, mailbox: str, message_id: str) -> bool:
        """メッセージを既読にマーク"""
        token = await self._get_access_token()
        url = f"https://graph.microsoft.com/v1.0/users/{mailbox}/messages/{message_id}"

        async with httpx.AsyncClient() as client:
            response = await client.patch(
                url,
                json={"isRead": True},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                timeout=10.0,
            )

        return response.status_code == 200

    async def create_subscription(
        self,
        mailbox: str,
        notification_url: str,
        expiration_minutes: int = 4230,
    ) -> dict | None:
        """Graph API Change Notifications サブスクリプションを作成

        Args:
            mailbox: 監視するメールボックス
            notification_url: Webhook通知先URL
            expiration_minutes: サブスクリプションの有効期間（最大4230分≒約3日）
        """
        from datetime import datetime, timedelta, timezone

        token = await self._get_access_token()

        expiration = datetime.now(timezone.utc) + timedelta(minutes=expiration_minutes)

        subscription = {
            "changeType": "created",
            "notificationUrl": notification_url,
            "resource": f"users/{mailbox}/messages",
            "expirationDateTime": expiration.isoformat(),
            "clientState": settings.app_secret_key[:36],
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://graph.microsoft.com/v1.0/subscriptions",
                json=subscription,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                timeout=30.0,
            )

        if response.status_code == 201:
            result = response.json()
            logger.info(
                "Subscription created: id=%s, expires=%s",
                result.get("id"),
                result.get("expirationDateTime"),
            )
            return result

        logger.error(
            "Failed to create subscription: %d %s",
            response.status_code,
            response.text,
        )
        return None

    async def renew_subscription(
        self, subscription_id: str, expiration_minutes: int = 4230
    ) -> bool:
        """サブスクリプションを更新"""
        from datetime import datetime, timedelta, timezone

        token = await self._get_access_token()
        expiration = datetime.now(timezone.utc) + timedelta(minutes=expiration_minutes)

        async with httpx.AsyncClient() as client:
            response = await client.patch(
                f"https://graph.microsoft.com/v1.0/subscriptions/{subscription_id}",
                json={"expirationDateTime": expiration.isoformat()},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                timeout=30.0,
            )

        if response.status_code == 200:
            logger.info("Subscription %s renewed", subscription_id)
            return True

        logger.error(
            "Failed to renew subscription: %d %s",
            response.status_code,
            response.text,
        )
        return False
