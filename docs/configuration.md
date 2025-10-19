# Manifest reference

YAML or TOML, `api_version: mongofleet.dev/v1alpha1`. Unknown keys are errors.
Types are strict: quote the MongoDB version (`"8.0"`).

```
python -m fleet_core validate examples/fleet.yaml
python -m fleet_core inspect  examples/fleet.yaml --overlay examples/production.yaml --json
```

Exit codes: `0` valid (warnings allowed), `1` validation errors, `2` unreadable file.
Overlay semantics: ADR 0004. Maximum file size is 1 MB.

| Section | Keys |
|---|---|
| `fleet` | `name`, `environment` (development, staging, production) |
| `mongodb` | `version`, `install_method` (package, image) |
| `backend` | `type` (linux, juju, docker), `substrate` (vm, lxd, bare-metal, kubernetes, container) |
| `replica_set` | `name`, `members`, `write_concern` (`w`, `journal`, `timeout_ms`), `read_concern`, `read_preference` |
| member | `name`, `host`, `port`, `votes`, `priority`, `hidden`, `arbiter`, `data_path`, `zone` |
| `security` | `authorization`, `cluster_auth` (keyfile, x509), `keyfile`, `tls` (`mode`, `ca`, `certificate_key`), `users` |
| `backup` | `destinations` (`name`, `type`, `path`, `bucket`, `endpoint`, `credentials`), `policies` |
| backup policy | `name`, `destination`, `schedule`, `method`, `oplog`, `point_in_time_recovery`, `compression`, `encryption_key`, `retention` (`keep_last`, `keep_days`) |
| `monitoring` | `metrics` (`enabled`, `bind_address`, `port`), `alerts` (`replication_lag_seconds`, `oplog_window_hours`) |
| `resources` | `cpus`, `memory_gib`, `storage_gib`, `oplog_size_mb` |

A secret is always `{provider: env|juju|vault, key: ...}`. Priority defaults to 0
for hidden, arbiter and non-voting members, otherwise 1.

Declaring a setting does not apply it. Only the Docker backend changes anything, and only
for development manifests with authorization and TLS off (`examples/local.yaml`).

## Validation codes

"prod" means an error in production and a warning elsewhere.

| Code | Meaning |
|---|---|
| STR001 | Wrong shape or type |
| SEM001, SEM002 | Duplicate member name or address |
| SEM003, SEM004 | More than 50 members or 7 voters |
| SEM005, SEM006, SEM007 | Illegal non-voting, hidden or arbiter settings |
| SEM008 | No electable member |
| SEM009 | Numeric write concern exceeds data-bearing members |
| SEM010 | Unknown release line |
| SEM011 | Duplicate user, destination or policy |
| SEM012, SEM013 | Unknown destination, invalid cron |
| SEM014, SEM015, SEM016 | x509 without TLS, TLS without certificates, no keyfile |
| SEM017, SEM018 | Point-in-time recovery unsupported; oplog on a snapshot |
| SEM019, SEM020 | Incomplete destination or retention |
| SEM021 | Users declared with authorization off |
| CAP001, CAP002 | Unknown backend or substrate |
| CAP003, CAP004, CAP005 | Install method, data path or snapshot unavailable |
| SAF001, SAF002 | No authorization; TLS not required (prod) |
| SAF003 | Fewer than 3 data-bearing voters (prod) |
| SAF004, SAF005, SAF015 | Even voters; arbiter; elections outlast majority writes (warning) |
| SAF006 | Write concern below majority (warning) |
| SAF007 | Voters share a host (prod) |
| SAF008 | Zones undeclared or one holds a majority (warning) |
| SAF009 | `env` secrets in production |
| SAF010 | End-of-life release (prod) |
| SAF011, SAF013 | Production without backups, or with loopback hosts |
| SAF012, SAF014 | Unencrypted or local-only production backups (warning) |

## Limits of static validation

It cannot see the running cluster, DNS, disk space or whether secrets exist.
Two host names for one machine are not detected.
