# Who may use the API. People sign in with Cognito and send its token. Scripts send the API key.
# With neither set (your own machine), it's open.
import logging
import os
import secrets
from functools import cache

import jwt
from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

log = logging.getLogger("devpilot.auth")


@cache
def cognito_keys(issuer: str) -> jwt.PyJWKClient:
    # Cognito's public keys. It signs tokens with the private ones, which never leave AWS. Kept for an hour.
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", lifespan=3600, timeout=5)


def check_token(token: str, issuer: str):
    try:
        key = cognito_keys(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token, key,
            algorithms=["RS256"],  # fixed here: the token must not choose how it's checked
            issuer=issuer,
            options={"require": ["exp", "iss"], "verify_aud": False},  # Cognito's access tokens have no "aud"...
        )
    except jwt.PyJWKClientConnectionError:
        log.exception("Cognito's keys could not be read")
        raise HTTPException(503, "Your sign-in can't be checked right now, try again in a minute")
    except jwt.PyJWTError:
        raise HTTPException(401, "Your sign-in has ended")
    # ...they name the app in "client_id". An ID token says who somebody is, but doesn't give access.
    if claims.get("token_use") != "access" or claims.get("client_id") != os.environ["COGNITO_CLIENT_ID"]:
        raise HTTPException(401, "This token is not for DevPilot")


def check_access(
    bearer: HTTPAuthorizationCredentials | None = Security(HTTPBearer(auto_error=False)),
    key: str | None = Security(APIKeyHeader(name="X-API-Key", auto_error=False)),
):
    # Every run costs money, so the public server lets nobody in without one of the two.
    issuer, expected = os.getenv("COGNITO_ISSUER"), os.getenv("API_KEY")
    if not issuer and not expected:
        return
    if issuer and bearer:
        return check_token(bearer.credentials, issuer)
    if expected and secrets.compare_digest((key or "").encode(), expected.encode()):
        return
    raise HTTPException(401, "Sign in first" if issuer else "Send your key in the X-API-Key header")


def sign_in_settings() -> dict | None:
    """What the web page needs to send people to the sign-in page. Nothing here is secret."""
    if not os.getenv("COGNITO_ISSUER"):
        return None
    return {
        "authority": os.environ["COGNITO_ISSUER"],
        "client_id": os.environ["COGNITO_CLIENT_ID"],
        "domain": os.environ["COGNITO_DOMAIN"],
    }
