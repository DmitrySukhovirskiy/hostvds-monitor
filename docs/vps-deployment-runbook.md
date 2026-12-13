# VPS deployment runbook (proposal only)

- Status: proposed deployment layout; nothing in this document has been applied to the server.
- Scope: preparation for a later, separately approved one-shot read-only run. No timer or unattended execution is proposed here.

## 1. Preconditions

Do not start deployment until each item has been explicitly approved:

1. Confirm the Dropbox account and the exact identity/location of /TempFile.org.
2. Decide the Dropbox app access type and approve the residual access risk. Request `files.metadata.read` for `/TempFile.org` metadata and `account_info.read` for the read-only quota lookup. Do not request content, write, sharing, or team-management scopes.
3. Complete OAuth consent through Dropbox's official flow.
4. The approved runner identity is `dc-agent`. Verify that this account exists on the target VPS and that the process resolves to that exact username at runtime; the code rejects root and every other username. Never run the runner as root.
5. Approve a read-only permission check for that identity against /srv/temp-convert/.
6. Approve package installation, directory provisioning, and the exact journal/credential paths.
7. Approve one first live run separately. A timer requires a further, separate decision.

If /srv/temp-convert/ is not readable by the approved unprivileged identity, stop and report permission_denied. Do not use sudo, change ownership/modes/ACLs, or fall back to root.

## 2. Proposed filesystem layout

The following is a proposal, not a record of existing directories:

| Path | Proposed owner:group | Mode | Purpose |
|---|---|---:|---|
| /opt/hostvds-monitor/ | root:root | 0755 | Installed application/virtual environment |
| /etc/hostvds-monitor/ | root:dc-agent | 0750 | Protected configuration parent |
| /etc/hostvds-monitor/tasks.json | root:root | 0644 | Operator-controlled registry; task enabled only after approval |
| /etc/hostvds-monitor/dropbox-credentials.json | dc-agent:dc-agent | 0600 | App key, app secret, refresh token |
| /var/lib/hostvds-monitor/ | dc-agent:dc-agent | 0700 | Dedicated runner state and journal |
| /var/lib/hostvds-monitor/runs.jsonl | dc-agent:dc-agent | 0600 | Append-only run journal |

The credential loader requires the credential file owner to match the effective runner user and accepts only mode 0600 or 0400. Its immediate parent must be a real directory owned by root or the runner, and must not be group/other writable. All path components are opened without following symlinks.

The existing /var/lib/task-state/ tree is separately protected and root-owned. Do not repurpose it, relax its permissions, or place the unprivileged runner journal inside it. The proposed /var/lib/hostvds-monitor/ is a separate directory and must only be created after approval.

The proposed ownership assumes the approved `dc-agent` account and group exist. Verify both on the target VPS before provisioning; if either is absent, stop and revise the plan. The runner code independently enforces the effective username `dc-agent`.

## 3. Installation and execution order

1. Inspect the repository release/commit and verify the CI run is successful.
2. Install the package in a dedicated root-owned virtual environment under /opt/hostvds-monitor/; do not install from an unpinned development checkout.
3. Provision the configuration, credential, and journal paths with the approved owners and modes. Do not place secrets in shell command arguments, history, Git, Notion, or chat.
4. Create the operator-controlled registry from the approved fixed contract. Keep the example registry disabled; do not silently edit it in the installed package.
5. Verify the runner's effective identity, hostname, credential-file checks, journal-path checks, and read-only access to /srv/temp-convert/ before any live provider call.
6. Only after separate approval, invoke hostvds-monitor-manual once with explicit config, task ID, journal, credentials, and --confirm.
7. Inspect both target outcomes and journal persistence. A failed/incomplete target is not zero; do not retry automatically.

No deployment command should be run from GitHub Actions. The runner is intended to execute locally on the VPS; it does not use SSH or remote shell commands.

## 4. systemd and scheduling

A future manually started Type=oneshot service may be considered after deployment approval, with User=dc-agent, Group=dc-agent, NoNewPrivileges=yes, ProtectSystem=strict, ProtectHome=yes, ReadOnlyPaths=/srv/temp-convert, and ReadWritePaths=/var/lib/hostvds-monitor. Network access is required only for the Dropbox metadata API and its authentication endpoint.

Do not create a systemd service or timer as part of this proposal. In particular, do not enable a timer, daemon, retry loop, or unattended run until the first manual run is reviewed and scheduling is separately approved.

## 5. Existing protections that must remain unchanged

- Keep /var/lib/task-state/ root-owned with its existing restrictive permissions.
- Do not change the SSH configuration, firewall, ports, certificates, 3X-UI, Docker containers, or other VPS services for this monitoring project.
- Do not install credentials or connect the VPS to GitHub Actions.
- Do not modify, delete, move, rename, or download user data during monitoring.


## 6. Future credential provisioning command (separate approval required)

After the package is installed and the approved configuration parent exists as
`root:dc-agent` mode `0750`, a separately approved interactive session may
run:

```bash
sudo hostvds-monitor-provision-dropbox
```

This command is a one-time provisioning utility, not the monitoring runner.
It requires a real interactive terminal and root only so it can create
`/etc/hostvds-monitor/dropbox-credentials.json` with owner
`dc-agent:dc-agent` and mode `0600`. The monitoring runner itself must still
run as `dc-agent`, never root.

The helper prompts for the App Key, hides App Secret and authorization-code
input, displays the Dropbox authorization URL, and performs only the OAuth
authorization-code token exchange. It does not call quota or file metadata
endpoints, inspect Dropbox folders, run a measurement, or create a schedule.
It refuses to overwrite an existing credential file and does not create or
repair parent directories or permissions.

Do not run this command until OAuth consent and credential provisioning have
been separately approved. Its implementation and synthetic tests in GitHub
do not authorize an OAuth session, secret entry, VPS installation, credential
creation, or a live monitoring run.
