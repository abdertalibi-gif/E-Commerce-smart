import hmac
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings

bearer_scheme = HTTPBearer(auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def is_scraper_auth_required(settings: Settings) -> bool:
    configured_key = settings.scraper_api_key.strip()
    env_name = settings.app_env.strip().lower()
    if configured_key:
        return True
    return env_name in ("test", "production")


def require_scraper_auth(
    bearer: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    x_api_key: str | None = Security(api_key_header),
    settings: Settings = Depends(get_settings),
) -> str:
    """
    Protège les endpoints sensibles en production/test ou lorsque SCRAPER_API_KEY est définie.
    En mode développement local sans SCRAPER_API_KEY configurée, autorise l'exécution directe.
    """
    configured_key = settings.scraper_api_key.strip()
    if not configured_key:
        if settings.app_env.strip().lower() not in ("test", "production"):
            return "local_development"
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "SCRAPER_API_KEY n'est pas configurée côté serveur. "
                "Définissez la variable d'environnement SCRAPER_API_KEY pour autoriser le déclenchement."
            ),
        )

    provided = bearer.credentials if bearer else (x_api_key or "")
    if not provided or not hmac.compare_digest(
        provided.encode("utf-8"), configured_key.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentification requise ou clé API invalide pour lancer une collecte.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return "authorized"
