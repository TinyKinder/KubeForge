import shlex
import re
import subprocess
from pathlib import Path
from ipaddress import IPv4Address


def show_vps_cni_status(
    host: str,
    user: str,
    port: int = 22,
) -> None:
    host = str(IPv4Address(host))

    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
        raise ValueError("Invalid SSH username")

    if not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port")

    kubeconfig = "--kubeconfig=/etc/kubernetes/admin.conf"

    remote_command = (
        f"sudo kubectl {kubeconfig} get nodes -o wide"
        " && "
        f"sudo kubectl {kubeconfig} get daemonsets -A"
        " && "
        "sudo ls -la /etc/cni/net.d/"
    )

    subprocess.run(
        [
            "ssh",
            "-tt",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            "-p", str(port),
            f"{user}@{host}",
            remote_command,
        ],
        check=True,
    )

def get_vps_cni_state(
    host: str,
    user: str,
    port: int = 22,
) -> str:
    host = str(IPv4Address(host))

    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
        raise ValueError("Invalid SSH username")

    if not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port")

    script = """
set -euo pipefail

sudo -v

kctl() {
    sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf "$@"
}

if ! sudo test -f /etc/kubernetes/admin.conf; then
    echo "Control Plane is not initialized" >&2
    exit 30
fi

if ! kctl get --raw=/readyz >/dev/null; then
    echo "Kubernetes API is not ready" >&2
    exit 30
fi

if kctl -n kube-flannel get daemonset kube-flannel-ds >/dev/null 2>&1; then
    if sudo test -s /etc/cni/net.d/10-flannel.conflist; then
        echo "CNI_FLANNEL_PRESENT"
        exit 0
    fi

    echo "Flannel installation is incomplete" >&2
    exit 20
fi

if kctl get namespace kube-flannel >/dev/null 2>&1; then
    echo "Existing Flannel namespace detected" >&2
    exit 20
fi

if sudo find /etc/cni/net.d -maxdepth 1 -type f \\( \
    -name '*.conf' -o -name '*.conflist' -o -name '*.json' \
    \\) | grep -q .; then
    echo "Existing CNI configuration detected" >&2
    exit 20
fi

if kctl get daemonsets -A --no-headers \
    -o custom-columns=NAMESPACE:.metadata.namespace,NAME:.metadata.name \
    | awk '
        $1 != "kube-system" || $2 != "kube-proxy" { found=1 }
        END { exit !found }
    '; then
    echo "Additional DaemonSet detected; manual inspection required" >&2
    exit 20
fi

echo "CNI_INSTALLABLE"
exit 10
"""

    result = subprocess.run(
        [
            "ssh",
            "-tt",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            "-p", str(port),
            f"{user}@{host}",
            "bash -c " + shlex.quote(script),
        ],
        check=False,
    )

    states = {
        0: "FLANNEL_PRESENT",
        10: "INSTALLABLE",
        20: "CONFLICT",
    }

    if result.returncode not in states:
        raise RuntimeError(
            f"CNI inspection failed: exit code {result.returncode}"
        )

    return states[result.returncode]

def install_vps_flannel(
    host: str,
    user: str,
    manifest_path: str,
    port: int = 22,
    execute: bool = False,
    confirmed: bool = False,
) -> str:
    if execute and not confirmed:
        raise ValueError("Installation requires confirmation")

    host = str(IPv4Address(host))

    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
        raise ValueError("Invalid SSH username")

    if not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port")

    state = get_vps_cni_state(host, user, port)

    if state == "FLANNEL_PRESENT":
        return "SKIPPED"

    if state != "INSTALLABLE":
        raise RuntimeError(
            f"CNI installation blocked: {state}"
        )

    manifest = Path(manifest_path).resolve()

    if not manifest.is_file():
        raise FileNotFoundError(manifest)

    content = manifest.read_text(encoding="utf-8")

    if (
        "kube-flannel-ds" not in content
        or "10.244.0.0/16" not in content
    ):
        raise ValueError("Unexpected Flannel manifest")

    if not execute:
        return "PLANNED"

    remote_path = (
        f"/home/{user}/kubeforge-flannel-v0.28.11.yml"
    )

    subprocess.run(
        [
            "scp",
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=yes",
            "-P", str(port),
            str(manifest),
            f"{user}@{host}:{remote_path}",
        ],
        check=True,
    )

    if get_vps_cni_state(host, user, port) != "INSTALLABLE":
        raise RuntimeError("CNI state changed before installation")

    subprocess.run(
        [
            "ssh",
            "-tt",
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=yes",
            "-p", str(port),
            f"{user}@{host}",
            "sudo kubectl "
            "--kubeconfig=/etc/kubernetes/admin.conf "
            f"apply -f {shlex.quote(remote_path)}",
        ],
        check=True,
    )

    return "APPLIED"
