import json
from hashlib import sha256
import tarfile
from pathlib import Path
from shutil import rmtree

import pytest
from click.testing import CliRunner

from geodepot.cli import geodepot_grp
from geodepot.data import Data


REMOTE_URL = "ssh://root@localhost:2222:/srv/geodepot/.geodepot"
HTTP_REMOTE_URL = "http://localhost:8080/geodepot/.geodepot"

CORPUS_PAYLOAD_SHA256 = (
    "a9eb74c427a2b8435e7e7f4074c88aea495a72c2015f2051ea3887dfe34b52a4"
)


@pytest.mark.integration
def test_pull_downloads_and_extracts_data_from_docker_ssh(
    tmp_path, monkeypatch, data_dir, mock_user_home, caplog
):
    server_repo = data_dir / "integration" / "server" / ".geodepot"
    _reset_server_repo(server_repo)
    payload = _make_corpus_payload(tmp_path)
    payload_feature = _seed_server_directory_archive(
        server_repo=server_repo,
        source_dir=payload,
        case_name="cityjson",
        data_name="payload",
    )
    _seed_server_data_archive(
        server_repo=server_repo,
        source_data=data_dir / "sources" / "wippolder" / "wippolder.gpkg",
        case_name="wippolder",
        data_name="wippolder.gpkg",
        extra_features=[payload_feature],
    )

    monkeypatch.setattr(Path, "cwd", lambda: tmp_path)
    runner = CliRunner()

    result = runner.invoke(geodepot_grp, ["init"], catch_exceptions=False)
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp, ["remote", "add", "ssh", REMOTE_URL], catch_exceptions=False
    )
    assert result.exit_code == 0
    result = runner.invoke(geodepot_grp, ["fetch", "ssh"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "remote/cityjson" in caplog.text
    assert "remote/wippolder" in caplog.text
    result = runner.invoke(geodepot_grp, ["pull", "-y", "ssh"], catch_exceptions=False)
    assert result.exit_code == 0

    local_case_dir = tmp_path / ".geodepot" / "cases" / "wippolder"
    assert (local_case_dir / "wippolder.gpkg.tar").is_file()
    assert (local_case_dir / "wippolder.gpkg").is_file()
    assert not (local_case_dir / "wippolder.tar").exists()

    payload_archive = tmp_path / ".geodepot" / "cases" / "cityjson" / "payload.tar"
    assert payload_archive.is_file()
    assert _archive_top_level_members(payload_archive) == {"payload"}

    result = runner.invoke(geodepot_grp, ["check"], catch_exceptions=False)
    assert result.exit_code == 0

    result = runner.invoke(geodepot_grp, ["list"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "wippolder" in result.output
    assert "/wippolder.gpkg" in result.output
    assert "cityjson" in result.output
    assert "/payload" in result.output

    result = runner.invoke(
        geodepot_grp, ["get", "wippolder/wippolder.gpkg"], catch_exceptions=False
    )
    assert result.exit_code == 0
    assert result.output == f"{local_case_dir / 'wippolder.gpkg'}\n"

    result = runner.invoke(
        geodepot_grp, ["get", "cityjson/payload"], catch_exceptions=False
    )
    assert result.exit_code == 0
    payload_dir = tmp_path / ".geodepot" / "cases" / "cityjson" / "payload"
    assert result.output == f"{payload_dir}\n"
    assert (payload_dir / "b.txt").read_bytes() == b"second"
    assert (payload_dir / "nested" / "a.txt").read_bytes() == b"first"

    features = _index_features(tmp_path / ".geodepot" / "index.geojson")
    assert set(features) == {
        "wippolder/wippolder.gpkg",
        "cityjson/payload",
    }
    assert features["cityjson/payload"]["data_sha256"] == CORPUS_PAYLOAD_SHA256
    assert features["cityjson/payload"]["data_size"] == len(b"secondfirst")
    assert (
        features["cityjson/payload"]["archive_sha256"]
        == sha256(payload_archive.read_bytes()).hexdigest()
    )
    assert (
        features["cityjson/payload"]["archive_size"] == payload_archive.stat().st_size
    )


@pytest.mark.integration
def test_push_uploads_data_archive_only(
    tmp_path, monkeypatch, data_dir, mock_user_home
):
    server_repo = data_dir / "integration" / "server" / ".geodepot"
    _reset_server_repo(server_repo)
    payload = _make_corpus_payload(tmp_path)
    wippolder_dir = data_dir / "sources" / "wippolder"

    monkeypatch.setattr(Path, "cwd", lambda: tmp_path)
    runner = CliRunner()

    result = runner.invoke(geodepot_grp, ["init"], catch_exceptions=False)
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp, ["remote", "add", "ssh", REMOTE_URL], catch_exceptions=False
    )
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp,
        ["add", "wippolder", str(wippolder_dir / "wippolder.gpkg")],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp,
        ["add", "cityjson/payload", "--as-data", str(payload)],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp,
        ["add", "wippolder", str(wippolder_dir / "wippolder.las")],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    result = runner.invoke(geodepot_grp, ["push", "-y", "ssh"], catch_exceptions=False)
    assert result.exit_code == 0

    remote_case_dir = server_repo / "cases" / "wippolder"
    assert (remote_case_dir / "wippolder.gpkg.tar").is_file()
    assert (remote_case_dir / "wippolder.las.tar").is_file()
    assert not (remote_case_dir / "wippolder.tar").exists()
    remote_payload_archive = server_repo / "cases" / "cityjson" / "payload.tar"
    assert remote_payload_archive.is_file()
    assert _archive_top_level_members(remote_payload_archive) == {"payload"}

    features = _index_features(server_repo / "index.geojson")
    assert set(features) == {
        "wippolder/wippolder.gpkg",
        "wippolder/wippolder.las",
        "cityjson/payload",
    }
    for casespec, feature in features.items():
        case_name, data_name = casespec.split("/")
        archive = server_repo / "cases" / case_name / f"{data_name}.tar"
        assert feature["archive_sha256"] == sha256(archive.read_bytes()).hexdigest()
        assert feature["archive_size"] == archive.stat().st_size
    assert features["cityjson/payload"]["data_sha256"] == CORPUS_PAYLOAD_SHA256
    assert features["cityjson/payload"]["data_size"] == len(b"secondfirst")
    assert features["cityjson/payload"]["data_format"] is None
    assert features["cityjson/payload"]["data_driver"] is None

    result = runner.invoke(
        geodepot_grp,
        [
            "add",
            "wippolder/wippolder.gpkg",
            str(wippolder_dir / "wippolder_changed.gpkg"),
        ],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp, ["remove", "wippolder/wippolder.las"], catch_exceptions=False
    )
    assert result.exit_code == 0
    result = runner.invoke(geodepot_grp, ["check"], catch_exceptions=False)
    assert result.exit_code == 0
    result = runner.invoke(geodepot_grp, ["push", "-y", "ssh"], catch_exceptions=False)
    assert result.exit_code == 0

    assert not (remote_case_dir / "wippolder.las.tar").exists()
    assert not (remote_case_dir / "wippolder.las").exists()
    features = _index_features(server_repo / "index.geojson")
    assert set(features) == {
        "wippolder/wippolder.gpkg",
        "cityjson/payload",
    }
    changed_content = (wippolder_dir / "wippolder_changed.gpkg").read_bytes()
    assert (
        features["wippolder/wippolder.gpkg"]["data_sha256"]
        == sha256(changed_content).hexdigest()
    )
    changed_archive = remote_case_dir / "wippolder.gpkg.tar"
    assert (
        features["wippolder/wippolder.gpkg"]["archive_sha256"]
        == sha256(changed_archive.read_bytes()).hexdigest()
    )
    assert (
        features["wippolder/wippolder.gpkg"]["archive_size"]
        == changed_archive.stat().st_size
    )
    assert features["cityjson/payload"]["data_sha256"] == CORPUS_PAYLOAD_SHA256


@pytest.mark.integration
def test_remote_round_trip_between_clients(
    tmp_path, monkeypatch, data_dir, mock_user_home
):
    server_repo = data_dir / "integration" / "server" / ".geodepot"
    _reset_server_repo(server_repo)
    client_a = tmp_path / "client_a"
    client_b = tmp_path / "client_b"
    client_a.mkdir()
    client_b.mkdir()
    payload = _make_corpus_payload(tmp_path)
    wippolder_gpkg = data_dir / "sources" / "wippolder" / "wippolder.gpkg"

    monkeypatch.setattr(Path, "cwd", lambda: client_a)
    runner = CliRunner()

    result = runner.invoke(geodepot_grp, ["init"], catch_exceptions=False)
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp, ["remote", "add", "ssh", REMOTE_URL], catch_exceptions=False
    )
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp, ["add", "wippolder", str(wippolder_gpkg)], catch_exceptions=False
    )
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp,
        ["add", "cityjson/payload", "--as-data", str(payload)],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    result = runner.invoke(geodepot_grp, ["push", "-y", "ssh"], catch_exceptions=False)
    assert result.exit_code == 0
    features_a = _index_features(client_a / ".geodepot" / "index.geojson")

    monkeypatch.setattr(Path, "cwd", lambda: client_b)
    result = runner.invoke(geodepot_grp, ["init"], catch_exceptions=False)
    assert result.exit_code == 0
    result = runner.invoke(
        geodepot_grp, ["remote", "add", "ssh", REMOTE_URL], catch_exceptions=False
    )
    assert result.exit_code == 0
    result = runner.invoke(geodepot_grp, ["pull", "-y", "ssh"], catch_exceptions=False)
    assert result.exit_code == 0
    result = runner.invoke(geodepot_grp, ["check"], catch_exceptions=False)
    assert result.exit_code == 0

    features_b = _index_features(client_b / ".geodepot" / "index.geojson")
    assert set(features_b) == {"wippolder/wippolder.gpkg", "cityjson/payload"}
    for casespec in features_b:
        for member in (
            "data_sha256",
            "data_size",
            "archive_sha256",
            "archive_size",
        ):
            assert features_b[casespec][member] == features_a[casespec][member]
    assert features_b["cityjson/payload"]["data_sha256"] == CORPUS_PAYLOAD_SHA256

    result = runner.invoke(
        geodepot_grp,
        ["remote", "add", "origin", HTTP_REMOTE_URL],
        catch_exceptions=False,
    )
    assert result.exit_code == 0
    payload_archive = client_b / ".geodepot" / "cases" / "cityjson" / "payload.tar"
    rmtree(client_b / ".geodepot" / "cases" / "cityjson" / "payload")
    payload_archive.unlink()
    assert not payload_archive.exists()

    result = runner.invoke(
        geodepot_grp, ["get", "cityjson/payload"], catch_exceptions=False
    )
    assert result.exit_code == 0
    payload_dir = client_b / ".geodepot" / "cases" / "cityjson" / "payload"
    assert result.output == f"{payload_dir}\n"
    assert (payload_dir / "b.txt").read_bytes() == b"second"
    assert (payload_dir / "nested" / "a.txt").read_bytes() == b"first"
    assert payload_archive.is_file()
    assert (
        sha256(payload_archive.read_bytes()).hexdigest()
        == features_b["cityjson/payload"]["archive_sha256"]
    )
    assert _archive_top_level_members(payload_archive) == {"payload"}


def _make_corpus_payload(root: Path) -> Path:
    """Create the corpus digest vector payload directory."""
    payload = root / "payload"
    rmtree(payload, ignore_errors=True)
    (payload / "nested").mkdir(parents=True)
    (payload / "b.txt").write_bytes(b"second")
    (payload / "nested" / "a.txt").write_bytes(b"first")
    return payload


def _archive_top_level_members(archive: Path) -> set[str]:
    with tarfile.TarFile(archive) as tf:
        return {member.name.split("/", 1)[0] for member in tf.getmembers()}


def _index_features(index_path: Path) -> dict[str, dict]:
    index = json.loads(index_path.read_text())
    return {
        f"{feature['properties']['case_name']}/{feature['properties']['data_name']}": feature[
            "properties"
        ]
        for feature in index["features"]
    }


def _reset_server_repo(server_repo: Path) -> None:
    """Reset the server repository over the real SSH transport.

    The containerized remote writes into the bind-mounted server repository
    as root, so stale files from a previous run cannot be removed from the
    host. Clearing them as root over SSH keeps the suite repeatable.
    """
    import paramiko

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect("localhost", port=2222, username="root")
    try:
        _, stdout, _ = client.exec_command(
            "rm -rf /srv/geodepot/.geodepot/cases /srv/geodepot/.geodepot/index.geojson"
        )
        stdout.channel.recv_exit_status()
    finally:
        client.close()
    (server_repo / "cases").mkdir(parents=True, exist_ok=True)
    (server_repo / "index.geojson").write_text(
        '{"type":"FeatureCollection","name":"index","crs":{"type":"name","properties":{"name":"urn:ogc:def:crs:EPSG::3857"}},"features":[]}'
    )


def _index_feature(
    fid: int,
    case_name: str,
    data_name: str,
    data_sha256: str,
    data_size: int,
    archive_sha256: str,
    archive_size: int,
    data_format: str | None,
    data_driver: str | None,
) -> dict:
    return {
        "type": "Feature",
        "properties": {
            "fid": fid,
            "case_name": case_name,
            "case_description": None,
            "data_name": data_name,
            "data_sha256": data_sha256,
            "data_size": data_size,
            "archive_sha256": archive_sha256,
            "archive_size": archive_size,
            "data_description": None,
            "data_format": data_format,
            "data_driver": data_driver,
            "data_changed_by": None,
            "data_license": None,
            "data_srs": None,
            "data_extent_original_srs": None,
        },
        "geometry": None,
    }


def _write_server_index(server_repo: Path, features: list[dict]) -> None:
    index_data = {
        "type": "FeatureCollection",
        "name": "index",
        "crs": {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:EPSG::3857"},
        },
        "features": features,
    }
    (server_repo / "index.geojson").write_text(json.dumps(index_data))


def _seed_server_data_archive(
    server_repo: Path,
    source_data: Path,
    case_name: str,
    data_name: str,
    extra_features: list[dict] | None = None,
) -> None:
    case_dir = server_repo / "cases" / case_name
    rmtree(case_dir, ignore_errors=True)
    case_dir.mkdir(parents=True, exist_ok=True)

    archive = case_dir / f"{data_name}.tar"
    with tarfile.TarFile(archive, mode="w") as tf:
        tf.add(source_data, arcname=data_name, recursive=False)

    content = source_data.read_bytes()
    archive_bytes = archive.read_bytes()
    feature = _index_feature(
        fid=0,
        case_name=case_name,
        data_name=data_name,
        data_sha256=sha256(content).hexdigest(),
        data_size=len(content),
        archive_sha256=sha256(archive_bytes).hexdigest(),
        archive_size=len(archive_bytes),
        data_format="GPKG",
        data_driver="OGR",
    )
    features = [feature, *(extra_features or [])]
    for fid, extra in enumerate(features[1:], start=1):
        extra["properties"]["fid"] = fid
    _write_server_index(server_repo, features)


def _seed_server_directory_archive(
    server_repo: Path,
    source_dir: Path,
    case_name: str,
    data_name: str,
) -> dict:
    case_dir = server_repo / "cases" / case_name
    case_dir.mkdir(parents=True, exist_ok=True)

    archive = case_dir / f"{data_name}.tar"
    with tarfile.TarFile(archive, mode="w") as tf:
        tf.add(source_dir, arcname=data_name)

    content_sha256, content_size = Data.compute_content_hash_and_size(source_dir)
    archive_bytes = archive.read_bytes()
    return _index_feature(
        fid=1,
        case_name=case_name,
        data_name=data_name,
        data_sha256=content_sha256,
        data_size=content_size,
        archive_sha256=sha256(archive_bytes).hexdigest(),
        archive_size=len(archive_bytes),
        data_format=None,
        data_driver=None,
    )
