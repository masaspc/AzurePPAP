"""Azure Functions エントリポイント

- Graph API Webhook（メール着信通知）
- サブスクリプション管理
- 期限切れデータクリーンアップ（Timer Trigger）
- サブスクリプション更新（Timer Trigger）
"""

import json
import logging
import os

import azure.functions as func

app = func.FunctionApp()

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Graph API Webhook - メール着信通知受信
# ---------------------------------------------------------------------------
@app.function_name(name="GraphWebhook")
@app.route(route="graph-webhook", methods=["POST"], auth_level=func.AuthLevel.ANONYMOUS)
async def graph_webhook(req: func.HttpRequest) -> func.HttpResponse:
    """Graph API Change Notifications の Webhook エンドポイント

    1. サブスクリプション作成時のバリデーションリクエスト（validationToken）に応答
    2. メール着信通知を受信して処理
    """
    # バリデーションリクエスト（サブスクリプション作成時）
    validation_token = req.params.get("validationToken")
    if validation_token:
        logger.info("Subscription validation request received")
        return func.HttpResponse(
            validation_token,
            status_code=200,
            mimetype="text/plain",
        )

    # 通知の処理
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse("Invalid JSON", status_code=400)

    # clientState の検証
    expected_client_state = os.environ.get("APP_SECRET_KEY", "")[:36]
    notifications = body.get("value", [])

    for notification in notifications:
        client_state = notification.get("clientState", "")
        if client_state != expected_client_state:
            logger.warning("Invalid clientState in notification")
            continue

        resource = notification.get("resource", "")
        change_type = notification.get("changeType", "")

        if change_type == "created":
            logger.info("New message notification: %s", resource)
            # メール処理を実行
            await _process_new_message(resource)

    return func.HttpResponse("OK", status_code=202)


async def _process_new_message(resource: str):
    """新着メッセージを処理"""
    from functions.mail_processor import MailProcessor

    try:
        processor = MailProcessor()
        await processor.process_from_resource(resource)
    except Exception:
        logger.exception("Failed to process message: %s", resource)


# ---------------------------------------------------------------------------
# サブスクリプション作成
# ---------------------------------------------------------------------------
@app.function_name(name="CreateSubscription")
@app.route(route="create-subscription", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
async def create_subscription(req: func.HttpRequest) -> func.HttpResponse:
    """Graph API Change Notifications サブスクリプションを作成"""
    from functions.subscription_manager import SubscriptionManager

    try:
        manager = SubscriptionManager()
        result = await manager.create()
        return func.HttpResponse(
            json.dumps(result, default=str),
            status_code=201,
            mimetype="application/json",
        )
    except Exception as e:
        logger.exception("Failed to create subscription")
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            status_code=500,
            mimetype="application/json",
        )


# ---------------------------------------------------------------------------
# サブスクリプション更新（Timer Trigger - 毎日実行）
# ---------------------------------------------------------------------------
@app.function_name(name="RenewSubscription")
@app.timer_trigger(
    schedule="0 0 */12 * * *",  # 12時間ごと
    arg_name="timer",
    run_on_startup=False,
)
async def renew_subscription(timer: func.TimerRequest) -> None:
    """Graph APIサブスクリプションの自動更新

    サブスクリプションの最大有効期間は約3日のため、
    12時間ごとに更新を実行する。
    """
    from functions.subscription_manager import SubscriptionManager

    logger.info("Renewing Graph API subscription...")
    try:
        manager = SubscriptionManager()
        await manager.renew()
        logger.info("Subscription renewed successfully")
    except Exception:
        logger.exception("Failed to renew subscription")


# ---------------------------------------------------------------------------
# 期限切れデータクリーンアップ（Timer Trigger - 毎日3:00 JST）
# ---------------------------------------------------------------------------
@app.function_name(name="CleanupExpired")
@app.timer_trigger(
    schedule="0 0 18 * * *",  # UTC 18:00 = JST 3:00
    arg_name="timer",
    run_on_startup=False,
)
async def cleanup_expired(timer: func.TimerRequest) -> None:
    """期限切れのTransferとファイルを自動削除"""
    from functions.cleanup_timer import run_cleanup

    logger.info("Starting cleanup of expired transfers...")
    try:
        deleted_count = await run_cleanup()
        logger.info("Cleanup completed: %d transfers deleted", deleted_count)
    except Exception:
        logger.exception("Cleanup failed")
