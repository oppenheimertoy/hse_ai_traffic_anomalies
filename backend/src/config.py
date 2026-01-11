from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    DEVELOP: bool = True

    POSTGRES_HOST: str
    POSTGRES_PORT: int
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str

    MINIO_ENDPOINT: str
    MINIO_ACCESS_KEY: str
    MINIO_SECRET_KEY: str

    JWT_PRIVATE_KEY: str = ""
    JWT_PUBLIC_KEY: str = ""
    JWT_ALGORITHM: str
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int
    # JWT_CERTIFICATE_URL: str
    
    DEFAULT_MODELS_PATH: str = "default_models"
    DEFAULT_MODELS: list[str] = ["isolation_forest"]
    DEFAULT_WINDOW_SIZE: int = 10
    DEFAULT_TARGET_COLUMN: str = "packet_count"
    DEFAULT_CONTAMINATION: float = 0.05

    model_config = SettingsConfigDict(env_nested_delimiter="__", env_file=".env")


CONFIG = Config()
