"""Catalog format shared by Codex Profiles and the standalone model updater."""
import hashlib
import json
from pathlib import Path
import re

from backend import EditorError

DIRECTORY = "profile-editor-catalogs"
CATALOG = "model_catalog_json"
MODES = {"ultra", "persistent"}
KEY = "multi_agent_reasoning_effort"


def catalog_path(name):
    if name and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", name):
        raise EditorError("Invalid catalog profile name.")
    return DIRECTORY + "/" + ("profile-" + name if name else "global") + ".json"


def regular(model):
    return [e["effort"] for e in model["supported_reasoning_levels"] if e["effort"] not in MODES]


def ultra_default(model):
    if not any(e["effort"] == "ultra" for e in model["supported_reasoning_levels"]):
        return ""
    choices = regular(model)
    if model.get(KEY) in choices:
        return model[KEY]
    return "max" if "max" in choices else next(reversed(choices), "")


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def fingerprint(value):
    return hashlib.sha256(encode(value)).hexdigest()


def snapshot(models, name, slug, effort):
    """Codex consumes 'models'. The other field lets us recognize unmodified copies."""
    matches = [m for m in models if m["slug"] == slug]
    if (len(matches) != 1 or matches[0].get("visibility") != "list" or
            not ultra_default(matches[0]) or effort not in regular(matches[0])):
        raise EditorError("This model does not support the selected Ultra reasoning effort.")
    items = [dict(m, **{KEY: effort}) if m["slug"] == slug else m for m in models]
    info = {"version": 1, "name": name, "model": slug, "effort": effort}
    info["checksum"] = fingerprint([items, info])
    return encode({"models": items, "_codex_profiles": info})


def read_pin(data, name):
    """Never assume that a file is ours from its name or TOML reference alone."""
    try:
        parsed = json.loads(data)
        slug = parsed["_codex_profiles"]["model"]
        effort = parsed["_codex_profiles"]["effort"]
        if data == snapshot(parsed["models"], name, slug, effort):
            return slug, effort
    except (ValueError, TypeError, KeyError, AttributeError):
        pass
    raise EditorError("The custom model catalog is missing, edited or managed outside Codex Profiles.")


def protect_shared(home, ref, owner, configs):
    """Relative, absolute and symlink references can alias the same managed file."""
    target = str((home / ref).resolve()).casefold()
    for filename, cfg in configs.items():
        other = cfg.get(CATALOG)
        if filename != owner and other:
            path = home / Path(other).expanduser()
            if str(path.resolve()).casefold() == target:
                raise EditorError(f"{filename} also uses this catalog. No files changed.")
