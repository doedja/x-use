"""Account-management tool tests: CRUD over tmp accounts.json with backups."""
import json
import logging
import stat
from pathlib import Path

import pytest

from xuse.browser.cookies import normalize_cookies
from xuse.mcp import accounts_tools
from xuse.mcp.safety import SafetyStore

from helpers import (  # noqa: F401 — imported fixtures register for this module
    accounts,
    assert_error_envelope,
    browser_factory,
    call_tool,
    config_loader,
    draft_store,
    drafts_path,
    mcp_server,
    mcp_settings,
    queue_store,
    session_pool,
)


def read_disk(loader):
    return json.loads(Path(loader.accounts_file).read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_cookie_refresh_replaces_older_inline_credentials(mcp_server, config_loader, cookie_export, isolated_config_dir):
    rows = read_disk(config_loader)
    account = rows[0]["account_id"]
    rows[0]["cookies"] = [{"name": "auth_token", "value": "old-synthetic", "secure": True}]
    Path(config_loader.accounts_file).write_text(json.dumps(rows), encoding="utf-8")
    config_loader.accounts = rows
    result = await call_tool(mcp_server, "update_account", {"account": account, "cookie_file": str(cookie_export)})
    assert result["ok"]
    updated = next(row for row in read_disk(config_loader) if row["account_id"] == account)
    assert "cookies" not in updated
    assert updated["cookie_file_path"] == f"config/{account}_cookies.json"


@pytest.fixture
def cookie_export(tmp_path):
    path = tmp_path / "cookies.json"
    path.write_text(json.dumps([
        {"name": "auth_token", "value": "secret-token", "secure": True},
        {"name": "ct0", "value": "secret-csrf", "secure": True},
    ]), encoding="utf-8")
    return path


@pytest.fixture
def isolated_config_dir(tmp_path, monkeypatch, config_loader):
    """Keep cookie copies and path resolution inside tmp_path."""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "accounts.json").write_text(Path(config_loader.accounts_file).read_text(encoding="utf-8"), encoding="utf-8")
    config_loader.accounts_file = config_dir / "accounts.json"
    monkeypatch.setattr("xuse.mcp.accounts_tools.CONFIG_DIR", config_dir)
    monkeypatch.setattr("xuse.mcp.accounts_tools.PROJECT_ROOT", tmp_path)
    return config_dir


@pytest.mark.asyncio
async def test_get_account_masks_secrets(mcp_server):
    result = await call_tool(mcp_server, "get_account", {"account": "acc1"})
    assert result["ok"] is True
    assert result["account"]["account_id"] == "acc1"
    assert "cookies" not in result["account"] and "password" not in result["account"]


@pytest.mark.asyncio
async def test_get_account_unknown_envelope(mcp_server):
    result = await call_tool(mcp_server, "get_account", {"account": "ghost"})
    assert_error_envelope(result, "ghost")


@pytest.mark.asyncio
async def test_add_account_writes_disk_and_refreshes_loader(mcp_server, config_loader, tmp_path):
    result = await call_tool(mcp_server, "add_account",
                             {"account_id": "acc3", "target_keywords": ["ai"]})
    assert result["ok"] is True
    assert [a["account_id"] for a in read_disk(config_loader)] == ["acc1", "acc2", "acc3"]
    listed = await call_tool(mcp_server, "list_accounts", {})
    assert [a["account_id"] for a in listed["accounts"]] == ["acc1", "acc2", "acc3"]
    assert len(list((tmp_path / "backups").glob("accounts-*.json"))) == 1


@pytest.mark.asyncio
async def test_add_account_rejects_duplicate(mcp_server):
    result = await call_tool(mcp_server, "add_account", {"account_id": "acc1"})
    assert_error_envelope(result, "already exists")


@pytest.mark.asyncio
async def test_add_account_rejects_unsafe_id(mcp_server):
    result = await call_tool(mcp_server, "add_account", {"account_id": "../evil"})
    assert_error_envelope(result, "Invalid account id")


@pytest.mark.asyncio
async def test_add_account_with_cookie_import(mcp_server, config_loader, cookie_export,
                                              isolated_config_dir):
    result = await call_tool(mcp_server, "add_account",
                             {"account_id": "acc3", "cookie_file": str(cookie_export)})
    assert result["ok"] is True
    entry = [a for a in read_disk(config_loader) if a["account_id"] == "acc3"][0]
    assert entry["cookie_file_path"] == "config/acc3_cookies.json"
    assert (isolated_config_dir / "acc3_cookies.json").is_file()


@pytest.mark.asyncio
async def test_add_account_rejects_invalid_cookie_file(mcp_server, tmp_path,
                                                       isolated_config_dir):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"name": "nope", "value": "x"}]), encoding="utf-8")
    result = await call_tool(mcp_server, "add_account",
                             {"account_id": "acc3", "cookie_file": str(bad)})
    assert_error_envelope(result, "validation")


@pytest.mark.asyncio
async def test_update_account_partial_and_closes_session(mcp_server, config_loader,
                                                         session_pool, browser_factory):
    await session_pool.acquire("acc1")  # open a warm session
    result = await call_tool(mcp_server, "update_account",
                             {"account": "acc1", "target_keywords": ["robotics"]})
    assert result["ok"] is True
    entry = [a for a in read_disk(config_loader) if a["account_id"] == "acc1"][0]
    assert entry["target_keywords"] == ["robotics"]
    assert browser_factory.created[0].closed is True  # warm session closed
    assert session_pool.entry_for("acc1") is None


@pytest.mark.asyncio
async def test_update_account_clear_proxy_with_empty_string(mcp_server, config_loader):
    await call_tool(mcp_server, "update_account", {"account": "acc1", "proxy": "http://h:1"})
    result = await call_tool(mcp_server, "update_account", {"account": "acc1", "proxy": ""})
    assert result["ok"] is True
    entry = [a for a in read_disk(config_loader) if a["account_id"] == "acc1"][0]
    assert "proxy" not in entry


@pytest.fixture
def remote_cookies():
    return [
        {"name": "auth_token", "value": "private-login", "domain": ".x.com", "path": "/",
         "secure": True, "httpOnly": True, "sameSite": "no_restriction", "expirationDate": 4102444800},
        {"name": "ct0", "value": "private-csrf", "domain": "x.com", "path": "/",
         "secure": True, "httpOnly": False, "sameSite": "lax", "expires": -1},
    ]


@pytest.fixture
def imported_files(monkeypatch):
    """Observe the private source while the real file importer has access to it."""
    files = []
    original = accounts_tools._import_cookies

    def observe(account, cookie_file, **kwargs):
        source = Path(cookie_file)
        files.append((source, stat.S_IMODE(source.stat().st_mode)))
        return original(account, cookie_file, **kwargs)

    monkeypatch.setattr(accounts_tools, "_import_cookies", observe)
    yield files
    for path, mode in files:
        assert mode == 0o600
        assert not path.exists()


@pytest.mark.asyncio
async def test_import_account_cookies_refreshes_only_session(
        mcp_server, config_loader, isolated_config_dir, remote_cookies, imported_files,
        session_pool, draft_store, caplog):
    await session_pool.acquire("acc1")
    rows = read_disk(config_loader)
    rows[0].update(is_active=False, cookies=[{"name": "auth_token", "value": "private-old"}])
    config_loader.accounts_file.write_text(json.dumps(rows), encoding="utf-8")
    config_loader.accounts = rows
    safety = SafetyStore(isolated_config_dir / "safety.sqlite3", clock=lambda: 1700000000)
    mcp_server.xuse_ctx.safety_store = safety
    safety.reserve("acc1", "read")
    safety.pause("acc1", "session_expired")
    before = safety.status("acc1")
    draft = draft_store.create("acc1", "post_tweet", {"text": "test"}, "test")
    cookies = remote_cookies + [
        {"name": "kept_optional", "value": "private-optional", "domain": ".x.com"},
        {"name": "auth_multi", "value": "private-multi", "domain": ".x.com", "secure": True},
        {"name": "legacy", "value": "private-legacy", "domain": ".twitter.com"},
    ]
    caplog.set_level(logging.DEBUG)
    result = await call_tool(mcp_server, "import_account_cookies", {"account": "acc1", "cookies": cookies})

    assert result["ok"] and len(imported_files) == 1
    assert result["skipped_cookie_count"] == 2
    assert {item["name"] for item in result["skipped_cookies"]} == {"legacy", "auth_multi"}
    assert "private-" not in json.dumps(result) + caplog.text
    remaining = json.dumps({k: v for k, v in result.items() if k != "skipped_cookies"})
    for cookie in cookies:
        assert cookie["name"] not in remaining
    dest = isolated_config_dir / "acc1_cookies.json"
    assert json.loads(dest.read_text(encoding="utf-8")) == normalize_cookies(cookies[:3])
    rows[0].pop("cookies")
    rows[0]["cookie_file_path"] = "config/acc1_cookies.json"
    assert read_disk(config_loader) == config_loader.accounts == rows
    assert session_pool.entry_for("acc1") is None
    assert safety.status("acc1") == before
    assert draft_store.list("pending") == [draft]


@pytest.mark.asyncio
async def test_import_account_cookies_accepts_exact_limits(mcp_server, isolated_config_dir, remote_cookies):
    cookies = remote_cookies + [
        {"name": f"extra{i}", "domain": ".x.com", "value": "optional"} for i in range(198)
    ]
    cookies[0]["metadata"] = ""
    size = len(json.dumps(cookies, separators=(",", ":")).encode())
    cookies[0]["metadata"] = "a" * (65536 - size)
    result = await call_tool(mcp_server, "import_account_cookies", {"account": "acc1", "cookies": cookies})
    assert result["ok"] and "skipped_cookies" not in result


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["missing_auth", "missing_csrf", "insecure", "foreign", "count", "bytes"])
async def test_import_account_cookies_refuses_invalid_export_without_disclosure(
        mcp_server, config_loader, isolated_config_dir, remote_cookies, imported_files, caplog, case):
    cookies = remote_cookies
    if case == "missing_auth":
        cookies.pop(0)
    elif case == "missing_csrf":
        cookies.pop()
    elif case == "insecure":
        cookies[0]["secure"] = False
    elif case == "foreign":
        cookies.append({"name": "foreign", "domain": "x.com.evil.test", "value": "private-foreign"})
    elif case == "count":
        cookies.extend({"name": f"extra{i}", "domain": ".x.com", "value": "private-extra"} for i in range(199))
    elif case == "bytes":
        cookies[0]["metadata"] = "界" * 22000
    dest = isolated_config_dir / "acc1_cookies.json"
    dest.write_bytes(b"previous")
    previous = read_disk(config_loader)
    caplog.set_level(logging.DEBUG)
    result = await call_tool(mcp_server, "import_account_cookies", {"account": "acc1", "cookies": cookies})
    error = assert_error_envelope(result)
    assert len(error["message"].splitlines()) == 1
    assert "private-" not in json.dumps(result) + caplog.text
    for name in ("auth_token", "ct0", "foreign"):
        assert name not in json.dumps(result)
    assert len(imported_files) == (0 if case in ("foreign", "count", "bytes") else 1)
    assert dest.read_bytes() == b"previous"
    assert read_disk(config_loader) == previous


@pytest.mark.asyncio
async def test_import_account_cookies_rolls_back_on_stale_config(
        mcp_server, config_loader, isolated_config_dir, remote_cookies, imported_files, caplog):
    dest = isolated_config_dir / "acc1_cookies.json"
    dest.write_bytes(b"previous")
    config_loader.accounts_file.write_text("[]", encoding="utf-8")
    caplog.set_level(logging.DEBUG)
    result = await call_tool(mcp_server, "import_account_cookies", {"account": "acc1", "cookies": remote_cookies})
    assert_error_envelope(result, "no longer exists")
    assert len(imported_files) == 1
    assert dest.read_bytes() == b"previous"
    assert not list(isolated_config_dir.glob(".acc1_cookies-*"))
    assert "private-" not in json.dumps(result) + caplog.text


@pytest.mark.asyncio
async def test_set_account_active_toggles(mcp_server, config_loader):
    result = await call_tool(mcp_server, "set_account_active",
                             {"account": "acc1", "active": False})
    assert result["ok"] is True and result["is_active"] is False
    entry = [a for a in read_disk(config_loader) if a["account_id"] == "acc1"][0]
    assert entry["is_active"] is False


@pytest.mark.asyncio
async def test_remove_account_requires_confirm(mcp_server):
    result = await call_tool(mcp_server, "remove_account", {"account": "acc1"})
    assert_error_envelope(result, "confirm=true")


@pytest.mark.asyncio
async def test_remove_account_removes_and_refreshes(mcp_server, config_loader):
    result = await call_tool(mcp_server, "remove_account",
                             {"account": "acc1", "confirm": True})
    assert result["ok"] is True and result["removed"] is True
    assert [a["account_id"] for a in read_disk(config_loader)] == ["acc2"]
    listed = await call_tool(mcp_server, "list_accounts", {})
    assert [a["account_id"] for a in listed["accounts"]] == ["acc2"]


@pytest.mark.asyncio
async def test_add_account_cookie_source_already_at_convention_path(
    mcp_server, config_loader, isolated_config_dir
):
    """Regression (found in live testing): when the cookie export already
    sits at config/<account_id>_cookies.json, the import must use it in
    place — shutil.copyfile onto itself raises SameFileError."""
    convention = isolated_config_dir / "acc3_cookies.json"
    convention.write_text(json.dumps([
        {"name": "auth_token", "value": "secret-token", "secure": True},
        {"name": "ct0", "value": "secret-csrf", "secure": True},
    ]), encoding="utf-8")
    result = await call_tool(mcp_server, "add_account",
                             {"account_id": "acc3", "cookie_file": str(convention)})
    assert result["ok"] is True
    entry = [a for a in read_disk(config_loader) if a["account_id"] == "acc3"][0]
    assert entry["cookie_file_path"] == "config/acc3_cookies.json"
    assert convention.is_file()
