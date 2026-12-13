from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DEPLOY_ENV: str = "local"  # "local" or "aws"
    CLOUDFRONT_DATA_URL: str = ""  # Only used for AWS deployments, can be left empty for local development
    S3_DATA_BUCKET: str = ""  # Only used for AWS deployments, can be left empty for local development
    # 全データセットの親ディレクトリ（コンテナ内の固定パス）。
    # 個々のデータセット / マップセットの位置は datasets.dataroot / map_sets.dataroot が
    # この直下からの相対パスで持つ（例: DATA_ROOT/nuscenes, DATA_ROOT/maps1）。
    # ここにホスト側のパスが入ることは無い。ホスト側のどこをマウントするかは
    # docker-compose の HOST_DATA_ROOT が決め、コンテナ内は常に /data に見える。
    # local 環境専用（aws 環境では S3_DATA_BUCKET 側を使うため参照されない）。
    DATA_ROOT: str = "/data"
    CORS_ORIGINS: list[str] = ["*"]
    DB_ECHO: bool = False
    APP_CONFIG_PATH: str = "/app/config/settings.yml"

    POSTGRES_HOST:     str = "db"
    POSTGRES_PORT:     str = "5432"
    POSTGRES_DB:       str
    POSTGRES_USER:     str
    POSTGRES_PASSWORD: str
    @model_validator(mode="after")
    def build_database_url(self) -> "Settings":
        ssl_suffix = "?ssl=require" if self.DEPLOY_ENV == "aws" else ""
        self.DATABASE_URL = (
            f"postgresql+asyncpg://"
            f"{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}"
            f"/{self.POSTGRES_DB}"
            f"{ssl_suffix}"
        )
        return self

    DATABASE_URL: str = ""

settings = Settings()
