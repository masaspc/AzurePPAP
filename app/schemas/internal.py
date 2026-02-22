"""内部API用スキーマ"""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """ヘルスチェックレスポンス"""
    status: str
    database: str
    storage: str
    version: str = "1.0.0"
