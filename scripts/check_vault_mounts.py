"""Read-only Docker checks for private host-backed storage; does not inspect lore."""

import json
import subprocess


def inspect(service: str) -> dict:
    container = subprocess.check_output(
        [
            "docker",
            "compose",
            "-f",
            "compose.yaml",
            "-f",
            "compose.dev.yaml",
            "ps",
            "-q",
            service,
        ],
        text=True,
    ).strip()
    assert container, f"{service} is not running"
    return json.loads(
        subprocess.check_output(["docker", "inspect", container], text=True)
    )[0]


sources = []
for service in ("api", "worker"):
    config = inspect(service)
    mount = next(m for m in config["Mounts"] if m["Destination"] == "/vault")
    assert mount["Type"] == "bind" and mount["RW"] is True
    sources.append(mount["Source"])
    assert config["HostConfig"]["ReadonlyRootfs"] is True
    assert config["HostConfig"]["Memory"] == 512 * 1024 * 1024
    subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            service,
            "python",
            "-c",
            (
                "import os, stat; s=os.stat('/vault'); "
                "assert stat.S_ISDIR(s.st_mode); "
                "assert stat.S_IMODE(s.st_mode)==0o700; "
                "assert s.st_uid==os.getuid()==10001; "
                "assert os.access('/vault', os.R_OK|os.W_OK|os.X_OK)"
            ),
        ],
        check=True,
    )
assert sources[0] == sources[1], "API and worker must share the authoritative storage"
assert not any(m["Destination"] == "/vault" for m in inspect("frontend")["Mounts"])
for service in ("api", "frontend"):
    assert not any(
        entry.startswith("OPENAI_API_KEY=")
        for entry in inspect(service)["Config"]["Env"]
    ), "Provider credentials must only be injected into the worker"
worker = inspect("worker")
assert not worker["HostConfig"]["PortBindings"], "Worker ports must not be published"
assert any(
    name.endswith("_worker_egress")
    for name in worker["NetworkSettings"]["Networks"]
), "Worker requires a separate outbound provider network"
print("Private shared bind storage, permissions and API/worker memory limits passed.")
print("Worker-only provider credential and outbound-network boundaries passed.")
