# MDPN LOCKSS Node Tooling

Tools for managing Archival Units (AUs) across the [Michigan Digital
Preservation Network](https://mipres.org) LOCKSS nodes: adding AUs to every
node in the network, reporting each AU's polling agreement, and doing both
through a browser interface.

Node addresses are never hard-coded. They are read from the network's props
file at run time, so a node added to the network is picked up automatically.

## Requirements

- Python 3.11 or newer
- Network access to the props file and to each node's REST API
- Credentials for the LOCKSS REST API

## Setup

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt

cp .env.example .env
# then edit .env — see Configuration below
```

Install into the virtualenv **by path**, as above. `streamlit run` does not
necessarily use an activated virtualenv: if this venv has no streamlit of its
own, the shell falls through to another one on `PATH` whose shebang names a
different interpreter, and the app runs there instead — with different
packages than you think.

## Configuration

Everything comes from the environment, or from a `.env` file in the project
root. There is no config file. Real environment variables take precedence over
`.env`, so a systemd unit or container can inject values directly.

| Variable | Required | Default |
|---|---|---|
| `LOCKSS_USERNAME` | yes | — |
| `LOCKSS_PASSWORD` | yes | — |
| `LOCKSS_TITLEDB_URL` | yes | — |
| `LOCKSS_XML_URL` | no | `https://props.mipres.org/lockss.xml` |
| `LOCKSS_API_SCHEME` | no | `http` |
| `LOCKSS_API_PORT` | no | `24620` |

`LOCKSS_TITLEDB_URL` deliberately has no default. It decides which catalog of
AUs gets pushed to a live preservation network, so it must be stated rather
than guessed.

Two things are worth knowing about node discovery:

- The port in the peer list (9729) is the LCAPv3 polling port, **not** the REST
  API port. The API scheme and port come from `LOCKSS_API_SCHEME` and
  `LOCKSS_API_PORT`.
- There is deliberately no cached or fallback node list. If the props file
  cannot be fetched, the tools stop with an error rather than act on a stale
  list of nodes.

## The tools

### streamlit_app.py

A browser interface for choosing which AUs to push and which nodes to push
them to, with a confirmation step before anything is submitted.

```bash
./.venv/bin/streamlit run streamlit_app.py
```

AUs are colour-coded by `pub_down` status (green active, red down, yellow
unset) and can be filtered by name, publisher, or status. Nodes are listed by
their props-file names.

### scripts/add_aus_to_nodes.py

Adds every open AU in the catalog (those with `pub_down = false`) to every node
in the network, via each node's `/ws/aus/add` endpoint. This is the unattended
counterpart to the Streamlit app — it takes no input and is safe to schedule.

```bash
./.venv/bin/python3 scripts/add_aus_to_nodes.py
```

Exit status is 0 when every node accepted the batch, 1 on a submission or
discovery failure, and 2 on a configuration or credentials problem.

```
Discovering nodes from https://props.mipres.org/lockss.xml
6 nodes: lockss.library.wmich.edu, TADL, MSU/CADL, lockss-nmu.nmu.edu, locke.emich.edu, sullockss-mdpn.stanford.edu

Reading titledb from http://staging.mipres.org/titledb/titledb.xml
110 AUs in titledb, 50 open for new content

Submitting 50 AUIDs to lockss.library.wmich.edu (http://141.218.39.2:24620)
  200: [{"id":"...","isSuccess":true,"message":"Added"}]

Done: 6/6 nodes accepted the batch
```

Node discovery runs before the catalog is read, so a props-file problem is
reported immediately rather than after a page of AUID output.

### scripts/update_param99.py

Reports each AU's polling agreement, which is what decides whether an AU's
`param.99` (`pub_down`) can be flipped to `true`. It queries the first
reachable node rather than all of them, since agreement data is network-wide.

```bash
./.venv/bin/python3 scripts/update_param99.py
```

The script only reads. Despite its name it does not modify anything — see
Known rough edges.

### lockss_common.py

The shared module: configuration and credential loading, node discovery and
peer-list parsing, AUID generation, and titledb parsing. Change it here rather
than in each tool.

AUID encoding is the subtle part. `lockss-pybasic`'s own encoder follows RFC
3986 and leaves periods unencoded, but the LOCKSS REST API rejects AUIDs built
that way — it wants periods as `%2E` and every hex digit uppercased. The module
patches the encoder once, at import, so every caller generates AUIDs
identically. Each tool used to patch this for itself, which is how the
implementations diverged.

## Tests

```bash
./.venv/bin/pip install -r requirements-dev.txt
./.venv/bin/python -m pytest
```

The suite never touches the network: socket creation is blocked in
`tests/conftest.py`, so an un-stubbed request fails loudly instead of quietly
contacting production nodes. `LOCKSS_*` variables are also cleared per test, so
a developer's own exported credentials cannot change the result.

## Known rough edges

- `scripts/update_param99.py` is misnamed — it only reports, and never updates
  `param.99`. Renaming it to something like `report_agreement.py` is pending.

## History

This tooling was extracted from
[MiDPN/preprocess](https://github.com/MiDPN/preprocess), which remains the home
of the ingest pipeline (bagit validation, ClamAV, DROID, titledb insertion).
The two share no code; this repo starts fresh.

## License

See [LICENSE](LICENSE).
