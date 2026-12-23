import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

from app import auth
from app.main import app

ISSUER = "https://cognito-idp.ap-south-1.amazonaws.com/pool"
OUR_KEY, OTHER_KEY = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


class FakeKeys:
    def get_signing_key_from_jwt(self, token):
        jwt.get_unverified_header(token)  # the real one reads the header too, and refuses what isn't a token
        return OUR_KEY.public_key()


@pytest.fixture(autouse=True)
def cognito(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.setenv("COGNITO_ISSUER", ISSUER)
    monkeypatch.setenv("COGNITO_CLIENT_ID", "web")
    monkeypatch.setenv("COGNITO_DOMAIN", "https://login.example")
    monkeypatch.setattr(auth, "cognito_keys", lambda issuer: FakeKeys())


def token(key=OUR_KEY, algorithm="RS256", **changes):
    claims = {"iss": ISSUER, "client_id": "web", "token_use": "access", "exp": time.time() + 60} | changes
    return jwt.encode({name: value for name, value in claims.items() if value is not None}, key, algorithm)


def status(sent=None, key=None):
    try:
        auth.check_access(HTTPAuthorizationCredentials(scheme="Bearer", credentials=sent) if sent else None, key)
        return 200
    except HTTPException as error:
        return error.status_code


def test_a_good_token_is_accepted():
    assert status(token()) == 200


@pytest.mark.parametrize("bad", [
    None,
    "not a token",
    token(key=OTHER_KEY),
    token(key=None, algorithm="none"),
    token(exp=time.time() - 60),
    token(exp=None),
    token(iss="https://cognito-idp.ap-south-1.amazonaws.com/other-pool"),
    token(client_id="other-app"),
    token(token_use="id"),
], ids=["none", "garbage", "forged", "unsigned", "expired", "endless", "other-pool", "other-app", "id-token"])
def test_anything_else_is_refused(bad):
    assert status(bad) == 401


def test_scripts_can_still_use_the_key(monkeypatch):
    assert status(key="right") == 401  # no key is set, so none is right
    monkeypatch.setenv("API_KEY", "right")
    assert status(key="right") == 200
    assert status(key="wrong") == 401
    assert status(token(key=OTHER_KEY), key="right") == 401  # a bad token isn't saved by a key


def test_the_page_learns_where_to_sign_in(monkeypatch):
    client = TestClient(app)  # without "with", so it needs no database
    assert client.get("/config").json()["sign_in"] == {
        "authority": ISSUER, "client_id": "web", "domain": "https://login.example",
    }
    assert client.post("/runs", json={"task": "t", "code": "c"}).status_code == 401
    monkeypatch.delenv("COGNITO_ISSUER")
    assert client.get("/config").json() == {"sign_in": None}


def test_no_route_is_open_by_accident():
    # A new route without the check would let strangers spend money, so it has to be added here on purpose.
    needs = {route.path: [d.call for d in route.dependant.dependencies] for route in app.routes if isinstance(route, APIRoute)}
    assert {path for path, checks in needs.items() if auth.check_access not in checks} == {"/health", "/config"}
