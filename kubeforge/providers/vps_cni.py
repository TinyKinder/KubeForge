import re
import subprocess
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
