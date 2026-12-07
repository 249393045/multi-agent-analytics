from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录 = config.py 往上两级
ROOT_DIR = Path(__file__).parent.parent.parent
ENV_FILE = ROOT_DIR / ".env"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ENV_FILE))

    database_url: str
    redis_url: str = "redis://127.0.0.1:6379/0"
    deepseek_api_key: str
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"

settings = Settings()