import pytest

from dms_lab.cvat_api import CvatClient


@pytest.mark.parametrize(
    ("token", "scheme"),
    [("testprefix.test-personal-access-token", "Bearer"), ("a" * 40, "Token")],
)
def test_token_from_dotenv_uses_expected_scheme(monkeypatch, tmp_path, token, scheme):
    from dms_lab import cvat_api

    monkeypatch.setattr(cvat_api, "REPO_ROOT", tmp_path)
    monkeypatch.delenv("CVAT_TOKEN", raising=False)
    (tmp_path / ".env").write_text(f"CVAT_TOKEN={token}\n", encoding="utf-8")

    assert CvatClient().s.headers["Authorization"] == f"{scheme} {token}"


def test_local_credentials_still_use_basic_auth(monkeypatch):
    monkeypatch.setattr("dms_lab.cvat_api.load_credentials", lambda: {})

    client = CvatClient(host="http://localhost:8080", user="qa", password="test-password")

    assert client.s.auth == ("qa", "test-password")
    assert "Authorization" not in client.s.headers
