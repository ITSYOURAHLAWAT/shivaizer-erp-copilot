from typing import Optional

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    db_engine: str = "mysql"
    sqlite_dir: str = "./.local_dbs"
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    control_db_user: str = "erp_control"
    control_db_password: Optional[str] = None
    jwt_secret: str
    jwt_expire_minutes: int = 60
    readonly_db_user_prefix: str = "erp_ro_"
    readonly_db_password: Optional[str] = None
    llm_provider: str = "mock"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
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

    @model_validator(mode="after")
    def validate_mysql_credentials(self) -> "Settings":
        if self.db_engine.lower() == "mysql":
            if not self.control_db_password or not self.control_db_password.strip():
                raise ValueError("CONTROL_DB_PASSWORD must be set when DB_ENGINE=mysql")
            if not self.readonly_db_password or not self.readonly_db_password.strip():
                raise ValueError("READONLY_DB_PASSWORD must be set when DB_ENGINE=mysql")
        return self

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
