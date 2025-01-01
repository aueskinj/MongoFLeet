# Architecture

## Assessment

New project: there was no existing code, history or convention to preserve.

## Layers

```
 CLI (phase 3)        Juju charm (phase 5)
        \                /
         control plane: config -> validation -> plan -> execute -> verify
              |                                   |
     MongoDB operations (phase 2)        execution backends
     (database state)                    juju | linux | docker
```

* **Control plane** depends on the backend *contract*, never on a concrete backend.
* **Backends** manage hosts, processes, files and volumes. They know nothing about
  replica set semantics.
* **MongoDB operations** speak the wire protocol and know nothing about how a
  member was provisioned.
* `fleet_core` depends only on Pydantic and PyYAML. PyMongo, Docker and Juju
  libraries arrive later as optional extras.

## Risks and dependencies

| Risk | Consequence | Mitigation |
|---|---|---|
| Unsafe replica set reconfiguration | Loss of majority or data | Static topology checks now; live checks before every change (phase 2/3) |
| Backends differ (no systemd on Kubernetes) | False portability | Explicit capability model, checked before any mutation |
| Secrets in manifests or logs | Credential disclosure | Manifests hold references only; redaction helpers |
| `mongodump` mistaken for point-in-time recovery | Unrecoverable data | PITR requests are rejected until oplog archiving exists |
| Integration tests need real `mongod` | Unverified behaviour | Phase 2 needs a host that can pull MongoDB images |
| Charm and CLI drifting apart | Two behaviours | Charm consumes `fleet_core` only |
