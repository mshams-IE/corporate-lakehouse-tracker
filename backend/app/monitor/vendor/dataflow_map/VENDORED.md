# Vendored: Cluster Monitor engine

Copied from `github.com/mshams-IE/dataflow-map` at commit `588aa25` (`backend/connectors.py` and
`backend/portal/`), for the optional live monitoring add-on (`app/monitor`). Standard library only.

Left out: `portal/api.py`, `portal/settings.py` and `portal/workspaces.py`. The use cases app has its own
API and settings for this.

Local changes, which keep the files importable as a package:

- `portal/collectors.py` and `portal/sources.py`: `from connectors import …` became `from ..connectors import …`.

To update, copy the same files again and re-apply that one change.
