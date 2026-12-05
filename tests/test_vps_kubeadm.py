import pytest

from kubeforge.providers.vps_kubeadm import (
    build_kubeadm_command,
    run_vps_kubeadm_init,
)


PREPARED_FACTS = {
    "OS_ID": "ubuntu",
    "VERSION_ID": "24.04",
    "ARCH": "x86_64",
    "KUBEADM": "yes",
    "CONTAINERD": "yes",
    "SWAP": "no",
    "NODE": "fresh",
}


def test_build_dry_run_command():
    command = build_kubeadm_command(
        "192.168.0.124"
    )

    assert "kubeadm init" in command
    assert "--dry-run" in command
    assert "--skip-token-print" in command


def test_build_execute_command():
    command = build_kubeadm_command(
        "192.168.0.124",
        dry_run=False,
    )

    assert "--dry-run" not in command
    assert "--kubernetes-version=v1.37.3" in command


def test_execute_requires_confirmation():
    with pytest.raises(ValueError, match="confirmation"):
        run_vps_kubeadm_init(
            "192.168.0.124",
            "kforge",
            "192.168.0.124",
            execute=True,
        )


def test_reject_initialized_node(monkeypatch):
    facts = {
        **PREPARED_FACTS,
        "NODE": "initialized",
    }

    monkeypatch.setattr(
        "kubeforge.providers.vps_kubeadm.get_vps_host_facts",
        lambda **kwargs: facts,
    )

    with pytest.raises(RuntimeError, match="initialized"):
        run_vps_kubeadm_init(
            "192.168.0.124",
            "kforge",
            "192.168.0.124",
        )


def test_run_dry_run_over_ssh(monkeypatch):
    captured = {}

    monkeypatch.setattr(
        "kubeforge.providers.vps_kubeadm.get_vps_host_facts",
        lambda **kwargs: PREPARED_FACTS,
    )

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["options"] = kwargs

    monkeypatch.setattr(
        "kubeforge.providers.vps_kubeadm.subprocess.run",
        fake_run,
    )

    run_vps_kubeadm_init(
        "192.168.0.124",
        "kforge",
        "192.168.0.124",
    )

    assert captured["command"][0] == "ssh"
    assert "--dry-run" in captured["command"][-1]
    assert captured["options"]["check"] is True


def test_reject_invalid_ip():
    with pytest.raises(ValueError):
        build_kubeadm_command(
            "not-an-ip"
        )
