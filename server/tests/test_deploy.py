import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("server_deploy", ROOT / "scripts" / "deploy.py")
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)

COMPOSE = (ROOT / "compose.deploy.yaml").read_text()
SETTINGS = {
    "POSTGRES_HOST": "pg.internal",
    "POSTGRES_PORT": "5432",
    "POSTGRES_DB": "devops",
    "POSTGRES_USER": "devops",
    "POSTGRES_PASSWORD": "secret",
    "REDIS_HOST": "redis.internal",
    "REDIS_PORT": "6379",
    "REDIS_PASSWORD": "secret",
    "SMTP_HOST": "smtp.example.com",
    "SMTP_PORT": "465",
    "SMTP_SSL": "ssl",
    "SMTP_USER": "service@kevinc.ltd",
    "SMTP_PASSWORD": "secret",
    "SMTP_FROM": "DevOps <service@kevinc.ltd>",
    "ADMIN_EMAIL": "admin@kevinc.ltd",
}


def test_deployment_images_live_under_the_new_domain_and_registry_is_local():
    assert deploy.SERVER_IMAGE == "devops.kevinc.ltd/core/devops"
    assert deploy.GATEWAY_IMAGE == "devops.kevinc.ltd/core/devops-gateway"
    assert deploy.DISTRIBUTION_TAG == "registry:3.1.2"
    assert deploy.DISTRIBUTION_DIGEST.startswith("sha256:")
    source = (ROOT / "scripts" / "deploy.py").read_text()
    assert "nas.kevinc" not in source
    assert '"--push"' not in source
    assert "docker save" in source and "docker load" in source


def test_compose_uses_transferred_images_and_managed_services():
    assert "nas.kevinc.ltd" not in COMPOSE
    assert "image: registry:3.1.2" in COMPOSE
    assert "${DEVOPS_SERVER_IMAGE:?" in COMPOSE
    assert "${DEVOPS_GATEWAY_IMAGE:?" in COMPOSE
    assert "postgres:" not in COMPOSE and "redis:" not in COMPOSE
    assert "POSTGRES_HOST: ${POSTGRES_HOST:?" in COMPOSE
    assert "/dockerdata/gateway/cer:/cert:ro" in COMPOSE
    assert "/dockerdata/gateway/website:/usr/share/nginx/html:ro" in COMPOSE
    assert "network_mode: host" in COMPOSE
    assert 'max-size: "50m"' in COMPOSE and 'max-file: "3"' in COMPOSE
    assert COMPOSE.count("logging: *logging") == 5
    assert COMPOSE.count('"127.0.0.1:8000:8000"') == 1
    assert '"127.0.0.1:5000:5000"' in COMPOSE
    assert "443:443" not in COMPOSE


def test_gateway_image_is_pinned_to_the_patched_nginx_release():
    dockerfile = (ROOT / "gateway" / "Dockerfile").read_text()
    assert dockerfile.count("FROM nginx:1.31.9-alpine") == 2
    assert "nginx version: nginx/1.31.9" in dockerfile
    assert "FROM nginx:1.31-alpine" not in dockerfile


def test_gateway_config_matches_the_new_domain_and_certificates():
    nginx = (ROOT / "gateway" / "nginx.conf").read_text()
    assert "server_name devops.kevinc.ltd;" in nginx
    assert "ssl_certificate /cert/kevinc.pem;" in nginx
    assert "ssl_certificate_key /cert/kevinc.key;" in nginx
    assert "listen [::]:443 ssl;" in nginx
    assert "server 127.0.0.1:8000;" in nginx
    assert "server 127.0.0.1:5000;" in nginx
    assert "listen 80 default_server;" in nginx
    assert "listen [::]:80 default_server;" in nginx
    assert "return 301 https://devops.kevinc.ltd$request_uri;" in nginx
    immutable = 'add_header Cache-Control "public, max-age=31536000, immutable" always;'
    assert nginx.count(immutable) == 3
    # auth_request subrequests must not re-apply the 16m server body limit.
    assert nginx.count("client_max_body_size 0;") == 2
    assert "client_max_body_size 4g;" in nginx
    assert "client_max_body_size 5g;" in nginx
    assert "add_header_inherit merge;" in nginx


def test_git_cgi_receives_the_request_content_encoding_and_client_setup_scripts():
    nginx = (ROOT / "gateway" / "nginx.conf").read_text()
    # Git gzips upload-pack bodies over 1 KiB and git-http-backend only inflates
    # when it sees this CGI variable. Blanket header forwarding stays off so a
    # client cannot inject HTTP_REMOTE_USER.
    assert "fastcgi_param HTTP_CONTENT_ENCODING $http_content_encoding;" in nginx
    assert "fastcgi_pass_request_headers off;" in nginx
    for name in ("setup-git.sh", "setup-git.ps1"):
        assert (ROOT / "website" / "public" / name).is_file()
        block = nginx.split(f"location = /{name} {{", 1)[1].split("}", 1)[0]
        assert "try_files $uri =404;" in block
        assert 'add_header Cache-Control "no-store" always;' in block


def test_runtime_settings_disable_registration_and_wire_smtp():
    values = deploy.runtime_settings(SETTINGS, registry=True)
    assert values["ALLOWED_ORIGINS"] == ["https://devops.kevinc.ltd"]
    assert values["REGISTRATION_ENABLED"] is False
    assert values["GIT_OAUTH_ENABLED"] is True
    assert values["REGISTRY_ENABLED"] is True
    assert "REGISTRY_ENABLED" not in deploy.runtime_settings(SETTINGS)
    assert values["ENVIRONMENT"] == "production"
    assert values["SESSION_COOKIE_NAME"] == "devops_session"
    assert values["SMTP_SECURITY"] == "ssl"
    assert values["SMTP_PORT"] == 465
    assert values["SMTP_USERNAME"] == "service@kevinc.ltd"
    assert values["SMTP_FROM"] == "DevOps <service@kevinc.ltd>"


@pytest.mark.parametrize("value", ["none", "starttls", "ssl"])
def test_smtp_ssl_accepts_the_documented_values(value):
    assert (
        deploy.runtime_settings({**SETTINGS, "SMTP_SSL": value}, registry=False)["SMTP_SECURITY"]
        == value
    )


def test_smtp_ssl_rejects_unknown_values():
    with pytest.raises(deploy.DeploymentError, match="SMTP_SSL"):
        deploy.runtime_settings({**SETTINGS, "SMTP_SSL": "tls"}, registry=False)


def test_read_env_accepts_quotes_and_comments(tmp_path):
    env = tmp_path / "deploy.env"
    env.write_text("# comment\nPOSTGRES_HOST='pg'\nSMTP_PASSWORD=\"p=a#s\"\n\nREDIS_PORT=6379\n")
    values = deploy.read_env(env)
    assert values == {"POSTGRES_HOST": "pg", "SMTP_PASSWORD": "p=a#s", "REDIS_PORT": "6379"}


def test_deploy_requires_database_settings_before_touching_any_host(monkeypatch, tmp_path):
    env = tmp_path / "deploy.env"
    env.write_text("POSTGRES_HOST=pg\n")
    monkeypatch.setattr(deploy, "DEVOPS", tmp_path)
    calls = []
    monkeypatch.setattr(deploy, "run", lambda *args, **kwargs: calls.append(args))
    with pytest.raises(deploy.DeploymentError, match="missing"):
        deploy.deploy(["all"])
    assert calls == []


def test_dry_run_has_no_side_effects(monkeypatch, capsys):
    monkeypatch.setattr(deploy, "read_env", lambda path: dict(SETTINGS))
    calls = []
    monkeypatch.setattr(deploy, "run", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(deploy, "ssh", lambda *args, **kwargs: calls.append(args))
    deploy.deploy(["all"], dry_run=True)
    assert calls == []
    output = capsys.readouterr().out
    assert "docker save" in output and "alembic upgrade head" in output


def test_dirty_worktree_is_rejected_before_build(monkeypatch):
    monkeypatch.setattr(deploy, "read_env", lambda path: dict(SETTINGS))
    monkeypatch.setattr(deploy, "worktree_changes", lambda: " M server/src/devops_server/main.py")
    calls = []
    monkeypatch.setattr(deploy, "run", lambda *args, **kwargs: calls.append(args))
    with pytest.raises(deploy.DeploymentError, match="--allow-dirty"):
        deploy.deploy(["server"])
    assert calls == []


def test_clean_worktree_passes_and_dirty_override_keeps_the_marker(monkeypatch):
    monkeypatch.setattr(deploy, "worktree_changes", lambda: "")
    assert deploy.require_clean_worktree() == ""
    monkeypatch.setattr(deploy, "worktree_changes", lambda: " M server/src/devops_server/main.py")
    assert deploy.require_clean_worktree(allow_dirty=True) == " M server/src/devops_server/main.py"
    monkeypatch.setattr(deploy, "run", lambda *args, **kwargs: "abc123")
    assert deploy.release_name(" M server/src/devops_server/main.py").startswith("abc123-dirty-")
    assert deploy.release_name("").split("-")[0] == "abc123"


def test_transfer_verification_rejects_a_mismatched_remote_image(monkeypatch):
    entry = {"server": {"tag": "devops.kevinc.ltd/core/devops:test", "id": "sha256:" + "a" * 64}}

    class Process:
        def __init__(self, *args, **kwargs):
            self.returncode = 0
            self.stdout = None

        def communicate(self, *args, **kwargs):
            return ("Loaded image\n", "")

        def wait(self):
            return 0

    monkeypatch.setattr(
        deploy.subprocess, "Popen", lambda *args, **kwargs: Process(*args, **kwargs)
    )
    monkeypatch.setattr(deploy, "ssh", lambda *args, **kwargs: "sha256:" + "b" * 64)
    with pytest.raises(deploy.DeploymentError, match="differs after transfer"):
        deploy.transfer(entry)


SERVER = "devops.kevinc.ltd/core/devops"
GATEWAY = "devops.kevinc.ltd/core/devops-gateway"


def remote_images(monkeypatch, listing, active=""):
    calls = []

    def ssh(command, *, capture=False, input=None):
        calls.append(command)
        if "docker image ls" in command:
            return listing
        if "docker ps -a" in command:
            return active
        return ""

    monkeypatch.setattr(deploy, "ssh", ssh)
    return calls


def test_image_cleanup_keeps_live_and_previous_release(monkeypatch):
    listing = "\n".join(
        [
            f"{SERVER}\t48d6acf-dirty-20261115T135811Z",
            f"{SERVER}\t0cfa8bd-20261123T161207Z",
            f"{SERVER}\t83ed567-20261130T071105Z",
            f"{SERVER}\t27d63da-20261130T161700Z",
            f"{SERVER}\t22f4015-20261130T162226Z",
            f"{SERVER}\tlatest",
            f"{GATEWAY}\t60e9a9b-20261118T200722Z",
            f"{GATEWAY}\tc99b0c4-20261128T130924Z",
            f"{GATEWAY}\t83ed567-20261130T071105Z",
            f"{GATEWAY}\ta3af566-20261201T094959Z",
            "registry\t3.1.2",
        ]
    )
    images = {
        "server": {"tag": f"{SERVER}:22f4015-20261130T162226Z"},
        "gateway": {"tag": f"{GATEWAY}:a3af566-20261201T094959Z"},
    }
    calls = remote_images(
        monkeypatch,
        listing,
        f"{SERVER}:22f4015-20261130T162226Z\n{GATEWAY}:a3af566-20261201T094959Z",
    )
    removed, failed = deploy.prune_images(images)
    assert failed == []
    assert removed == [
        f"{SERVER}:83ed567-20261130T071105Z",
        f"{SERVER}:0cfa8bd-20261123T161207Z",
        f"{SERVER}:48d6acf-dirty-20261115T135811Z",
        f"{GATEWAY}:c99b0c4-20261128T130924Z",
        f"{GATEWAY}:60e9a9b-20261118T200722Z",
    ]
    assert all("latest" not in call and "registry" not in call for call in calls)


def test_image_cleanup_never_removes_an_image_used_by_a_container(monkeypatch):
    listing = "\n".join(
        [
            f"{SERVER}\t48d6acf-dirty-20261115T135811Z",
            f"{SERVER}\t0cfa8bd-20261123T161207Z",
            f"{SERVER}\t83ed567-20261130T071105Z",
            f"{SERVER}\t27d63da-20261130T161700Z",
            f"{SERVER}\t22f4015-20261130T162226Z",
        ]
    )
    images = {"server": {"tag": f"{SERVER}:22f4015-20261130T162226Z"}}
    remote_images(
        monkeypatch,
        listing,
        f"{SERVER}:22f4015-20261130T162226Z\n{SERVER}:83ed567-20261130T071105Z",
    )
    removed, failed = deploy.prune_images(images)
    assert failed == []
    assert f"{SERVER}:83ed567-20261130T071105Z" not in removed
    assert removed == [
        f"{SERVER}:0cfa8bd-20261123T161207Z",
        f"{SERVER}:48d6acf-dirty-20261115T135811Z",
    ]


def test_registry_activation_requires_server(monkeypatch):
    monkeypatch.setattr(deploy, "read_env", lambda path: dict(SETTINGS))
    with pytest.raises(deploy.DeploymentError, match="requires the server"):
        deploy.deploy(["registry"], dry_run=True)
