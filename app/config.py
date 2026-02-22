"""アプリケーション設定管理（Azure版）"""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """環境変数から読み込む設定"""

    # アプリケーション
    app_name: str = "Secure Download"
    app_env: str = "production"
    app_secret_key: str = "change-me-in-production"
    app_debug: bool = False
    portal_domain: str = "download.example.com"

    # データベース（Azure Database for PostgreSQL Flexible Server）
    database_url: str = "postgresql+asyncpg://app_user:password@localhost:5432/secure_download"
    database_url_sync: str = "postgresql://app_user:password@localhost:5432/secure_download"

    # Azure Blob Storage
    azure_storage_connection_string: str = ""
    azure_storage_container_name: str = "secure-files"

    # ファイル暗号化
    encryption_key: str = ""

    # Microsoft Graph API
    azure_tenant_id: str = ""
    azure_client_id: str = ""
    azure_client_secret: str = ""
    graph_sender_email: str = "noreply@example.com"

    # Graph API メール処理用
    graph_processor_mailbox: str = "ppap-processor@example.com"

    # Entra ID認証
    entra_client_id: str = ""
    entra_client_secret: str = ""
    entra_redirect_uri: str = "https://download.example.com/auth/callback"
    admin_group_id: str = ""

    # メール処理
    max_file_size_mb: int = 50
    download_expiry_days: int = 30
    max_downloads: int = 10
    auth_code_expiry_minutes: int = 10
    auth_code_max_attempts: int = 5
    session_expiry_days: int = 14
    rate_limit_per_minute: int = 30

    # Azure Monitor
    applicationinsights_connection_string: str = ""

    # 監視
    teams_webhook_url: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
