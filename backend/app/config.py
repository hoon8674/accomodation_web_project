from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BASE_DIR / ".env"


def load_backend_environment(env_file: Path = ENV_FILE) -> None:
    load_dotenv(dotenv_path=env_file, override=False)


load_backend_environment()
