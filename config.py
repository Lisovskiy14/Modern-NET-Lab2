import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppConfig:
    ssh_host: str
    ssh_port: int
    ssh_user: str
    ssh_alias: str
    ssh_key_path: str
    compose_project: str
    proxy_url: str
    proxy_service: str = "proxy"
    ssh_timeout: int = 10
    http_timeout: int = 5


def load_config() -> AppConfig:
    default_key = str(Path.home() / ".ssh" / "id_ed25519_lab2")

    return AppConfig(
        ssh_host=os.getenv("LAB2_SSH_HOST", "127.0.0.1"),
        ssh_port=int(os.getenv("LAB2_SSH_PORT", "2222")),
        ssh_user=os.getenv("LAB2_SSH_USER", "nazar"),
        ssh_alias=os.getenv("LAB2_SSH_ALIAS", "lab2-vm"),
        ssh_key_path=os.getenv("LAB2_SSH_KEY", default_key),
        compose_project=os.getenv("LAB2_PROJECT", "lab1"),
        proxy_url=os.getenv("LAB2_PROXY_URL", "http://127.0.0.1:8080/"),
        proxy_service=os.getenv("LAB2_PROXY_SERVICE", "proxy")
    )