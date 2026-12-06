# Vendored: Cluster Monitor engine

Copied from `github.com/mshams-IE/dataflow-map` at commit `588aa25` (`backend/connectors.py` and
`backend/portal/`), for the optional live monitoring add-on (`app/monitor`). Standard library only.

`portal/api.py` (the Live cluster pages' queries) and `portal/settings.py` (connections saved from the app,
0600) are used unchanged. Left out: `portal/workspaces.py` (the use cases app has one shared workspace,
managed by Managers) and the HTTP server; `app/monitor/connections.py` adapts its `hub_sources` and
`test_connection`.

Local changes, which keep the files importable as a package:

- `portal/collectors.py` and `portal/sources.py`: `from connectors import …` became `from ..connectors import …`.

To update, copy the same files again and re-apply that one change.
