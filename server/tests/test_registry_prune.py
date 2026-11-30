"""Untagged repository pruning must never touch shared blobs or live images."""

# ruff: noqa: F811
import fcntl
import os
import time

from sqlalchemy import select
from sqlalchemy.orm import Session
from test_registry import registry  # noqa: F401
from test_repositories import workspace  # noqa: F401

from devops_server import registry_gc_worker as worker
from devops_server.models import AuditEvent

DIGEST = "a" * 64


def repository(root, name, *, tags=(), uploads=(), age=worker.PRUNE_GRACE + 60):
    base = root / "data" / "docker" / "registry" / "v2" / "repositories" / name
    (base / "_manifests" / "tags").mkdir(parents=True)
    (base / "_manifests" / "revisions" / "sha256" / DIGEST).mkdir(parents=True)
    (base / "_manifests" / "revisions" / "sha256" / DIGEST / "link").write_text(DIGEST)
    (base / "_layers" / "sha256" / DIGEST).mkdir(parents=True)
    (base / "_layers" / "sha256" / DIGEST / "link").write_text(DIGEST)
    for tag in tags:
        (base / "_manifests" / "tags" / tag / "current").mkdir(parents=True)
        (base / "_manifests" / "tags" / tag / "current" / "link").write_text(DIGEST)
    (base / "_uploads").mkdir()
    for upload in uploads:
        (base / "_uploads" / upload).mkdir()
    if age is not None:
        stamp = time.time() - age
        for path in base.rglob("*"):
            os.utime(path, (stamp, stamp))
        os.utime(base, (stamp, stamp))
    return base


def test_prune_drops_only_the_untagged_repository_directory(tmp_path):
    blob = (
        tmp_path
        / "data"
        / "docker"
        / "registry"
        / "v2"
        / "blobs"
        / "sha256"
        / "aa"
        / DIGEST
        / "data"
    )
    blob.parent.mkdir(parents=True)
    blob.write_text("shared layer")
    shared = repository(tmp_path, "example/app")

    assert worker.prune(tmp_path) == ["example/app"]
    assert not shared.exists()
    assert blob.read_text() == "shared layer"
    assert not (tmp_path / "data" / "docker" / "registry" / "v2" / ".prune").exists()


def test_prune_keeps_tagged_recent_and_uploading_repositories(tmp_path):
    tagged = repository(tmp_path, "example/tagged", tags=("v1",))
    recent = repository(tmp_path, "example/recent", age=60)
    uploading = repository(tmp_path, "example/uploading", uploads=("in-flight",))

    assert worker.prune(tmp_path) == []
    assert tagged.is_dir() and recent.is_dir() and uploading.is_dir()


def test_prune_respects_the_storage_lock(tmp_path):
    repository(tmp_path, "example/app")
    with (tmp_path / ".gc.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert worker.prune(tmp_path) == []
    assert (
        tmp_path / "data" / "docker" / "registry" / "v2" / "repositories" / "example" / "app"
    ).is_dir()


def test_prune_walks_nested_image_paths_and_removes_empty_parents(tmp_path):
    repository(tmp_path, "example/nested/app")

    assert worker.prune(tmp_path) == ["example/nested/app"]
    assert not (
        tmp_path / "data" / "docker" / "registry" / "v2" / "repositories" / "example"
    ).exists()


def test_prune_clears_a_leftover_quarantine(tmp_path):
    repository(tmp_path, "example/app")
    stale = tmp_path / "data" / "docker" / "registry" / "v2" / ".prune" / "stale"
    stale.mkdir(parents=True)
    (stale / "link").write_text(DIGEST)

    assert worker.prune(tmp_path) == ["example/app"]
    assert not (tmp_path / "data" / "docker" / "registry" / "v2" / ".prune").exists()


def test_pruned_images_are_audited(registry):
    worker.record_pruned(registry.engine, [])
    worker.record_pruned(registry.engine, ["example/app"])
    with Session(registry.engine) as db:
        events = list(
            db.scalars(select(AuditEvent).where(AuditEvent.action == "registry.untagged_pruned"))
        )
    assert [event.details for event in events] == [{"image": "example/app"}]
    assert events[0].result == "success" and events[0].target_type == "registry_image"
