"""The published Git setup scripts must stay safe, idempotent and documented."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "website" / "public" / "setup-git.sh"
POWERSHELL = ROOT / "website" / "public" / "setup-git.ps1"
WRAPPER = ROOT / "gateway" / "configure-gcm.sh"
SITE = "https://devops.test"


def environment(tmp_path, bin_name="bin"):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    bin_dir = tmp_path / bin_name
    bin_dir.mkdir(exist_ok=True)
    gcm = bin_dir / "git-credential-manager"
    gcm.write_text("#!/bin/sh\nexit 0\n")
    gcm.chmod(0o755)
    git = shutil.which("git")
    assert git is not None
    path = os.pathsep.join([str(bin_dir), str(Path(git).parent), "/usr/bin", "/bin"])
    return gcm, {
        "HOME": str(home),
        "PATH": path,
        "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        # The tests pin HOME and the global file, so the root guard is not needed.
        "DEVOPS_ALLOW_ROOT": "1",
        "GCM_PATH": "",
        "DEVOPS_HOST": "",
        "GCM_CREDENTIAL_STORE": "",
    }


def run_script(tmp_path, *arguments, script=SCRIPT, bin_name="bin"):
    gcm, env = environment(tmp_path, bin_name)
    result = subprocess.run(
        ["sh", str(script), *arguments], env=env, capture_output=True, text=True
    )
    return result, gcm, env


def values(env, key):
    path = Path(env["GIT_CONFIG_GLOBAL"])
    if not path.exists():
        return []
    result = subprocess.run(
        ["git", "config", "--file", str(path), "--get-all", key],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode in {0, 1}, result.stderr
    return result.stdout.splitlines() if result.returncode == 0 else []


def value(env, key):
    entries = values(env, key)
    return entries[0] if entries else ""


def test_shell_script_is_posix_and_network_free():
    assert subprocess.run(["sh", "-n", str(SCRIPT)]).returncode == 0
    source = SCRIPT.read_text()
    assert "curl" not in source and "wget" not in source
    assert "set -eu" in source


def test_dry_run_prints_commands_without_writing(tmp_path):
    result, _, env = run_script(tmp_path, "--dry-run", "--host", SITE)
    assert result.returncode == 0, result.stderr
    assert f"git config --global credential.{SITE}.oauthClientId devops-gcm" in result.stdout
    assert "--dry-run：以上命令未执行" in result.stdout
    assert not Path(env["GIT_CONFIG_GLOBAL"]).exists()


def test_desktop_mode_writes_browser_oauth_without_touching_the_helper(tmp_path):
    result, _, env = run_script(tmp_path, "--desktop", SITE)
    assert result.returncode == 0, result.stderr
    assert value(env, f"credential.{SITE}.provider") == "generic"
    assert value(env, f"credential.{SITE}.oauthAuthorizeEndpoint") == "/oauth/authorize"
    assert value(env, f"credential.{SITE}.oauthTokenEndpoint") == "/oauth/token"
    assert value(env, f"credential.{SITE}.oauthRedirectUri") == "http://127.0.0.1"
    assert value(env, f"credential.{SITE}.oauthScopes") == "git:read git:write"
    assert value(env, f"credential.{SITE}.oauthDefaultUserName") == "oauth2"
    assert value(env, f"credential.{SITE}.oauthUseClientAuthHeader") == "false"
    assert value(env, f"credential.{SITE}.oauthAuthModes") == "browser"
    assert values(env, f"credential.{SITE}.oauthDeviceEndpoint") == []
    assert values(env, "credential.credentialStore") == []
    assert values(env, f"credential.{SITE}.helper") == []
    assert "已跳过 credential helper" in result.stdout


def test_headless_mode_uses_device_code_and_resets_the_helper(tmp_path):
    result, gcm, env = run_script(tmp_path, "--headless", SITE)
    assert result.returncode == 0, result.stderr
    assert value(env, f"credential.{SITE}.oauthAuthModes") == "devicecode"
    assert value(env, f"credential.{SITE}.oauthDeviceEndpoint") == "/oauth/device/code"
    assert value(env, "credential.credentialStore") == "plaintext"
    # The blank entry drops helpers inherited from the system, then GCM is added.
    assert values(env, f"credential.{SITE}.helper") == ["", str(gcm)]
    assert "无桌面会话（设备码）" in result.stdout


def test_helper_path_with_spaces_is_quoted_for_git(tmp_path):
    result, gcm, env = run_script(tmp_path, "--headless", SITE, bin_name="bin dir")
    assert result.returncode == 0, result.stderr
    assert values(env, f"credential.{SITE}.helper") == ["", f'!"{gcm}"']


def test_osxkeychain_inheritance_warns_about_docker_login(tmp_path):
    _, env = environment(tmp_path)
    Path(env["GIT_CONFIG_GLOBAL"]).write_text("[credential]\n\thelper = osxkeychain\n")
    result = subprocess.run(
        ["sh", str(SCRIPT), "--no-helper", SITE], env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    # Still no per-host helper: the macOS system default would take over.
    assert values(env, f"credential.{SITE}.helper") == []
    assert "osxkeychain" in result.stderr
    assert "docker login" in result.stderr
    # Adding store alone does not drop the inherited helper: git approves to all of them.
    assert f"--replace-all credential.{SITE}.helper ''" in result.stderr
    assert f"--add credential.{SITE}.helper store" in result.stderr


def test_store_without_reset_still_warns_about_osxkeychain(tmp_path):
    _, env = environment(tmp_path)
    Path(env["GIT_CONFIG_GLOBAL"]).write_text(
        f'[credential]\n\thelper = osxkeychain\n[credential "{SITE}"]\n\thelper = store\n'
    )
    result = subprocess.run(
        ["sh", str(SCRIPT), "--no-helper", SITE], env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert values(env, f"credential.{SITE}.helper") == ["store"]
    assert "osxkeychain" in result.stderr


def test_empty_helper_reset_drops_inherited_osxkeychain(tmp_path):
    _, env = environment(tmp_path)
    Path(env["GIT_CONFIG_GLOBAL"]).write_text(
        f"[credential]\n\thelper = osxkeychain\n"
        f'[credential "{SITE}"]\n\thelper =\n\thelper = store\n'
    )
    result = subprocess.run(
        ["sh", str(SCRIPT), "--no-helper", SITE], env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert values(env, f"credential.{SITE}.helper") == ["", "store"]
    assert "osxkeychain" not in result.stderr


def test_written_helper_silences_the_osxkeychain_warning(tmp_path):
    _, env = environment(tmp_path)
    Path(env["GIT_CONFIG_GLOBAL"]).write_text("[credential]\n\thelper = osxkeychain\n")
    result = subprocess.run(
        ["sh", str(SCRIPT), "--headless", SITE], env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "osxkeychain" not in result.stderr


def test_site_address_must_be_an_origin(tmp_path):
    for argument in (f"{SITE}/git", f"{SITE}?next=1", "devops.test"):
        result, _, env = run_script(tmp_path, "--headless", argument)
        assert result.returncode != 0
        assert "站点地址" in result.stderr
        assert not Path(env["GIT_CONFIG_GLOBAL"]).exists()


def test_environment_host_is_used_when_no_argument_is_given(tmp_path):
    _, env = environment(tmp_path)
    env["DEVOPS_HOST"] = SITE + "/"
    result = subprocess.run(
        ["sh", str(SCRIPT), "--headless"], env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert value(env, f"credential.{SITE}.oauthClientId") == "devops-gcm"


def test_repository_wrapper_runs_the_published_script(tmp_path):
    result, _, _ = run_script(tmp_path, "--dry-run", "--host", SITE, script=WRAPPER)
    assert result.returncode == 0, result.stderr
    assert f"credential.{SITE}.provider generic" in result.stdout


def test_powershell_script_mirrors_the_supported_configuration():
    source = POWERSHELL.read_text()
    assert "devops-gcm" in source
    assert "/oauth/authorize" in source and "/oauth/token" in source
    assert "/oauth/device/code" in source
    assert "oauthAuthModes" in source
    assert "devicecode" in source and "browser" in source
    assert "credential.$origin" in source
    # "${prefix}.key" is required: PowerShell reads "$prefix.key" as a property.
    assert '"$prefix.' not in source
    assert '"${prefix}.oauthClientId"' in source
    assert "$env:GCM_PATH" in source
    # Windows keeps the OS credential store; only headless Linux needs plaintext.
    assert "credentialStore" not in source
    assert "Invoke-WebRequest" not in source
