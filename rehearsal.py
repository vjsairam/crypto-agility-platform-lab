"""Reissue, reconcile, roll forward and recover in a disposable Kubernetes namespace."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import socket
import ssl
import subprocess
import time

from inventory import reconcile, report

K = ["kubectl", "--context", os.getenv("LAB_CONTEXT", ""), "-n", "rotation"]


def kubectl(*args, payload=None):
    return subprocess.check_output(K + list(args), input=payload, timeout=100).decode()


def get(kind, name):
    return json.loads(kubectl("get", kind, name, "-o", "json"))


def snapshot(name):
    secret = get("secret", "issued")["data"]
    der = ssl.PEM_cert_to_DER_cert(base64.b64decode(secret["tls.crt"]).decode())
    fingerprint = hashlib.sha256(der).hexdigest()
    version = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": name},
        "immutable": True,
        "type": "kubernetes.io/tls",
        "data": secret,
    }
    kubectl("create", "-f", "-", payload=json.dumps(version).encode())
    return fingerprint, base64.b64decode(secret["ca.crt"]).decode()


def served(ca):
    ctx = ssl.create_default_context(cadata=ca)
    forward = subprocess.Popen(
        K + ["port-forward", "--address", "127.0.0.1", "deploy/gateway", ":8443"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(forward.stdout, selectors.EVENT_READ)
            if not selector.select(20):
                raise TimeoutError("port forward")
            match = re.search(r"127\.0\.0\.1:(\d+)", forward.stdout.readline())
            if not match:
                raise RuntimeError("No loopback port")
        with socket.create_connection(("127.0.0.1", int(match[1])), timeout=8) as tcp:
            with ctx.wrap_socket(tcp, server_hostname="orders.test") as conn:
                cert = conn.getpeercert(binary_form=True)
                conn.sendall(b"GET /health HTTP/1.0\r\nHost: orders.test\r\n\r\n")
                with conn.makefile("rb") as stream:
                    response = stream.read()
                if not response.startswith(b"HTTP/1.1 200") and not response.startswith(
                    b"HTTP/1.0 200"
                ):
                    raise RuntimeError("HTTP status")
                if not response.endswith(b"orders ready"):
                    raise RuntimeError("Application regression")
                return hashlib.sha256(cert).hexdigest()
    finally:
        forward.terminate()
        forward.wait(timeout=8)


def deploy(name):
    patch = [
        {
            "op": "replace",
            "path": "/spec/template/spec/volumes/0/secret/secretName",
            "value": name,
        }
    ]
    kubectl("patch", "deploy/gateway", "--type=json", "-p", json.dumps(patch))
    kubectl("rollout", "status", "deploy/gateway", "--timeout=80s")


def promote(ca, previous, expected, observe, phase="deployed"):
    try:
        deploy("release-two")
        observe(phase, expected, served(ca), False)
    except Exception:
        deploy("release-one")
        if served(ca) != previous:
            raise RuntimeError("Unable to confirm last known good leaf")
        raise


def main():
    if not K[2].startswith("kind-rotation-") or not os.environ.get("KUBECONFIG"):
        raise SystemExit("Use scripts/rehearse.sh")
    history = []
    suppliers = json.loads(Path("fixtures/suppliers.json").read_text())

    def observe(phase, expected, actual, stale):
        leaf = get("certificate", "gateway")
        row = inventory_row(leaf, expected, actual)
        findings = reconcile(suppliers, [row])
        wanted = ["orders.test: stale deployment"] if stale else []
        if findings != wanted:
            raise RuntimeError((phase, findings, wanted))
        history.append(dict(phase=phase, observed=row, findings=findings))
        print(phase, findings or "verified", flush=True)

    first, ca = snapshot("release-one")
    kubectl("apply", "-f", "gateway.yaml")
    kubectl("rollout", "status", "deploy/gateway", "--timeout=80s")
    observe("initial", first, served(ca), False)
    revision = get("certificate", "gateway")["status"]["revision"]
    subprocess.run(
        ["cmctl", "renew", "-n", "rotation", "gateway"], check=True, timeout=30
    )
    for _ in range(45):
        status = get("certificate", "gateway")["status"]
        if status.get("revision", 0) > revision and any(
            c["type"] == "Ready" and c["status"] == "True" for c in status["conditions"]
        ):
            break
        time.sleep(1)
    else:
        raise TimeoutError("Reissue did not complete")
    second, ca2 = snapshot("release-two")
    if first == second or ca != ca2:
        raise RuntimeError("Expected a new leaf with the same CA")
    current = served(ca)
    if current != first:
        raise RuntimeError("Unexpected drift before deployment")
    observe("renewed", second, current, True)
    promote(ca, first, second, observe)
    deploy("release-one")
    old = served(ca)
    if old != first:
        raise RuntimeError("Recovery served an unknown certificate")
    observe("reverted", second, old, True)
    promote(ca, first, second, observe, "restored")
    path = Path("results") / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path.mkdir()
    for step in history:
        (path / (step["phase"] + ".json")).write_text(
            json.dumps([step["observed"]], indent=2) + "\n"
        )
    (path / "history.json").write_text(json.dumps(history, indent=2) + "\n")
    (path / "report.md").write_text(report(history))
    print(path)


def inventory_row(leaf, issued, served_hash):
    spec, status = leaf["spec"], leaf["status"]
    labels = leaf["metadata"]["labels"]
    return dict(
        dns=spec["dnsNames"][0],
        owner=labels["owner"],
        supplier=labels["supplier"],
        issuer=spec["issuerRef"]["name"],
        renewal="cert-manager",
        expires=status["notAfter"],
        renew_at=status["renewalTime"],
        revision=status["revision"],
        issued=issued,
        served=served_hash,
    )


if __name__ == "__main__":
    main()
