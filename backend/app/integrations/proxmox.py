import json
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from backend.app.core.config import Settings


class ProxmoxError(Exception):
    pass


def configured(settings: Settings) -> bool:
    return bool(settings.pve_url and settings.pve_token_id and settings.pve_token_secret)


def get_cluster_resources(settings: Settings, resource_type: str) -> list[dict[str, object]]:
    if not configured(settings):
        raise ProxmoxError("Proxmox integration is not configured")
    if resource_type not in {"node", "vm"}:
        raise ProxmoxError("Unsupported Proxmox resource type")

    query = urlencode({"type": resource_type})
    url = f"{settings.pve_url.rstrip('/')}/api2/json/cluster/resources?{query}"
    token_secret = settings.pve_token_secret.get_secret_value()
    request = Request(
        url,
        headers={
            "Authorization": f"PVEAPIToken={settings.pve_token_id}={token_secret}",
            "Accept": "application/json",
        },
        method="GET",
    )
    context = ssl.create_default_context() if settings.pve_verify_tls else ssl._create_unverified_context()
    try:
        with urlopen(request, timeout=settings.pve_timeout_seconds, context=context) as response:
            payload = json.loads(response.read())
    except HTTPError as exc:
        raise ProxmoxError(f"Proxmox returned HTTP {exc.code}") from None
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        raise ProxmoxError("Could not read Proxmox API response") from None

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ProxmoxError("Unexpected Proxmox API response")
    return [item for item in data if isinstance(item, dict)]
