# Privacy and data boundaries

[Documentation](README.md) · [Security architecture](SECURITY.md) · [AI Gateway](AI_GATEWAY.md)

- **Local rules:** Files and analysis are processed locally with `rules_only`. Optional local inference requires a genuinely local runtime. The gateway constrains proxy and remote modes based on policy.
- **Local application with cloud inference:** Local storage can coexist with transmitting authorized excerpts to an external provider. Review provider data handling, policy, model, workspace consent and the per-run authorization first.
- **Hosted processing:** Data is handled on the deployment server. Workspace authorization, secret provisioning, transport security, access logging, storage policy and backups are operational responsibilities.

[Credential code](../apps/api/axiom/security/credentials.py) uses Fernet authenticated encryption. Fernet combines AES-128-CBC and HMAC-SHA256. Credential responses expose configured-state metadata rather than raw secrets. Where a locally generated key shares storage with encrypted credentials, operating-system compromise or access to the running backend can compromise both. See [privacy routes](../apps/api/axiom/api/routes/privacy.py) for deletion and retention controls. Removing records from AXIOM does not erase independent backups or data previously sent to an authorized provider.
