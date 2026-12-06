from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    tracker_data_dir: Path = Path("data")
    tracker_db_url: str | None = None
    tracker_managers: str = ""
    tracker_write_header: str = "X-Tracker-Write"
    tracker_dev_mode: bool = False
    tracker_allowed_origins: str = ""
    dev_user: str = "local-manager"

    caii_base_url: str = ""
    caii_model: str = ""
    caii_embed_base_url: str = ""
    caii_embed_model: str = ""
    caii_jwt_path: Path = Path("/tmp/jwt")
    caii_ca_bundle: str | None = None
    cdp_token: str | None = None
    caii_max_concurrency: int = 4

    cdsw_app_port: int = 4187

    # Optional live monitoring add-on (app/monitor). Off by default: the app is unchanged while it is off.
    tracker_live_monitoring: bool = False
    tracker_live_demo: str = "auto"  # auto: demo pipelines when no cluster sources are set; on; off

    @property
    def database_url(self) -> str:
        if self.tracker_db_url:
            return self.tracker_db_url
        self.tracker_data_dir.mkdir(parents=True, exist_ok=True)
        db_path = self.tracker_data_dir / "tracker.db"
        return f"sqlite:///{db_path.resolve()}"

    @property
    def manager_set(self) -> set[str]:
        return {u.strip().lower() for u in self.tracker_managers.split(",") if u.strip()}

    @property
    def allowed_origins(self) -> set[str]:
        return {o.strip().lower().rstrip("/") for o in self.tracker_allowed_origins.split(",") if o.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
