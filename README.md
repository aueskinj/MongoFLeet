# MongoDB Fleet

Self-hosted MongoDB lifecycle automation. **Early development. Only an unauthenticated local
Docker fleet can be deployed, and that path has not yet been run against a real MongoDB.**

```
pip install -e "packages/fleet-core[docker,mongodb]"
python -m fleet_core inspect examples/fleet.yaml
python -m fleet_core.local up examples/local.yaml      # needs Docker and the mongo:8.0 image
python -m fleet_core.local status examples/local.yaml
python -m fleet_core.local down examples/local.yaml    # keeps data; add --delete-data --yes
```

## Status

| Capability | State |
|---|---|
| Manifest loading, overlays, four-layer validation | Implemented |
| Backend contract and capability profiles | Implemented (interface only) |
| Docker backend (development only) | Implemented; engine handling tested with a stand-in image |
| Replica set initiation and health | Implemented; tested against fakes only |
| Local three-node deployment | **Unverified against real MongoDB** (CI job provided) |
| Authentication, TLS, member add/remove, upgrades | Not implemented |
| Linux, Juju backends | Not implemented |
| Reconciliation, `mongofleet` CLI, charm | Not implemented |
| Backup, restore, recovery, metrics | Not implemented |

Apart from `resources.oplog_size_mb` on Docker, `security`, `backup`, `monitoring` and
`resources` settings are validated but not applied.

## Development

`make install && make check`

Docs: [architecture](docs/architecture.md), [configuration](docs/configuration.md),
[decisions](docs/design-decisions/).
