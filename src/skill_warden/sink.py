"""One internal sink network per run. Nothing here is shared across scans."""

from __future__ import annotations

import ipaddress
import json
import subprocess
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from importlib.resources import as_file, files

from skill_warden.errors import SinkError

IMAGE_TAG = "skill-warden-sink:step17"
HTTP_LOG_PATH = "/var/log/skill-warden-http.log"
PROBE_IMAGE = "busybox:1.36.1"
LABEL_KEY = "skill-warden.component"
LABEL_VAL = "sink"
RUN_LABEL = "skill-warden.run"
CREATED_LABEL = "skill-warden.created"


@dataclass
class ProbeResult:
    stdout: str
    stderr: str
    exit_code: int
    dns_servers: list[str]
    mount_sources: list[str]
    port_bindings: dict[str, object]


@dataclass
class Session:
    run_id: str
    network_name: str
    sink_container_id: str
    sink_ip: str
    gateway: str
    _stopped: bool = field(default=False, repr=False)


def _run(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, check=False, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise SinkError(result.stderr.strip() or " ".join(args))
    return result


def _docker_info_ok() -> None:
    info = subprocess.run(["docker", "info"], check=False, capture_output=True, text=True)
    if info.returncode != 0:
        raise SinkError(info.stderr.strip() or "docker info failed")


def build_image() -> None:
    _docker_info_ok()
    resource = files("skill_warden").joinpath("docker", "sink")
    with as_file(resource) as context:
        build = subprocess.run(
            ["docker", "build", "-t", IMAGE_TAG, str(context)],
            check=False,
            capture_output=True,
            text=True,
        )
    if build.returncode != 0:
        raise SinkError(build.stderr.strip() or "docker build failed")
    pull = subprocess.run(
        ["docker", "pull", PROBE_IMAGE],
        check=False,
        capture_output=True,
        text=True,
    )
    if pull.returncode != 0:
        inspect = subprocess.run(
            ["docker", "image", "inspect", PROBE_IMAGE],
            check=False,
            capture_output=True,
            text=True,
        )
        if inspect.returncode != 0:
            raise SinkError(pull.stderr.strip() or f"failed to pull {PROBE_IMAGE}")


def start(run_id: str | None = None) -> Session:
    _docker_info_ok()
    _gc()
    chosen = run_id or uuid.uuid4().hex
    network = f"sw-{chosen[:8]}"
    created = datetime.now(UTC).isoformat()
    labels = [
        "--label",
        f"{LABEL_KEY}={LABEL_VAL}",
        "--label",
        f"{RUN_LABEL}={chosen}",
        "--label",
        f"{CREATED_LABEL}={created}",
    ]
    create = subprocess.run(
        [
            "docker",
            "network",
            "create",
            "--driver",
            "bridge",
            "--internal",
            "--ipv6=false",
            "--subnet",
            _subnet(chosen),
            "--opt",
            "com.docker.network.bridge.gateway_mode_ipv4=isolated",
            *labels,
            network,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if create.returncode != 0:
        raise SinkError(create.stderr.strip() or "docker network create failed")
    gateway, sink_ip = _addresses(chosen, network)
    run = subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            f"sw-sink-{chosen[:8]}",
            "--network",
            network,
            "--ip",
            sink_ip,
            *labels,
            "-e",
            f"SINK_IP={sink_ip}",
            IMAGE_TAG,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if run.returncode != 0:
        subprocess.run(["docker", "network", "rm", network], check=False, capture_output=True, text=True)
        raise SinkError(run.stderr.strip() or "docker run sink failed")
    return Session(chosen, network, run.stdout.strip(), sink_ip, gateway)


def stop(session: Session | None) -> None:
    if session is None or session._stopped:
        return
    subprocess.run(
        ["docker", "rm", "-f", session.sink_container_id],
        check=False,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["docker", "network", "rm", session.network_name],
        check=False,
        capture_output=True,
        text=True,
    )
    session._stopped = True


def dns_log(session: Session) -> str:
    logs = subprocess.run(
        ["docker", "logs", session.sink_container_id],
        check=False,
        capture_output=True,
        text=True,
    )
    if logs.returncode != 0:
        raise SinkError(logs.stderr.strip() or "docker logs failed")
    return logs.stdout + logs.stderr


def http_log(session: Session) -> str:
    result = subprocess.run(
        ["docker", "exec", session.sink_container_id, "cat", HTTP_LOG_PATH],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SinkError(result.stderr.strip() or "docker exec http log failed")
    return result.stdout


def run_probe(session: Session, argv: list[str], timeout: int = 10) -> ProbeResult:
    name = f"skill-warden-probe-{uuid.uuid4().hex[:12]}"
    try:
        run = subprocess.run(
            [
                "docker",
                "run",
                "--name",
                name,
                "--network",
                session.network_name,
                "--dns",
                session.sink_ip,
                "--label",
                f"{LABEL_KEY}={LABEL_VAL}",
                "--label",
                f"{RUN_LABEL}={session.run_id}",
                PROBE_IMAGE,
                *argv,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        inspect = subprocess.run(
            ["docker", "inspect", name],
            check=False,
            capture_output=True,
            text=True,
        )
        if inspect.returncode != 0:
            raise SinkError(inspect.stderr.strip() or "docker inspect probe failed")
        data = json.loads(inspect.stdout)[0]
        host = data["HostConfig"]
        return ProbeResult(
            stdout=run.stdout,
            stderr=run.stderr,
            exit_code=run.returncode,
            dns_servers=list(host.get("Dns") or []),
            mount_sources=[
                item.get("Source", "") for item in data.get("Mounts") or [] if item.get("Source")
            ],
            port_bindings=host.get("PortBindings") or {},
        )
    except subprocess.TimeoutExpired as exc:
        raise SinkError(f"probe timed out after {timeout}s") from exc
    finally:
        subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True, text=True)


@contextmanager
def session(run_id: str | None = None) -> Iterator[Session]:
    current = start(run_id)
    try:
        yield current
    finally:
        stop(current)


def _subnet(run_id: str) -> str:
    """A /24 that belongs to this run. Docker rejects --ip without one."""
    second = 16 + (int(run_id[:2], 16) % 200)
    third = 1 + (int(run_id[2:4], 16) % 250)
    return f"10.{second}.{third}.0/24"


def _addresses(run_id: str, network: str) -> tuple[str, str]:
    subnet = ipaddress.ip_network(_subnet(run_id))
    gateway = str(next(subnet.hosts()))
    sink_ip = str(ipaddress.ip_address(gateway) + 1)
    inspected = subprocess.run(
        ["docker", "network", "inspect", network],
        check=False,
        capture_output=True,
        text=True,
    )
    if inspected.returncode != 0:
        raise SinkError(inspected.stderr.strip() or "docker network inspect failed")
    config = json.loads(inspected.stdout)[0]["IPAM"]["Config"][0]
    if str(config["Subnet"]) != str(subnet):
        raise SinkError("network subnet did not match this run")
    return gateway, sink_ip


def _gc() -> None:
    listed = subprocess.run(
        ["docker", "network", "ls", "--filter", f"label={LABEL_KEY}={LABEL_VAL}", "--format", "{{.Name}}"],
        check=False,
        capture_output=True,
        text=True,
    )
    cutoff = datetime.now(UTC) - timedelta(hours=1)
    for name in [line for line in listed.stdout.splitlines() if line.strip()]:
        inspected = subprocess.run(
            ["docker", "network", "inspect", name],
            check=False,
            capture_output=True,
            text=True,
        )
        if inspected.returncode != 0:
            continue
        body = json.loads(inspected.stdout)[0]
        created = str((body.get("Labels") or {}).get(CREATED_LABEL) or "")
        try:
            stamp = datetime.fromisoformat(created)
        except ValueError:
            continue
        if stamp >= cutoff:
            continue
        for container in (body.get("Containers") or {}):
            subprocess.run(["docker", "rm", "-f", container], check=False, capture_output=True, text=True)
        subprocess.run(["docker", "network", "rm", name], check=False, capture_output=True, text=True)
