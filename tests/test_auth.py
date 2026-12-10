import pytest
import yaml

from ska.security.auth import (
    AuthError,
    KeyStore,
    extract_key,
    generate_key,
    hash_key,
)
from tests.conftest import FIN_KEY, HR_KEY


def test_valid_key_gives_team_from_key_store(keystore):
    principal = keystore.authenticate(HR_KEY)
    assert (principal.team, principal.key_id) == ("hr", "hr-alice")
    assert keystore.authenticate(FIN_KEY).team == "finance"


@pytest.mark.parametrize("bad", [None, "", "wrong", HR_KEY + "x", HR_KEY.upper()])
def test_invalid_keys_are_rejected(keystore, bad):
    with pytest.raises(AuthError):
        keystore.authenticate(bad)


def test_generated_keys_are_unique_and_prefixed():
    a, b = generate_key(), generate_key()
    assert a != b and a.startswith("ska_") and len(a) > 40


def test_key_file_holds_only_hashes(tmp_path):
    path = tmp_path / "keys.yaml"
    raw = generate_key()
    path.write_text(
        yaml.safe_dump({"keys": [{"key_id": "k", "team": "HR", "sha256": hash_key(raw)}]})
    )
    assert raw not in path.read_text()
    store = KeyStore.from_file(path)
    assert store.authenticate(raw).team == "hr"  # team is normalised


def test_malformed_hash_does_not_crash(tmp_path):
    path = tmp_path / "keys.yaml"
    path.write_text(
        yaml.safe_dump({"keys": [{"key_id": "bad", "team": "hr", "sha256": "not-a-hash"}]})
    )
    store = KeyStore.from_file(path)
    with pytest.raises(AuthError):
        store.authenticate(HR_KEY)


def test_named_test_keys_map_to_teams(tmp_path):
    store = KeyStore.open_sqlite(tmp_path / "keys.sqlite", seed_demo=True)
    assert store.authenticate("hr_key").team == "hr"
    assert store.authenticate("finance_key").team == "finance"
    assert store.authenticate("general_key").team == "general"
    assert store.authenticate("hr_key").key_id == "hr_key"


def test_extract_key_from_headers():
    assert extract_key({"x-api-key": " abc "}) == "abc"
    assert extract_key({"authorization": "Bearer tok"}) == "tok"
    assert extract_key({"authorization": "Basic zzz"}) is None
    assert extract_key({}) is None
