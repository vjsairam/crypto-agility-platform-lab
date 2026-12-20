# Certificate release control

A release owner should reconcile supplier records after each material change and retain the before and after inventories, release identifier, UTC time, approving owner and exception expiry. For a procurement review, map those records to the actual contract clauses and required reporting intervals. No bank or supplier compliance verdict is implied.

| Check | Expected evidence | Escalation |
|---|---|---|
| Ownership and scope | Every observed name maps to a known owner, supplier and issuer | Resolve missing owners before release |
| Renewal | New revision, renewal time and expiry | Check issuer condition, CA lifetime and controller events |
| Deployment | Served fingerprint matches the issued leaf and the application responds correctly | Stop promotion and verify the previous leaf |
| Recovery | Previous valid release is available and the newest leaf can be restored | Escalate to service owner for any unresolved mismatch |
| Change report | Added, removed and changed records tied to the release | Review drift with the supplier before sign-off |

## Failure drill

If issuing a new certificate fails, leave the gateway on the previous certificate and inspect the Certificate and Issuer conditions. The runner aborts if the new revision fails to become ready or the CA changes. If deployment or HTTPS verification fails, the runner attempts to restore the previous immutable Secret and verify its original fingerprint. An unsuccessful check fails the run. Never restore an expired, compromised or revoked certificate in production. Keep an alternative validated release available.

During the planned rollback the intentionally stale leaf is recorded as a hold. The normal run then redeploys the new leaf and requires verified application health and reconciliation. The local script is a one-shot release procedure. A production integration would need event delivery, access controls, serialized changes, retries, audit retention and probes for each termination point.

## Data handling and cleanup

The lab reads the issued TLS Secret in memory to create the two snapshots. No private key belongs in Git, a report or a process argument. The signing key stays in the cluster. Only use the runner in its generated isolated context. Normal exit deletes the cluster and transient credentials. On hard interruption, identify that run's rotation cluster using `.local/bin/kind get clusters` and the run log. Delete that named cluster with its dedicated kubeconfig before removing its run directory. Keep real supplier exports outside Git.
