import re
import subprocess

from ipaddress import IPv4Address

from kubeforge.providers.vps_bootstrap import (
    build_kubeadm_init_command,
)
from kubeforge.providers.vps_prepare import (
    get_vps_host_facts,
)


def build_kubeadm_command(
    api_address: str,
    pod_cidr: str = "10.244.0.0/16",
    kubernetes_version: str = "v1.37.3",
    dry_run: bool = True,
) -> str:
    if not re.fullmatch(
        r"v1\.(35|36|37)\.[0-9]+",
        kubernetes_version,
    ):
        raise ValueError("Unsupported Kubernetes version")

    command = build_kubeadm_init_command(
        api_address,
        pod_cidr,
    )

    command = (
        f"sudo {command} "
        f"--kubernetes-version={kubernetes_version} "
        "--cri-socket=unix:///run/containerd/containerd.sock "
        "--skip-token-print"
    )

    if dry_run:
        command += " --dry-run"

    return command


def run_vps_kubeadm_init(
    host: str,
    user: str,
    api_address: str,
    port: int = 22,
    pod_cidr: str = "10.244.0.0/16",
    kubernetes_version: str = "v1.37.3",
    execute: bool = False,
    confirmed: bool = False,
) -> None:
    if execute and not confirmed:
        raise ValueError(
            "Kubernetes initialization requires confirmation"
        )

    validated_host = str(IPv4Address(host))
    validated_api = str(IPv4Address(api_address))

    if validated_host != validated_api:
        raise ValueError(
            "For this MVP, SSH host and API address must match"
        )

    if not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port")

    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
        raise ValueError("Invalid SSH username")

    command = build_kubeadm_command(
        api_address=validated_api,
        pod_cidr=pod_cidr,
        kubernetes_version=kubernetes_version,
        dry_run=not execute,
    )

    facts = get_vps_host_facts(
        host=validated_host,
        user=user,
        port=port,
    )

    if facts["NODE"] != "fresh":
        raise RuntimeError(
            "Node is already initialized"
        )

    if facts["OS_ID"] != "ubuntu":
        raise RuntimeError("Unsupported operating system")

    if (
        facts["KUBEADM"] != "yes"
        or facts["CONTAINERD"] != "yes"
        or facts["SWAP"] != "no"
    ):
        raise RuntimeError(
            "Node is not prepared for Kubernetes"
        )

    subprocess.run(
        [
            "ssh",
            "-tt",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            "-p", str(port),
            f"{user}@{validated_host}",
            command,
        ],
        check=True,
    )

