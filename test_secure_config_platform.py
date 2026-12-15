"""secure_config must import on every platform.

Regression: the module used to call ctypes.WinDLL at import time, so on
Linux/macOS importing it raised AttributeError. Because the package
__init__ imports nodes.py, which imports secure_config, the whole node
package failed to load on non-Windows ComfyUI installs.
"""

import pytest

import secure_config


def test_module_imports_and_locked_profile_works_everywhere():
    profile = secure_config.load_locked_service_profile()
    assert profile["origin"] == "https://ai.xhcyai.org"
    assert profile["routes"]["balance"].startswith("/")
    assert secure_config.load_locked_service_origin() == profile["origin"]


def test_dpapi_functions_degrade_with_readable_error_off_windows(monkeypatch):
    monkeypatch.setattr(secure_config, "IS_WINDOWS", False)
    monkeypatch.setattr(secure_config, "_dpapi", None)
    for call in (
        secure_config.load_config,
        secure_config.configure_interactively,
        lambda: secure_config._protect(b"secret"),
        lambda: secure_config._unprotect(b"secret"),
    ):
        with pytest.raises(secure_config.ConfigError, match="仅支持 Windows"):
            call()


def test_credentials_fallback_stays_empty_off_windows(monkeypatch):
    import xhcy_credentials

    monkeypatch.setattr(secure_config, "IS_WINDOWS", False)
    assert xhcy_credentials.load_stored_config() == {}
