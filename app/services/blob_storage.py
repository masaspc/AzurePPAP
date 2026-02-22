"""Azure Blob Storage ファイル管理サービス"""

import logging
import uuid

from azure.storage.blob.aio import BlobServiceClient
from cryptography.fernet import Fernet

from app.config import settings

logger = logging.getLogger(__name__)


class BlobStorageManager:
    """Azure Blob Storageでのファイル暗号化保管と復号を管理"""

    def __init__(self) -> None:
        if not settings.encryption_key:
            raise ValueError("ENCRYPTION_KEY is not configured")
        self.fernet = Fernet(settings.encryption_key.encode())
        self.container_name = settings.azure_storage_container_name

    def _get_blob_service_client(self) -> BlobServiceClient:
        return BlobServiceClient.from_connection_string(
            settings.azure_storage_connection_string
        )

    async def store_file(
        self, file_data: bytes, original_filename: str
    ) -> tuple[str, int]:
        """ファイルを暗号化してBlob Storageに保管する

        Returns:
            tuple[str, int]: (Blob名, 元ファイルサイズ)
        """
        file_size = len(file_data)
        max_size = settings.max_file_size_mb * 1024 * 1024
        if file_size > max_size:
            raise ValueError(
                f"File size {file_size} exceeds maximum {settings.max_file_size_mb}MB"
            )

        encrypted_data = self.fernet.encrypt(file_data)
        blob_name = f"{uuid.uuid4().hex}_{original_filename}.enc"

        async with self._get_blob_service_client() as client:
            container_client = client.get_container_client(self.container_name)
            blob_client = container_client.get_blob_client(blob_name)
            await blob_client.upload_blob(encrypted_data, overwrite=True)

        logger.info("Stored file %s (%d bytes) to Blob Storage", blob_name, file_size)
        return blob_name, file_size

    async def retrieve_file(self, blob_name: str) -> bytes:
        """暗号化ファイルをBlob Storageから取得して復号する"""
        async with self._get_blob_service_client() as client:
            container_client = client.get_container_client(self.container_name)
            blob_client = container_client.get_blob_client(blob_name)
            download = await blob_client.download_blob()
            encrypted_data = await download.readall()

        return self.fernet.decrypt(encrypted_data)

    async def delete_file(self, blob_name: str) -> bool:
        """Blob Storageからファイルを削除する"""
        async with self._get_blob_service_client() as client:
            container_client = client.get_container_client(self.container_name)
            blob_client = container_client.get_blob_client(blob_name)
            try:
                await blob_client.delete_blob()
                return True
            except Exception:
                logger.warning("Failed to delete blob: %s", blob_name)
                return False

    async def get_storage_usage_mb(self) -> float:
        """Blob Storageのコンテナ内の合計サイズをMBで返す"""
        total_size = 0
        async with self._get_blob_service_client() as client:
            container_client = client.get_container_client(self.container_name)
            async for blob in container_client.list_blobs():
                total_size += blob.size or 0
        return total_size / (1024 * 1024)
