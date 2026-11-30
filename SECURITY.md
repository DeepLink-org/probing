# Security Policy

## Supported scope

Security reports should identify the probing distribution version, native/CLI version, source commit when available, operating system, Python version and deployment mode. Fixes are developed against the current maintained `0.2.x` line and current source.

## Report privately

Do not disclose exploitable details in public issues, discussions or pull requests.

Use [GitHub Private Vulnerability Reporting](https://github.com/DeepLink-org/probing/security/advisories) when possible. If that channel is unavailable, contact reiase@gmail.com with `[SECURITY]` in the subject.

Include the affected component, reproduction steps, proof of concept, impact, relevant logs and available mitigations. Maintainers can then evaluate the report and coordinate a fix and disclosure without exposing users unnecessarily.

## Security boundaries

- **Startup hook:** `PROBING=1` or `PROBING=2` enables probing in the selected process tree. Treat environment configuration as part of the application's security boundary.
- **Dynamic injection:** `probing inject` is Linux-only and requires operating-system process privileges. Use it only on processes you are authorized to inspect or modify.
- **Code evaluation:** `eval`, REPL and related intervention features can execute code in the target process. They are not safe to expose to untrusted users.
- **MCP:** query-oriented tools are read-only by default. `set_config` and `eval_python` require the explicit `PROBING_MCP_ALLOW_WRITE=1` opt-in; enabling writes also requires audit logging and network access control.
- **Network and cluster:** loopback binding, authentication tokens and trusted private networks should be used as documented. Do not expose actor, probe or MCP ports directly to the public internet.
- **Sensitive telemetry:** stack frames, SQL results, variables, audit records and crash snapshots can contain source code, credentials, tokens or training data. Apply retention limits, access control and redaction before sharing.

Reports about unsafe defaults, authentication bypass, unintended write access, code execution across a privilege boundary, sensitive-data exposure and denial of service are especially useful.
