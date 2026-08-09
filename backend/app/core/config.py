from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    database_url: str = "postgresql+psycopg://doctask:doctask@localhost:5433/doctask"
    watched_inbox_dir: str = "../data/watched_inbox"
    env: str = "development"
    use_fake_llm: bool = False

    class Config:
        env_file = ".env"


settings = Settings()
