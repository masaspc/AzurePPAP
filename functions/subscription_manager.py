"""Graph API Change Notifications サブスクリプション管理"""

import json
import logging
import os

logger = logging.getLogger(__name__)

SUBSCRIPTION_STATE_FILE = "/tmp/graph_subscription.json"


class SubscriptionManager:
    """Graph API サブスクリプションのライフサイクル管理"""

    def __init__(self) -> None:
        self.mailbox = os.environ.get(
            "GRAPH_PROCESSOR_MAILBOX", "ppap-processor@example.com"
        )
        self.webhook_url = os.environ.get("GRAPH_WEBHOOK_URL", "")

    def _load_subscription_id(self) -> str | None:
        """保存されたサブスクリプションIDを読み込む"""
        try:
            with open(SUBSCRIPTION_STATE_FILE) as f:
                data = json.load(f)
                return data.get("subscription_id")
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def _save_subscription_id(self, subscription_id: str) -> None:
        """サブスクリプションIDを保存する"""
        with open(SUBSCRIPTION_STATE_FILE, "w") as f:
            json.dump({"subscription_id": subscription_id}, f)

    async def create(self) -> dict:
        """新しいサブスクリプションを作成"""
        from app.services.graph_api import GraphAPIClient

        if not self.webhook_url:
            raise ValueError(
                "GRAPH_WEBHOOK_URL environment variable is not set. "
                "Set it to your Azure Functions endpoint, e.g., "
                "https://sd-functions.azurewebsites.net/api/graph-webhook"
            )

        client = GraphAPIClient()
        result = await client.create_subscription(
            mailbox=self.mailbox,
            notification_url=self.webhook_url,
        )

        if result is None:
            raise RuntimeError("Failed to create Graph API subscription")

        subscription_id = result.get("id", "")
        self._save_subscription_id(subscription_id)

        logger.info(
            "Created subscription %s for mailbox %s",
            subscription_id,
            self.mailbox,
        )

        return {
            "subscription_id": subscription_id,
            "mailbox": self.mailbox,
            "webhook_url": self.webhook_url,
            "expiration": result.get("expirationDateTime"),
        }

    async def renew(self) -> bool:
        """既存のサブスクリプションを更新"""
        from app.services.graph_api import GraphAPIClient

        subscription_id = self._load_subscription_id()
        if not subscription_id:
            logger.warning("No subscription ID found, creating new one")
            await self.create()
            return True

        client = GraphAPIClient()
        success = await client.renew_subscription(subscription_id)

        if not success:
            logger.warning(
                "Failed to renew subscription %s, creating new one",
                subscription_id,
            )
            await self.create()

        return True
