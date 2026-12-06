import pytest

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
