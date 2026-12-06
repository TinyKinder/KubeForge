import typer
import yaml
import subprocess
from kubeforge.providers.vps_cni import (
    show_vps_cni_status,
    get_vps_cni_state,
    install_vps_flannel,
)
from kubeforge.providers.vps_kubeadm import (
    run_vps_kubeadm_init,
)
from kubeforge.providers.vps import (
    restore_vps_containerd,
    validate_containerd_backup_path,
)
from kubeforge.providers.vps_bootstrap import (
    get_kubernetes_node_state,
    build_kubeadm_init_command,
)
from kubeforge.providers.vps_prepare import (
    get_vps_host_facts,
    build_vps_prepare_plan,
)
from kubeforge.providers.vps import is_vps_cluster_initialized
from kubeforge.providers.vps import run_vps_preflight
from kubeforge.core.manager import create_cluster
from kubeforge.core.manager import delete_cluster
from kubeforge.core.manager import get_cluster_status
from kubeforge.core.config import load_config
from pydantic import ValidationError
from kubeforge.core.doctor import run_doctor

app = typer.Typer()

vps_app = typer.Typer(help="VPS management")
containerd_app = typer.Typer(help="Containerd management")

app.add_typer(vps_app, name="vps")
vps_app.add_typer(containerd_app, name="containerd")

def resolve_cluster_config(provider: str | None, name: str | None):
    try:
        config = load_config()

    except ValidationError as error:
        typer.secho(
            "Error: Invalid KubeForge configuration",
            fg=typer.colors.RED
        )

        for issue in error.errors():
            field = ".".join(str(part) for part in issue["loc"])
            typer.echo(f"{field}: {issue['msg']}")

        raise typer.Exit(code=1) from None

    except (ValueError, OSError, yaml.YAMLError) as error:
        typer.secho(f"Configuration error: {error}", fg=typer.colors.RED)
        raise typer.Exit(code=1) from None

    cluster = config["cluster"]

    return (
        provider if provider is not None else cluster["provider"],
        name if name is not None else cluster["name"],
        cluster["workers"]
    )

@app.command()
def status(provider: str | None = None, name: str | None = None):
    provider, name, _ = resolve_cluster_config(provider, name)

    if provider == "vps":
        try:
            config = load_config()

            if "vps" not in config:
                raise ValueError("Missing VPS configuration")

            result = get_cluster_status(
                provider,
                name,
                config["vps"]
            )

            typer.echo(result)

        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            typer.secho(f"Error: {error}", fg=typer.colors.RED)
            raise typer.Exit(code=1) from None

        return

    get_cluster_status(provider, name)


@app.command()
def up(provider: str | None = None, name: str | None = None):
    provider, name, workers = resolve_cluster_config(provider, name)

    if provider == "vps":
        try:
            config = load_config()

            if "vps" not in config:
                raise ValueError("Missing VPS configuration")

            results = run_vps_preflight(config["vps"])

            has_errors = False

            for host, result in results.items():
                typer.echo(f"\n{result['role']} — {host}")
                typer.echo(f"Resources: {result['resources']}")

                if result["errors"]:
                    has_errors = True
                    for error in result["errors"]:
                        typer.secho(
                            f"[FAIL] {error}",
                            fg=typer.colors.RED
                        )
                else:
                    typer.secho(
                        "[OK] Preflight passed",
                        fg=typer.colors.GREEN
                    )

            if has_errors:
                raise typer.Exit(code=1)

            typer.echo("\nVPS preflight completed.")

            control_plane = config["vps"]["control_plane"]

            initialized = is_vps_cluster_initialized(
                host=control_plane["host"],
                user=control_plane["user"],
                port=control_plane["port"]
            )

            if initialized:
                typer.secho(
                    "Kubernetes is already initialized. Deployment skipped.",
                    fg=typer.colors.YELLOW
                )
                return

            typer.echo("Deployment not implemented yet.")
            return

        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            typer.secho(
                f"Error: {error}",
                fg=typer.colors.RED
            )
            raise typer.Exit(code=1) from None

    try:
        create_cluster(provider, name, workers)

    except RuntimeError as error:
        typer.secho(
            f"Error: {error}",
            fg=typer.colors.RED
        )
        raise typer.Exit(code=1) from None

    except subprocess.CalledProcessError as error:
        typer.secho(
            f"Error: Command failed with exit code {error.returncode}",
            fg=typer.colors.RED
        )
        raise typer.Exit(code=1) from None

    except FileNotFoundError as error:
        typer.secho(
            f"Error: Required executable not found: {error.filename}",
            fg=typer.colors.RED
        )
        raise typer.Exit(code=1) from None


@app.command()
def down(provider: str | None = None, name: str | None = None):
    provider, name, _ = resolve_cluster_config(provider, name)

    confirm = typer.confirm(
        f"Are you sure you want to delete cluster '{name}' "
        f"using provider '{provider}'?"
    )

    if confirm:
        delete_cluster(provider, name)
    else:
        typer.echo("Operation cancelled.")


@app.command()
def doctor():
    if not run_doctor():
        raise typer.Exit(code=1)

@containerd_app.command("restore")
def containerd_restore(
    host: str = typer.Option(..., "--host"),
    user: str = typer.Option(..., "--user"),
    backup_path: str = typer.Option(..., "--backup-path"),
    port: int = typer.Option(22, "--port"),
):
    try:
        validate_containerd_backup_path(backup_path)
    except ValueError as error:
        typer.secho(str(error), fg=typer.colors.RED)
        raise typer.Exit(code=1) from None

    typer.echo(f"Target: {user}@{host}:{port}")
    typer.echo(f"Backup: {backup_path}")

    if not typer.confirm(
        "Restore containerd configuration? This may disrupt Kubernetes.",
        default=False,
    ):
        typer.echo("Operation cancelled.")
        raise typer.Exit()

    try:
        restore_vps_containerd(
            host=host,
            user=user,
            backup_path=backup_path,
            port=port,
            confirmed=True,
        )
    except (
        RuntimeError,
        ValueError,
        subprocess.CalledProcessError,
    ) as error:
        typer.secho(
            f"Restore failed: {error}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1) from None

    typer.secho("Restore completed.", fg=typer.colors.GREEN)

@vps_app.command("init-plan")
def vps_init_plan(
    host: str = typer.Option(..., "--host"),
    user: str = typer.Option(..., "--user"),
    api_address: str = typer.Option(..., "--api-address"),
    pod_cidr: str = typer.Option("10.244.0.0/16", "--pod-cidr"),
    port: int = typer.Option(22, "--port"),
):
    try:
        command = build_kubeadm_init_command(
            api_address=api_address,
            pod_cidr=pod_cidr,
        )

        state = get_kubernetes_node_state(
            host=host,
            user=user,
            port=port,
        )

    except (
        ValueError,
        RuntimeError,
        OSError,
        subprocess.CalledProcessError,
    ) as error:
        typer.secho(
            f"Bootstrap planning failed: {error}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1) from None

    typer.echo(f"Node: {user}@{host}")
    typer.echo(f"Kubernetes state: {state}")

    if state != "FRESH":
        typer.secho(
            "Node is already initialized. Bootstrap refused.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

    typer.echo("\nBootstrap command:")
    typer.echo(command)
    typer.echo("\nPlan only. No changes were made.")

@vps_app.command("prepare-plan")
def vps_prepare_plan(
    host: str = typer.Option(..., "--host"),
    user: str = typer.Option(..., "--user"),
    port: int = typer.Option(22, "--port"),
    kubernetes_version: str = typer.Option(
        "v1.37", "--kubernetes-version"
    ),
):
    try:
        facts = get_vps_host_facts(
            host=host,
            user=user,
            port=port,
        )

        plan = build_vps_prepare_plan(
            facts,
            kubernetes_version=kubernetes_version,
        )

    except (
        ValueError,
        RuntimeError,
        OSError,
        subprocess.CalledProcessError,
    ) as error:
        typer.secho(
            f"VPS preparation refused: {error}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1) from None

    typer.echo(f"Target: {user}@{host}:{port}")
    typer.echo(
        f"Ubuntu: {facts['VERSION_ID']} ({facts['ARCH']})"
    )
    typer.echo(f"Swap enabled: {facts['SWAP']}")

    typer.echo("\nPreparation plan:")

    for number, step in enumerate(plan, start=1):
        typer.echo(f"{number}. {step}")

    typer.echo("\nPlan only. No changes were made.")

@vps_app.command("bootstrap")
def vps_bootstrap(
    host: str = typer.Option(..., "--host"),
    user: str = typer.Option(..., "--user"),
    api_address: str = typer.Option(..., "--api-address"),
    port: int = typer.Option(22, "--port"),
    pod_cidr: str = typer.Option(
        "10.244.0.0/16", "--pod-cidr"
    ),
    kubernetes_version: str = typer.Option(
        "v1.37.3", "--kubernetes-version"
    ),
    execute: bool = typer.Option(
        False, "--execute"
    ),
):
    typer.echo(f"Target: {user}@{host}:{port}")
    typer.echo(f"API address: {api_address}")

    if execute:
        typer.secho(
            "This will initialize a Kubernetes Control Plane.",
            fg=typer.colors.YELLOW,
        )

        if not typer.confirm(
            "Continue?",
            default=False,
        ):
            typer.echo("Operation cancelled.")
            raise typer.Exit()

    try:
        run_vps_kubeadm_init(
            host=host,
            user=user,
            api_address=api_address,
            port=port,
            pod_cidr=pod_cidr,
            kubernetes_version=kubernetes_version,
            execute=execute,
            confirmed=execute,
        )

    except (
        ValueError,
        RuntimeError,
        OSError,
        subprocess.CalledProcessError,
    ) as error:
        typer.secho(
            f"Bootstrap failed: {error}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1) from None

    if execute:
        typer.secho(
            "Control Plane initialization completed.",
            fg=typer.colors.GREEN,
        )
    else:
        typer.secho(
            "Bootstrap dry-run completed.",
            fg=typer.colors.GREEN,
        )

@vps_app.command("cni-status")
def vps_cni_status(
    host: str = typer.Option(..., "--host"),
    user: str = typer.Option(..., "--user"),
    port: int = typer.Option(22, "--port"),
):
    try:
        show_vps_cni_status(
            host=host,
            user=user,
            port=port,
        )

    except (
        ValueError,
        OSError,
        subprocess.CalledProcessError,
    ) as error:
        typer.secho(
            f"CNI inspection failed: {error}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1) from None

@vps_app.command("cni-plan")
def vps_cni_plan(
    host: str = typer.Option(..., "--host"),
    user: str = typer.Option(..., "--user"),
    port: int = typer.Option(22, "--port"),
):
    try:
        state = get_vps_cni_state(host, user, port)

    except (
        ValueError,
        RuntimeError,
        OSError,
    ) as error:
        typer.secho(
            f"CNI check failed: {error}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1) from None

    typer.echo(f"Node: {user}@{host}:{port}")
    typer.echo(f"CNI state: {state}")

    if state == "FLANNEL_PRESENT":
        typer.echo("Flannel already exists. No installation needed.")

    elif state == "INSTALLABLE":
        typer.echo("No CNI detected. Flannel installation can be planned.")

    else:
        typer.secho(
            "Existing or incomplete network setup. Installation blocked.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

@vps_app.command("cni-install")
def vps_cni_install(
    host: str = typer.Option(..., "--host"),
    user: str = typer.Option(..., "--user"),
    manifest: str = typer.Option(
        "manifests/kube-flannel-v0.28.11.yml",
        "--manifest",
    ),
    port: int = typer.Option(22, "--port"),
    execute: bool = typer.Option(False, "--execute"),
):
    if execute and not typer.confirm(
        f"Install Flannel on {host}?",
        default=False,
    ):
        typer.echo("Cancelled.")
        raise typer.Exit()

    try:
        result = install_vps_flannel(
            host=host,
            user=user,
            manifest_path=manifest,
            port=port,
            execute=execute,
            confirmed=execute,
        )
    except (
        ValueError,
        RuntimeError,
        OSError,
        subprocess.CalledProcessError,
    ) as error:
        typer.secho(
            f"CNI installation failed: {error}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1) from None

    typer.echo(f"CNI result: {result}")

if __name__ == "__main__":
    app()

