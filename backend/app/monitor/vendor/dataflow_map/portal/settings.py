"""
One workspace's connections, saved from the app (Data sources page): gateway URLs, users and
passwords or tokens.

- Kept in <workspace dir>/settings.json (under backend/data/: outside git, on the project's disk),
  written atomically with owner-only permissions (0600).
- Secrets never leave the server: the API returns has_secret=true/false, never the value. Saving a
  connection with an empty password field keeps the saved one.
- Who may change them is decided by the workspace (see workspaces.py): a user's own workspace
  belongs to that user only.
"""
import json
import os
import secrets as _secrets
import threading
import time

from . import sources as srcmod

SECRET_KEYS = ("secret",)


class SettingsError(ValueError):
    pass


class Settings:
    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "settings.json")
        self.lock = threading.Lock()
        self.data = {"sources": []}
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    self.data["sources"] = [s for s in d.get("sources", []) if isinstance(s, dict)]
            except (OSError, ValueError) as e:
                raise SettingsError(f"cannot read {self.path}: {e}")
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass

    # ---------------- persistence ----------------
    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    # ---------------- sources ----------------
    def sources(self):
        """Full records, secrets included (server side only)."""
        with self.lock:
            return [dict(s) for s in self.data["sources"]]

    @staticmethod
    def public(src, origin="app"):
        """What the browser may see: everything but the secret."""
        out = {k: v for k, v in src.items() if k not in SECRET_KEYS and k != "secret_env"}
        out["has_secret"] = bool(src.get("secret"))
        out["origin"] = origin
        out["collector"] = srcmod.collector_name(src)
        return out

    def upsert(self, raw, taken_names=()):
        """Add or change one connection. An empty secret keeps the saved one. Returns the stored record."""
        if not isinstance(raw, dict):
            raise SettingsError("connection must be an object")
        raw = dict(raw)
        raw.pop("secret_env", None)                 # env indirection is for the env-var fallback only
        with self.lock:
            cur = {s["id"]: s for s in self.data["sources"]}
            sid = str(raw.get("id") or "")
            old = cur.get(sid)
            if sid and not old:
                raise SettingsError("that connection no longer exists")
            if not raw.get("secret") and old and old.get("secret") and old.get("auth") == (raw.get("auth") or "basic"):
                raw["secret"] = old["secret"]
            try:
                rec = srcmod.normalize(raw)
            except srcmod.SourceError as e:
                raise SettingsError(str(e))
            rec["id"] = sid or _secrets.token_hex(6)
            rec["updated"] = time.time()
            key = srcmod.collector_name(rec)
            others = {srcmod.collector_name(s) for s in self.data["sources"] if s["id"] != rec["id"]} | set(taken_names)
            if key in others:
                raise SettingsError(f"there is already a {rec['service']} connection called '{rec['name']}'")
            self.data["sources"] = [s for s in self.data["sources"] if s["id"] != rec["id"]] + [rec]
            self._save()
            return dict(rec)

    def delete(self, sid):
        with self.lock:
            n = len(self.data["sources"])
            self.data["sources"] = [s for s in self.data["sources"] if s["id"] != sid]
            if len(self.data["sources"]) == n:
                raise SettingsError("no such connection")
            self._save()

    def resolve(self, raw):
        """A connection to test: the form's values, with the saved secret if the form left it empty."""
        if not isinstance(raw, dict):
            raise SettingsError("connection must be an object")
        raw = dict(raw)
        raw.pop("secret_env", None)
        if not raw.get("secret") and raw.get("id"):
            with self.lock:
                old = next((s for s in self.data["sources"] if s["id"] == raw["id"]), None)
            if old and old.get("secret"):
                raw["secret"] = old["secret"]
        try:
            return srcmod.normalize(raw)
        except srcmod.SourceError as e:
            raise SettingsError(str(e))
