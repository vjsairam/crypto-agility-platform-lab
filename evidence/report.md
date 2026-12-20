# Certificate deployment review

The lab checks a private CA, one synthetic supplier and the live NGINX leaf.

| Phase | Owner | Revision | Issued SHA-256 | Served SHA-256 | Findings |
|---|---|---:|---|---|---|
| initial | checkout | 1 | 326745acb814 | 326745acb814 | Matched |
| renewed | checkout | 2 | b0c736cd40e2 | 326745acb814 | orders.test: stale deployment |
| deployed | checkout | 2 | b0c736cd40e2 | b0c736cd40e2 | Matched |
| reverted | checkout | 2 | b0c736cd40e2 | 326745acb814 | orders.test: stale deployment |
| restored | checkout | 2 | b0c736cd40e2 | b0c736cd40e2 | Matched |

Hold release until the issued and served fingerprints match. A successful renewal alone leaves a deployment gap. The rollback test deliberately reinstates a still-valid previous leaf before restoring the newest revision.

Fingerprints above are abbreviated. Full values and renewal dates are in history.json.
