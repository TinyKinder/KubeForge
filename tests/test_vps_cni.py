import pytest
import subprocess

from kubeforge.providers.vps_cni import get_vps_cni_state
from kubeforge.providers.vps_cni import show_vps_cni_status


def test_cni_status_uses_ssh(monkeypatch):
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["options"] = kwargs

    monkeypatch.setattr(
        "kubeforge.providers.vps_cni.subprocess.run",
        fake_run,
    )

    show_vps_cni_status(
        host="192.168.0.124",
        user="kforge",
    )

    command = captured["command"]

    assert command[0] == "ssh"
    assert "kforge@192.168.0.124" in command
    assert "get daemonsets -A" in command[-1]
    assert "kubectl apply" not in command[-1]
    assert captured["options"]["check"] is True


def test_cni_status_rejects_invalid_host():
    with pytest.raises(ValueError):
        show_vps_cni_status(
            host="invalid-host",
            user="kforge",
        )

@pytest.mark.parametrize(
    "exit_code,expected",
    [
        (0, "FLANNEL_PRESENT"),
        (10, "INSTALLABLE"),
        (20, "CONFLICT"),
    ],
)
def test_cni_state(monkeypatch, exit_code, expected):
    monkeypatch.setattr(
        "kubeforge.providers.vps_cni.subprocess.run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args,
            returncode=exit_code,
        ),
    )

    result = get_vps_cni_state(
        "192.168.0.124",
        "kforge",
    )

    assert result == expected


def test_cni_state_rejects_ssh_failure(monkeypatch):
    monkeypatch.setattr(
        "kubeforge.providers.vps_cni.subprocess.run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args,
            returncode=255,
        ),
    )

    with pytest.raises(RuntimeError):
        get_vps_cni_state(
            "192.168.0.124",
            "kforge",
        )

def test_cni_state_uses_non_login_shell(monkeypatch):
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(
        "kubeforge.providers.vps_cni.subprocess.run",
        fake_run,
    )

    get_vps_cni_state("192.168.0.124", "kforge")

    remote_command = captured["command"][-1]

    assert remote_command.startswith("bash -c ")
    assert not remote_command.startswith("bash -lc ")

from kubeforge.providers.vps_cni import install_vps_flannel


def test_install_skips_existing_flannel(monkeypatch):
    monkeypatch.setattr(
        "kubeforge.providers.vps_cni.get_vps_cni_state",
        lambda *args: "FLANNEL_PRESENT",
    )

    assert install_vps_flannel(
        "192.168.0.124",
        "kforge",
        "unused.yml",
    ) == "SKIPPED"


def test_install_requires_confirmation():
    with pytest.raises(ValueError, match="confirmation"):
        install_vps_flannel(
            "192.168.0.124",
            "kforge",
            "unused.yml",
            execute=True,
        )


def test_install_blocks_conflicting_cni(monkeypatch):
    monkeypatch.setattr(
        "kubeforge.providers.vps_cni.get_vps_cni_state",
        lambda *args: "CONFLICT",
    )

    with pytest.raises(RuntimeError, match="blocked"):
        install_vps_flannel(
            "192.168.0.124",
            "kforge",
            "unused.yml",
        )
