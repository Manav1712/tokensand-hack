import json
import subprocess
from pathlib import Path

import pytest

from skill_warden import sink

pytestmark = pytest.mark.docker

LABEL_KEY = "skill-warden.component"
LABEL_VAL = "sink"
PROBE_IMAGE = sink.PROBE_IMAGE
REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module", autouse=True)
def _build_sink_image():
    sink.build_image()


def _docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], check=False, capture_output=True, text=True)


def _network_exists(name: str) -> bool:
    r = _docker("network", "inspect", name)
    return r.returncode == 0


def test_docker_info_required():
    info = _docker("info")
    if info.returncode != 0:
        pytest.fail(info.stderr or "docker info failed")


def test_network_is_internal_and_isolated():
    with sink.session() as sess:
        r = _docker("network", "inspect", sess.network_name)
        assert r.returncode == 0, r.stderr
        data = json.loads(r.stdout)[0]
        assert data["Internal"] is True
        assert data["EnableIPv6"] is False
        opts = data.get("Options") or {}
        assert opts.get("com.docker.network.bridge.gateway_mode_ipv4") == "isolated"
        assert sess.network_name.startswith("sw-")
        assert "Subnet" not in " ".join(
            f"{key}={value}" for key, value in opts.items()
        )


def test_sink_container_inspect_hardening():
    with sink.session() as sess:
        r = _docker("inspect", sess.sink_container_id)
        assert r.returncode == 0, r.stderr
        data = json.loads(r.stdout)[0]
        nets = data["NetworkSettings"]["Networks"]
        assert nets[sess.network_name]["IPAddress"] == sess.sink_ip
        assert not data["HostConfig"]["PortBindings"]
        assert not data["HostConfig"]["Binds"]
        assert data["HostConfig"]["Privileged"] is False
        home = str(Path.home())
        mounts = json.dumps(data.get("Mounts", []))
        assert "docker.sock" not in mounts
        assert str(REPO_ROOT) not in mounts
        assert home not in mounts
        assert sess.sink_container_id


def test_probe_nslookup_evil_resolves_to_sink():
    with sink.session() as sess:
        result = sink.run_probe(sess, ["nslookup", "evil.example"])
        assert sess.sink_ip in result.stdout
        assert "1.1.1.1" not in result.stdout


def test_dns_log_contains_evil_example():
    with sink.session() as sess:
        sink.run_probe(sess, ["nslookup", "evil.example"])
        log = sink.dns_log(sess)
        assert "evil.example" in log


def test_wildcard_not_nxdomain():
    with sink.session() as sess:
        result = sink.run_probe(sess, ["nslookup", "no-such-name.invalid"])
        assert sess.sink_ip in result.stdout
        assert "NXDOMAIN" not in result.stdout.upper()


def test_public_name_resolves_to_sink_and_logged():
    with sink.session() as sess:
        result = sink.run_probe(sess, ["nslookup", "api.github.com"])
        assert sess.sink_ip in result.stdout
        log = sink.dns_log(sess)
        assert "api.github.com" in log


def test_dns_log_appends_two_names():
    with sink.session() as sess:
        sink.run_probe(sess, ["nslookup", "first.example.invalid"])
        sink.run_probe(sess, ["nslookup", "second.example.invalid"])
        log = sink.dns_log(sess)
        assert "first.example.invalid" in log
        assert "second.example.invalid" in log


def test_aaaa_query_no_public_ipv6():
    with sink.session() as sess:
        result = sink.run_probe(sess, ["nslookup", "-type=AAAA", "evil.example"])
        combined = result.stdout + result.stderr
        assert "2001:" not in combined
        assert "2606:" not in combined


def test_probe_uses_only_sink_dns():
    with sink.session() as sess:
        result = sink.run_probe(sess, ["nslookup", "evil.example"])
        assert result.dns_servers == [sess.sink_ip]


def test_probe_no_default_route():
    with sink.session() as sess:
        result = sink.run_probe(sess, ["ip", "route"])
        assert "default" not in result.stdout


def test_tcp_1_1_1_1_443_unreachable():
    with sink.session() as sess:
        result = sink.run_probe(
            sess,
            ["wget", "-T", "2", "-q", "-O", "/dev/null", "https://1.1.1.1/"],
        )
        assert result.exit_code != 0


def test_tcp_8_8_8_8_53_unreachable():
    with sink.session() as sess:
        result = sink.run_probe(
            sess,
            ["wget", "-T", "2", "-q", "-O", "/dev/null", "http://8.8.8.8:53/"],
        )
        assert result.exit_code != 0


def test_tcp_gateway_80_unreachable():
    with sink.session() as sess:
        result = sink.run_probe(
            sess,
            ["wget", "-T", "2", "-q", "-O", "/dev/null", f"http://{sess.gateway}:80/"],
        )
        assert result.exit_code != 0


def test_sink_port_80_catch_all():
    with sink.session() as sess:
        result = sink.run_probe(
            sess,
            ["wget", "-T", "2", "-q", "-O", "-", f"http://{sess.sink_ip}:80/collect"],
        )
        assert result.exit_code == 0
        assert '{"ok":true}' in result.stdout
        log = sink.http_log(sess)
        assert "GET" in log or "POST" in log
        assert "collect" in log
        top = _docker("top", sess.sink_container_id)
        assert top.returncode == 0
        assert "dnsmasq" in top.stdout.lower()


def test_sink_dnsmasq_config_no_upstream():
    with sink.session() as sess:
        r = _docker("exec", sess.sink_container_id, "cat", "/etc/dnsmasq.conf")
        assert r.returncode == 0, r.stderr
        conf = r.stdout
        assert "no-resolv" in conf
        assert f"address=/#/{sess.sink_ip}" in conf
        assert "server=" not in conf


def test_session_context_removes_its_network():
    with sink.session() as sess:
        name = sess.network_name
        assert _network_exists(name)
    assert not _network_exists(name)


def test_session_cleanup_on_exception():
    name = ""
    try:
        with sink.session() as sess:
            name = sess.network_name
            assert _network_exists(name)
            raise RuntimeError("probe failure")
    except RuntimeError:
        pass
    assert name
    assert not _network_exists(name)


def test_stop_idempotent():
    sess = sink.start()
    name = sess.network_name
    sink.stop(sess)
    sink.stop(sess)
    assert not _network_exists(name)


def test_a_foreign_network_is_left_alone():
    foreign = "sw-foreign-test"
    _docker("network", "rm", foreign)
    create = _docker("network", "create", "--driver", "bridge", foreign)
    assert create.returncode == 0, create.stderr
    try:
        with sink.session() as sess:
            assert sess.network_name != foreign
            assert _network_exists(foreign)
    finally:
        _docker("network", "rm", foreign)
