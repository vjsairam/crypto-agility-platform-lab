# Certificate deployment and inventory lab

A certificate can renew successfully while customers continue to receive the old one. This lab reproduces that gap, catches it with a verified HTTPS request, deploys the replacement, rolls back and verifies the final recovery.

[Read the deployment review](evidence/report.md) or inspect the [five observations](evidence/history.json) from a disposable Kubernetes 1.35.8 cluster on December 20, 2026.

| Phase | cert-manager | NGINX | Release decision |
|---|---|---|---|
| Initial | Revision 1 | Original leaf | Pass |
| Reissued | Revision 2 | Original leaf | Hold |
| Deployed | Revision 2 | New leaf | Pass |
| Reverted | Revision 2 | Original leaf | Hold |
| Restored | Revision 2 | New leaf | Pass |

## Run the experiment

Use Linux x86-64, Docker Engine, Python 3.11+, Make, kubectl 1.35, curl, sha256sum and OpenSSL. Run from the repository root.

```sh
make check
make setup
make e2e
```

Setup installs a checksum-pinned kind binary locally. The end-to-end command downloads pinned cert-manager and cmctl releases, creates an isolated kind cluster, loads images and installs cert-manager. It uses a private lab CA and the reserved orders.test hostname. No external ACME account, public DNS change or production credential is required.

The [certificate resources](certificates.yaml) request a 24-hour leaf with renewal eight hours before expiry. The rehearsal forces an early renewal with cmctl. It exercises the issuance and deployment path without waiting for the timer. The gateway mounts immutable release snapshots. A fresh port-forward targets a ready NGINX pod after each rollout. Python verifies CA trust, hostname, application status, response body and the served leaf's SHA-256 fingerprint. A stale but valid certificate fails reconciliation.

## Review a release

Use the directory printed by the run as RUN. The first command should report a hold and exit 1. The second should pass. Once a lab certificate expires, a fresh assessment correctly reports expiry. Historical observations remain available in the original report.

```sh
python3 inventory.py fixtures/suppliers.json "$RUN/renewed.json" --previous "$RUN/initial.json"
python3 inventory.py fixtures/suppliers.json "$RUN/restored.json" --previous "$RUN/reverted.json"
```

Approved inventory systems can export the [supplier schema](fixtures/suppliers.json) and a JSON array with the fields of each observed record in [history.json](evidence/history.json). Identities are normalized by lowercase DNS name and trailing dot. This example assumes one endpoint and one certificate per name. For multi-port, multi-region or multi-tenant systems extend the identity first. The tool flags ownership, issuer, supplier and renewal method drift, missing records, new endpoints, overdue renewal, expiry and mismatched certificates. It lists fields that changed between releases.

## Decision boundary

This is a local deployment and inventory control for an internal CA. It does not certify procurement compliance, measure public CA reliability, test every gateway replica or establish post-quantum readiness. See [the operating procedure](OPERATIONS.md) for supplier review, exceptions, failure handling and cleanup.

References include [cert-manager certificate lifecycle](https://cert-manager.io/docs/usage/certificate/), [manual renewal](https://cert-manager.io/docs/reference/cmctl/#renew) and [AWS exportable certificates](https://docs.aws.amazon.com/acm/latest/userguide/acm-exportable-certificates.html).
