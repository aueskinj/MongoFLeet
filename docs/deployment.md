# Local deployment (Docker, development only)

```
python -m fleet_core.local up examples/local.yaml
```

`up` validates the manifest, creates a network, one data volume and one container
per member, waits for each to answer `ping`, initiates the set if **no** member
has a configuration, then waits for a primary. Running it again changes nothing.
Ports are published on 127.0.0.1 only. There is no authentication, so keep no
real data in it: other containers on the fleet network and local users can read it.

It refuses to reconfigure an existing replica set, recreate a running container,
change the MongoDB release line on existing data, or touch resources it did not create.

`status` prints a health report. `down` removes containers and keeps volumes.
`down --delete-data --yes` also deletes volumes and the network.

Clients connecting from the host must use `directConnection=true`, because member
names resolve only inside the Docker network.

## Verifying against real MongoDB

```
MONGOFLEET_MONGO_IT=1 pytest tests/integration/replica_set
```

This pulls `mongo:8.0`, deploys, redeploys, kills the primary, and recovers.
It uses its own fleet name, `it-local`, and deletes that data afterwards. It needs
ports 27017-27019, so stop your own local fleet first.
