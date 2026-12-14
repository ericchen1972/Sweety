from __future__ import annotations

import json
from pathlib import Path
import tomllib

from sweety_app import config


ROOT = Path(__file__).resolve().parents[3]
DESKTOP_DIR = ROOT / "app" / "desktop"
FRONTEND_DIR = ROOT / "app" / "frontend"


def test_release_version_is_2_0_6_across_product_surfaces():
    pyproject = tomllib.loads((DESKTOP_DIR / "pyproject.toml").read_text())
    frontend_package = json.loads((FRONTEND_DIR / "package.json").read_text())
    frontend_lock = json.loads((FRONTEND_DIR / "package-lock.json").read_text())
    spec = (DESKTOP_DIR / "Sweety.spec").read_text()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    windows_deploy = (ROOT / "app" / "tools" / "deploy_windows_release.php").read_text()

    assert config.APP_VERSION == "2.0.6"
    assert pyproject["project"]["version"] == "2.0.6"
    assert frontend_package["version"] == "2.0.6"
    assert frontend_lock["version"] == "2.0.6"
    assert frontend_lock["packages"][""]["version"] == "2.0.6"
    assert '"CFBundleShortVersionString": "2.0.6"' in spec
    assert '"CFBundleVersion": "206"' in spec
    assert "目前版本：`2.0.6`" in readme
    manifest = json.loads((ROOT / "web" / "sweety-update.json").read_text())
    filename = manifest["platforms"]["windows"]["downloadUrl"].rsplit("/", 1)[1]
    assert filename.startswith("Sweety-Windows-Setup-2.0.6-") and filename.endswith(".exe")
    assert filename in windows_deploy
    assert "/dist/Sweety-Windows-Setup.exe" in windows_deploy


def test_setup_describes_chatgpt_allowance():
    from sweety_app.startup_text import startup_copy
    assert startup_copy("zh-TW")["codex_hint"] == "如果您有安裝 ChatGPT 桌面版，即可使用 ChatGPT 訂閱或免費額度，無需輸入 API 金鑰。"
    for locale in ("zh-TW", "en", "ja"):
        assert "ChatGPT" in startup_copy(locale)["codex_hint"]
        assert "API" in startup_copy(locale)["codex_hint"]
