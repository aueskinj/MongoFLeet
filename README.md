# MongoDB Fleet

Self-hosted MongoDB lifecycle automation. **Early development: it cannot deploy
or manage a database yet.**

```
pip install -e packages/fleet-core
python -m fleet_core inspect examples/fleet.yaml
```

## Status

| Capability | State |
|---|---|
| Manifest loading, overlays, four-layer validation | Implemented |
| Backend contract and capability profiles | Implemented (interface only) |
| Docker, Linux, Juju backends | Not implemented |
| Replica set operations, health | Not implemented |
| Reconciliation, `mongofleet` CLI, charm | Not implemented |
| Backup, restore, recovery, metrics | Not implemented |

`security`, `backup`, `monitoring` and `resources` settings are validated but not applied.

## Development

`make install && make check`

Docs: [architecture](docs/architecture.md), [configuration](docs/configuration.md),
[decisions](docs/design-decisions/).
