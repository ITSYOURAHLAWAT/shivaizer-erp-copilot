from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    db_engine: str = "mysql"
    sqlite_dir: str = "./.local_dbs"
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_root_password: str = "rootpassword"
    jwt_secret: str
    jwt_expire_minutes: int = 60
    readonly_db_user: str = "erp_readonly"
    readonly_db_password: str = "readonly_pass_123"
    llm_provider: str = "mock"
    gemini_api_key: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # security: static allowlist mapping tenant_id to isolated database name
    tenant_db_map: dict[str, str] = {
        "acme": "tenant_acme",
        "globex": "tenant_globex",
    }

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, v: str) -> str:
        if not v or len(v.strip()) < 32:
            raise ValueError("JWT_SECRET must be set to a strong secret (min 32 chars)")
        return v

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
