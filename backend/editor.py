"""Local, allow-listed Codex profile editor. Only the fields in state() enter the web view."""
import base64
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import tomllib

# The app runs scripts with -I, so add the root containing the backend package.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import EditorError, delegation
from backend.codex_client import public_items
from backend.library_config import LIBRARIES, library_records, tools_plan
from backend.profile_catalog import (CATALOG, DIRECTORY, catalog_path, fingerprint, read_pin,
                                     protect_shared, regular, snapshot, ultra_default)
from backend.tool_authors import add_git_authors
from backend.tool_icons import add_plugin_icons

IDENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")
PROFILE_PATH = re.compile(rf"{IDENT.pattern}\.config\.toml")
CATALOG_PATH = re.compile(rf"{DIRECTORY}/(?:global|profile-({IDENT.pattern}))\.json")
ROLE_PATH = re.compile(rf"agents/[^/\x00]+\.toml|profile-editor-roles/({IDENT.pattern})/({IDENT.pattern})\.toml")
UNDO = ".profile-editor-undo.json"
LIMIT = "max_concurrent_threads_per_session"
DEFAULT = "default_subagent_model"
EFFORT = "default_subagent_reasoning_effort"
REASON = "model_reasoning_effort"
RESERVED_ROLES = {"default", "worker", "explorer", "enabled", "max_threads", "max_depth",
                  "job_max_runtime_seconds", "interrupt_message", LIMIT, DEFAULT, EFFORT}
ROLE_FIELDS = {"name", "description", "developer_instructions", "model", REASON}
TEMPLATE_FIELDS = {"features", "skills", "model_verbosity", "model_reasoning_summary", "nickname_candidates"}


def check(ok, message):
    if not ok:
        raise EditorError(message)


def doc(data):
    return tomllib.loads(data.decode("utf-8"))


def filename(name):
    check(name == "" or IDENT.fullmatch(name), "Use letters, digits, underscores or hyphens for the profile name.")
    return name + ".config.toml" if name else "config.toml"


def library_target(files, scope):
    check(isinstance(scope, str), "Invalid tool profile.")
    target = filename(scope)
    check(not scope or target in files, "Choose a saved profile or install the draft first.")
    return target


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def literal(value):
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{literal(k)} = {literal(v)}" for k,v in value.items()) + " }"
    if isinstance(value, list):
        return "[" + ", ".join(literal(v) for v in value) + "]"
    check(isinstance(value, (str, int, float, bool)), "This template contains an unsupported TOML value.")
    # JSON quoted strings are valid TOML if non-BMP characters stay in UTF-8.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def read_files(home):
    files = {}
    for sub in ("agents", "profile-editor-roles", DIRECTORY):
        check(not (home / sub).is_symlink(), "Cannot safely edit symlinked profile directories.")
    for pattern in ("config.toml", "*.config.toml", "agents/*.toml", "profile-editor-roles/*/*.toml",
                    DIRECTORY + "/*.json"):
        for path in sorted(home.glob(pattern)):
            rel = str(path.relative_to(home))
            if pattern.startswith(DIRECTORY) and not CATALOG_PATH.fullmatch(rel):
                continue
            check(not path.is_symlink() and not path.parent.is_symlink(), f"Cannot safely edit symlinked {path.name}.")
            check(path.is_file(), "A settings path is not a regular file. Check your Codex home.")
            files[rel] = path.read_bytes()
    instructions = home / delegation.PATH
    if not instructions.is_symlink() and instructions.is_file():
        try:
            files[delegation.PATH] = instructions.read_bytes()
        except OSError:
            # An unreadable guide must not block editing unrelated settings.
            pass
    return files


def revision(files, catalog):
    # A refresh with identical model definitions does not invalidate an open draft.
    return fingerprint([{p:digest(b) for p,b in files.items()}, fingerprint(catalog["models"])])


def patch(data, section, edits):
    """Change simple table keys and verify semantic equivalence of all unrelated fields."""
    expected = copy.deepcopy(doc(data))
    table = expected
    for part in section.split(".") if section else ():
        table = table.setdefault(part, {})
    lines = data.decode().splitlines(keepends=True)
    headers = [(i, re.sub(r"\s+", "", line.split("#",1)[0])) for i,line in enumerate(lines)
               if line.lstrip().startswith("[")]
    start = 0
    if section:
        start = next((i+1 for i, title in headers if title == "["+section+"]"), None)
        if start is None:
            if not any(value is not None for value in edits.values()):
                return data
            lines.append(("\n" if not lines or lines[-1].endswith("\n") else "\n\n")+f"[{section}]\n")
            start = len(lines)
    stop = next((i for i,_ in headers if i >= start),len(lines))
    additions = []
    for key, value in edits.items():
        if table.get(key) == value:
            continue
        if value is None:
            table.pop(key, None)
        else:
            table[key] = value
        rx = re.compile(r"^([ \t]*"+re.escape(key)+r"""[ \t]*=[ \t]*)(?:"[^"\r\n]*"|'[^'\r\n]*'|[0-9_]+)([ \t]*(?:#[^\r\n]*)?\r?\n?)$""")
        for i in range(start, stop):
            m = rx.match(lines[i])
            if m:
                lines[i] = "" if value is None else m[1]+literal(value)+m[2]
                break
        else:
            if value is not None:
                additions.append(f"{key} = {literal(value)}\n")
    if additions:
        lines[start:start] = additions
    result = "".join(lines).encode()
    check(doc(result) == expected, "Unsupported TOML formatting. No files were changed.")
    return result


def special_path(name, role):
    return f"profile-editor-roles/{name}/{role}.toml" if name else f"agents/{role}.toml"


def remove_registration(data, key, source):
    """Remove a registered profile table, leaving all other TOML and nearby comments alone."""
    expected = doc(data)
    section = expected.get("agents", {}).get(key)
    check(isinstance(section, dict) and section.get("config_file") == source,
          "The specialist registration has changed. Reload first.")
    del expected["agents"][key]
    lines = data.decode("utf-8").splitlines(keepends=True)
    header = "[agents." + key + "]"
    matches = [i for i,line in enumerate(lines) if re.sub(r"\s+", "", line.split("#",1)[0]) == header]
    check(len(matches) == 1, "Cannot safely remove this specialist from the current TOML layout.")
    start = matches[0]
    stop = next((i for i in range(start+1,len(lines)) if lines[i].lstrip().startswith("[")),len(lines))
    while stop > start+1 and (not lines[stop-1].strip() or lines[stop-1].lstrip().startswith("#")):
        stop -= 1
    if start and not lines[start-1].strip():
        start -= 1
    result = "".join(lines[:start] + lines[stop:]).encode("utf-8")
    after = doc(result)
    if not expected["agents"] and "agents" not in after:
        del expected["agents"]
    check(after == expected, "Removing this specialist would also change unrelated settings.")
    return result


def verify_role_file(rel, data):
    match = ROLE_PATH.fullmatch(rel)
    check(match, "Invalid specialist path.")
    role = doc(data)
    name = role.get("name", match.group(2))
    check(isinstance(name,str) and IDENT.fullmatch(name) and (not match.group(2) or name == match.group(2)),
          "Invalid specialist definition.")


def load_roles(files, shared, agents, name):
    sources = shared.copy()
    for key, settings in agents.items():
        if not isinstance(settings, dict) or "config_file" not in settings:
            continue
        source = settings["config_file"]
        if name and IDENT.fullmatch(key) and source == special_path(name, key):
            check(source in files, f"Missing specialist definition for {key} in {filename(name)}.")
            sources[key] = source
        elif key in shared:
            raise EditorError(f"External role override in {filename(name)}. Editing this setup is unsupported.")
    roles = []
    for key, source in sorted(sources.items()):
        role = doc(files[source])
        check(role.get("name", key) == key, f"The specialist name in {source} does not match {key}.")
        roles.append(dict(name=key, source=source, instructions=role.get("developer_instructions",""),
                          extraFields=sorted(role.keys() - ROLE_FIELDS),
                          description=role.get("description",""), model=role.get("model",""),
                          effort=role.get(REASON,"")))
    return roles


def template_role(existing, ref):
    # Resolve a saved profile and specialist by name. Never read a path from the form.
    profile = existing.get(ref["profile"])
    origin = next((r for r in profile["roles"] if r["name"] == ref["name"]), None) if profile else None
    check(origin, "The original specialist has changed. Reload before copying it.")
    return origin


def new_role(files, name, role, existing):
    key = role["name"]
    check(isinstance(key, str) and len(key) <= 64 and IDENT.fullmatch(key),
          "Use up to 64 letters, numbers, underscores or hyphens for a specialist name.")
    check(key.casefold() not in RESERVED_ROLES, f"{key} is a built-in agent or a reserved Codex setting.")
    path = special_path(name, key)
    check(not any(p.casefold() == path.casefold() for p in files), f"{path} already exists. Pick another name.")
    for config, raw in files.items():
        if config == delegation.PATH or "/" in config or (name and config not in ("config.toml", filename(name))):
            continue
        check(all(k.casefold() != key.casefold() for k in doc(raw).get("agents",{})),
              f"{key} is already configured in {config}. Pick another name.")
    for field in ("description", "instructions"):
        value = role.get(field)
        check(isinstance(value, str) and value.strip() and "\0" not in value,
              f"Enter {field} for {key}.")
    settings = {"name":key, "description":role["description"]}
    if role["model"]:
        settings["model"] = role["model"]
    if role["effort"]:
        settings[REASON] = role["effort"]
    settings["developer_instructions"] = role["instructions"]
    if role.get("template"):
        origin = template_role(existing, role["template"])
        extras = origin["extraFields"]
        check(set(extras) <= TEMPLATE_FIELDS,
              "This specialist has additional settings the editor cannot copy safely. Use a blank specialist.")
        source = doc(files[origin["source"]])
        settings.update({field: source[field] for field in extras})
    content = "".join(f"{field} = {literal(value)}\n" for field,value in settings.items()).encode()
    check(doc(content) == settings, f"Couldn’t encode {key}. Nothing was saved.")
    return path, content


def catalog_info(files, cfg, name, lead, catalog):
    ref = cfg.get(CATALOG)
    if not ref:
        return "default", "", "", False
    if ref == catalog_path(name):
        try:
            saved_model, effort = read_pin(files.get(ref), name)
        except ValueError:
            pass
        else:
            try:
                stale = snapshot(catalog["models"], name, saved_model, effort) != files[ref]
            except ValueError:
                stale = True
            return "managed", saved_model, effort, stale
    return "external", "", "", False


def delete_profile(files, current, name):
    check(isinstance(name, str) and IDENT.fullmatch(name), "Choose a saved, named profile to delete.")
    profile = next((p for p in current["profiles"] if p["name"] == name), None)
    check(profile, "Profile no longer exists. Reload settings.")
    target = filename(name)
    # Detach the profile first. Undo restores its dependencies before the profile.
    changes = {target: None}
    registrations = doc(files[target]).get("agents", {})
    for role in profile["roles"]:
        key = role["name"]
        source = special_path(name, key)
        settings = registrations.get(key)
        if isinstance(settings, dict) and settings.get("config_file") == source:
            verify_role_file(source, files[source])
            changes[source] = None
    if profile["catalog"] == "managed":
        changes[catalog_path(name)] = None
    return changes


def rename_profile(home, files, current, rename):
    """Move just the files owned by this profile, preserving its raw settings."""
    check(isinstance(rename, dict) and set(rename) == {"from", "to"}, "Invalid profile rename.")
    old, new = rename["from"], rename["to"]
    check(isinstance(new, str) and 0 < len(new) <= 64 and IDENT.fullmatch(new),
          "Use up to 64 letters, digits, underscores or hyphens for the new profile name.")
    removals = delete_profile(files, current, old)
    data = files[filename(old)]
    # An external reference must not become a managed file just because the
    # profile acquired the name embedded in its path.
    cfg = doc(data)
    agents = doc(files.get("config.toml", b"")).get("agents", {}) | cfg.get("agents", {})
    for key, settings in agents.items():
        if IDENT.fullmatch(key) and isinstance(settings, dict):
            check(settings.get("config_file") != special_path(new, key),
                  f"The new name would take ownership of the external specialist {key}. Choose another name.")
    check(cfg.get(CATALOG) != catalog_path(new),
          "The new name would take ownership of an external model catalog. Choose another name.")
    changes = {}
    for source in removals:
        if source == filename(old):
            continue
        if source == catalog_path(old):
            # Keep the exact model list, even if the global cache has since changed.
            slug, effort = read_pin(files[source], old)
            destination = catalog_path(new)
            changes[destination] = snapshot(json.loads(files[source])["models"], new, slug, effort)
            data = patch(data, "", {CATALOG:destination})
        else:
            key = ROLE_PATH.fullmatch(source).group(2)
            destination = special_path(new, key)
            changes[destination] = files[source]
            data = patch(data, "agents."+key, {"config_file":destination})
    changes[filename(new)] = data
    existing = {path.casefold() for path in files}
    for path in changes:
        check(path.casefold() not in existing and not (home/path).exists() and not (home/path).is_symlink(),
              f"{path} already exists. Choose another profile name.")
        check(all(not (home/parent).is_symlink() for parent in Path(path).parents),
              "Cannot safely edit a symlinked profile folder.")
    # Publish the new profile after its dependencies. Detach the old one first
    # on removal so both the forward transaction and Undo have valid references.
    changes.update(removals)
    # Catch existing references to the new name that would immediately block Undo.
    check_references(home, files | changes, {path: files.get(path) for path in changes})
    return changes


def check_references(home, files, changes):
    effective = files | changes
    configs = {k:doc(v) for k,v in effective.items() if k != delegation.PATH and "/" not in k and v is not None}
    shared = {doc(v)["name"] for k,v in effective.items() if k.startswith("agents/") and v is not None}
    for rel in changes:
        match = CATALOG_PATH.fullmatch(rel)
        if match:
            name = match.group(1) or ""
            protect_shared(home, rel, filename(name), configs)
        deleting_profile = changes[rel] is None and PROFILE_PATH.fullmatch(rel)
        if deleting_profile:
            name = rel.removesuffix(".config.toml")
            protect_shared(home, rel, rel, configs)
            for config, cfg in configs.items():
                selected = cfg.get("profile")
                check(not isinstance(selected, str) or selected.casefold() != name.casefold(),
                      f"{config} selects {name}. Change that setting first.")
        elif not rel.startswith(("agents/", "profile-editor-roles/")):
            continue
        elif changes[rel] is None:
            # A description-only [agents.name] table can still register a role in Codex.
            # Removing a global file must leave only explicit, independent profile copies.
            scope, local_key = ROLE_PATH.fullmatch(rel).groups()
            removed = doc(files[rel]).get("name", local_key)
            # For a deleted profile only actual path references matter, checked below.
            registrations = {} if scope and filename(scope) not in configs else configs
            for config, cfg in registrations.items():
                if scope and config not in ("config.toml", filename(scope)):
                    continue
                registration = cfg.get("agents", {}).get(removed)
                if registration is None:
                    continue
                # Undoing a private override can restore a description for a real shared role.
                if scope and removed in shared and isinstance(registration, dict) and "config_file" not in registration:
                    continue
                owner = config.removesuffix(".config.toml")
                check(not scope and config != "config.toml" and isinstance(registration, dict)
                      and registration.get("config_file") == special_path(owner, removed),
                      f"{removed} is also declared in {config}. Review [agents.{removed}] there before removing it.")
        target = str((home / rel).resolve()).casefold()
        for config, cfg in configs.items():
            for key, settings in cfg.get("agents", {}).items():
                if not isinstance(settings, dict) or not settings.get("config_file"):
                    continue
                ref = settings["config_file"]
                if str((home / Path(ref).expanduser()).resolve()).casefold() != target:
                    continue
                owner = config.removesuffix(".config.toml")
                check(changes[rel] is not None and config != "config.toml" and rel == ref == special_path(owner,key),
                      f"{config} also uses {rel}. No files changed.")


def undo_info(backup):
    try:
        info = backup.lstat()
    except FileNotFoundError:
        return None
    return info if stat.S_ISREG(info.st_mode) else None


def undo_status(info):
    # These attributes survive publishing the temporary file by link or rename.
    # Use them to identify the copy shown in Settings without reading its contents.
    if info is None:
        return {"undo": False, "undoVersion": None}
    version = fingerprint([info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns])
    return {"undo": True, "undoVersion": version}


def state(files, catalog):
    models = []
    defaults = {}
    for model in catalog["models"]:
        if model.get("visibility") != "list" or not model.get("supported_reasoning_levels"):
            continue
        choices = regular(model)
        if not choices:
            continue
        preferred = model.get("default_reasoning_level")
        if preferred not in choices:
            preferred = "medium" if "medium" in choices else choices[0]
        defaults[model["slug"]] = preferred
        models.append(dict(id=model["slug"], efforts=[e["effort"] for e in model["supported_reasoning_levels"]],
                           defaultEffort=preferred, ultraDefault=ultra_default(model)))
    check(models,"No visible models. Open Codex and refresh the model picker first.")
    # Treat missing global settings as a draft. The revision and Undo must still
    # distinguish an absent config from an existing, zero-byte config.
    # Keep new and restored profiles in the same sidebar order as a fresh load.
    configs = {"config.toml": files.get("config.toml", b"")}
    configs.update((path, files[path]) for path in sorted(files) if "/" not in path and path.endswith(".config.toml"))
    root = doc(configs["config.toml"])
    role_files = {}
    for path, data in files.items():
        if path.startswith("agents/"):
            key = doc(data)["name"]
            check(IDENT.fullmatch(key) and key not in role_files, "Unsupported or duplicate specialist name.")
            role_files[key] = path
    profiles = []
    for path, data in configs.items():
        name = "" if path=="config.toml" else path.removesuffix(".config.toml")
        filename(name)
        cfg = doc(data)
        agents = {**root.get("agents",{}), **cfg.get("agents",{})}
        lead = cfg.get("model",root.get("model",models[0]["id"]))
        effort = cfg.get(REASON,root.get(REASON,defaults.get(lead, models[0]["defaultEffort"])))
        catalog_source, saved_model, pin, stale = catalog_info(files, cfg, name, lead, catalog)
        roles = load_roles(files, role_files, agents, name)
        profiles.append(dict(name=name,model=lead,effort=effort,limit=agents.get(LIMIT,4),
                         catalog=catalog_source,catalogModel=saved_model,catalogEffort=pin,catalogStale=stale,
                         ultraEffort=pin if effort == "ultra" and saved_model==lead else "",
                         defaultModel=agents.get(DEFAULT,""),defaultEffort=agents.get(EFFORT,""),roles=roles))
    guide = files.get(delegation.PATH, b"")
    if delegation.START in guide and delegation.section() not in guide.replace(b"\r\n", b"\n"):
        profiles[0]["delegationStale"] = True
    return dict(profiles=profiles,models=models,revision=revision(files,catalog),fetched=catalog.get("fetched_at",""),
                reservedRoles=sorted(RESERVED_ROLES))


def plan(files, current, draft, overwrite, catalog):
    name = draft["name"]
    target = filename(name)
    existing = {p["name"]:p for p in current["profiles"]}
    check(not any(n.casefold()==name.casefold() and n!=name for n in existing), "Name differs only in capitalization.")
    check(target not in files or overwrite is True,"This profile already exists. Review it before replacing.")
    check(type(draft["limit"]) is int and draft["limit"]>0, "Choose a positive whole number of subagents.")
    levels = {m["id"]:m["efforts"] for m in current["models"]}
    def validate(slug, effort):
        check(slug in levels and effort in levels[slug], "Unsupported model and effort combination.")
    validate(draft["model"],draft["effort"])
    generic = draft["defaultModel"] or draft["model"]
    check(generic in levels,"Unknown helper model.")
    if draft["defaultEffort"]:
        validate(generic,draft["defaultEffort"])
    def validate_specialist(role, inherited=False):
        actual = role["model"] or generic
        effort = role["effort"] or draft["defaultEffort"]
        if inherited:
            check(actual in levels and (not effort or effort in levels[actual]),
                  f'The global {role["name"]} specialist would use an unsupported model or effort. '
                  'Choose compatible subagent defaults or keep this override.')
        check(actual in levels,"Unknown specialist model.")
        if effort:
            validate(actual, effort)
    base = existing[""]
    shared = {r["name"]:r for r in base["roles"]}
    original = existing.get(name, base)
    roles = {r["name"]:r for r in original["roles"]}
    check(all(isinstance(r.get("name"), str) for r in draft["roles"]), "Enter a specialist name.")
    names = [r["name"].casefold() for r in draft["roles"]]
    check(len(names) == len(set(names)), "A specialist with this name already exists.")
    check(sorted(r["name"] for r in draft["roles"] if r.get("new") is not True) == sorted(roles),
          "Specialist list changed. Reload first.")
    # Adding or removing a role must not pin inherited defaults or refresh a catalog.
    role_change = any(r.get("new") is True or r.get("remove") is True for r in draft["roles"])
    refreshing = not name and base.get("delegationStale") and draft.get("refreshDelegation")
    keep_settings = name in existing and (role_change or refreshing) and all(
        draft.get(k) == original.get(k) for k in ("model","effort","ultraEffort","limit","defaultModel","defaultEffort"))
    changes = {}
    edits = {"model":draft["model"],REASON:draft["effort"]}
    pin = draft.get("ultraEffort", "")
    catalog_source = existing.get(name, {}).get("catalog", "default")
    ref = catalog_path(name)
    if not keep_settings and (pin or catalog_source == "managed"):
        check(catalog_source == "managed" or (catalog_source != "external" and base["catalog"] != "external"),
              "This profile uses an external catalog. Its Ultra effort is managed there.")
        check(catalog_source == "managed" or ref not in files, "An unrelated catalog already exists at this path.")
        if pin:
            check(draft["effort"] == "ultra", "An Ultra effort requires Ultra mode.")
            changes[ref] = snapshot(catalog["models"], name, draft["model"], pin)
            edits[CATALOG] = ref
        else:
            edits[CATALOG] = None
    data = files.get(target, b"")
    if not keep_settings:
        data = patch(data, "", edits)
    for key in ("defaultModel","defaultEffort"):
        check(not (name and base[key] and not draft[key]),"A profile cannot clear an inherited default.")
    if not keep_settings:
        data = patch(data,"agents",{LIMIT:draft["limit"],DEFAULT:draft["defaultModel"] or None,
                                   EFFORT:draft["defaultEffort"] or None})
    removals = []
    for r in draft["roles"]:
        key = r["name"]
        creating = r.get("new") is True
        if r.get("remove") is True:
            check(not creating and name in existing, "Only saved specialists can be removed.")
            source = roles[key]["source"]
            check(r.get("source") == source, "Specialist source changed. Reload before removing it.")
            verify_role_file(source, files[source])
            if name:
                check(source == special_path(name, key), "Manage inherited specialists in Global defaults.")
                if key in shared:
                    validate_specialist(shared[key], inherited=True)
                data = remove_registration(data, key, source)
            else:
                check(source.startswith("agents/"), "Invalid global specialist.")
            removals.append(source)
            continue
        validate_specialist(r)
        copying = not creating and name not in existing and r.get("template")
        if not creating and not copying and all(r[k]==roles[key][k] for k in ("model","effort")):
            continue
        check(r["effort"] not in ("ultra","persistent"), "Choose a reasoning effort for the specialist.")
        if creating:
            role_path, content = new_role(files, name, r, existing)
            description = r["description"]
            register = True
        else:
            origin = template_role(existing, r["template"]) if copying else roles[key]
            check(origin["name"] == key, "The override must match its original specialist.")
            source = origin["source"]
            description = origin["description"]
            role_path = special_path(name,key) if name else source
            check(source == role_path or role_path not in files, f"{role_path} already exists. Reload first.")
            content = patch(files[source],"",{"model":r["model"] or None,REASON:r["effort"] or None})
            register = role_path != source
        if name and register:
            data = patch(data,"agents."+key,{"config_file":role_path,"description":description})
        changes[role_path] = content
    if target in files or data:
        changes[target] = data
    # Detach registrations first. Undo reverses the write order.
    for source in removals:
        changes[source] = None
    if not keep_settings and catalog_source == "managed" and not pin:
        changes[ref] = None
    # Replace an older generated list only when the user reviews that change.
    if refreshing:
        changes[delegation.PATH] = delegation.refresh(files[delegation.PATH])
    return {k:v for k,v in changes.items() if files.get(k)!=v}


def write_one(path,before,after, *, mode=None):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    check(not path.is_symlink() and (path.read_bytes() if path.exists() else None)==before,
          f"{path.name} changed. Reload to avoid overwriting another edit.")
    if after is None:
        path.unlink()
        return
    handle = tempfile.NamedTemporaryFile(dir=path.parent,delete=False)
    tmp = Path(handle.name)
    try:
        with handle:
            handle.write(after)
            if mode is not None:
                os.fchmod(handle.fileno(), mode)
        # Capture metadata before committing so a failed stat cannot mask a successful save.
        info = tmp.stat()
        if before is None:
            os.link(tmp,path)
        else:
            tmp.replace(path)
        return info
    finally:
        tmp.unlink(missing_ok=True)


def setup_delegation(home, files):
    """Run under the normal writer lock. Preserve the last user-initiated Undo."""
    path = home / delegation.PATH
    override = home / "AGENTS.override.md"
    before = files.get(delegation.PATH)
    try:
        # Don't install a dormant rule beneath a higher-priority global guide.
        if override.is_symlink() or (override.exists() and (not override.is_file() or override.stat().st_size)):
            return "skipped"
        mode = None
        if path.is_symlink() or path.exists():
            info = path.lstat()
            if (before is None or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.getuid() or not os.access(path, os.W_OK)):
                return "skipped"
            mode = info.st_mode & 0o777
        after = delegation.initial_update(before or b"")
        if after is None:
            return "existing"
        # A prior version could remove its rule. Recreating it now would
        # invalidate the file digest and prevent restoring that user's save.
        backup = home / UNDO
        if undo_info(backup) and delegation.PATH in json.loads(backup.read_bytes()):
            return "skipped"
        write_one(path, before, after, mode=mode)
    except (ValueError, OSError, TypeError):
        return "skipped"
    files[delegation.PATH] = after
    return "added"


def request(home, message):
    if message["action"] not in ("firstLaunch", "save", "undo", "clearUndo"):
        return process_request(home, message)
    if message["action"] == "firstLaunch" and not home.is_dir():
        return process_request(home, {"action":"load"})
    # Coordinate writers across app instances without leaving a lock file in the Codex home.
    folder = os.open(home, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise EditorError("Another window is updating settings. Try again when it finishes.") from None
        return process_request(home, message)
    finally:
        os.close(folder)


def process_request(home, message):
    files = read_files(home)
    action = message["action"]
    scope = message.get("scope", "")
    if "tools" in message:
        check(action in ("preview", "save") and set(message) == {"action", "revision", "scope", "tools"},
              "Review tool switches separately for one profile.")
    if action == "catalog":
        kind = message.get("kind")
        profiles = ((path.removesuffix(".config.toml"), doc(data)) for path, data in files.items()
                    if PROFILE_PATH.fullmatch(path))
        items, issues = library_records(home, files.get("config.toml", b""), kind,
                                        details=True, catalog_profiles=profiles)
        rows = public_items(items)
        if kind in ("skills", "mcps"):
            add_git_authors(kind, rows)
        elif kind == "plugins":
            add_plugin_icons(home, rows)
        for row in rows:
            for key in ("enabled", "editable", "disabledByPlugin"):
                row.pop(key, None)
        return {kind:rows, "issues":issues}
    if action in LIBRARIES:
        target = library_target(files, scope)
        defaults = files.get("config.toml", b"")
        items, issues = library_records(home, defaults, action, scope, files.get(target, b""),
                                        details=message.get("details", True))
        plugins = doc(defaults).get("plugins") if scope and action != "plugins" else None
        return {action:public_items(items, global_plugins=plugins), "issues":issues}
    cache = home/"models_cache.json"
    try:
        catalog = json.loads(cache.read_bytes())
    except (FileNotFoundError, ValueError) as error:
        raise EditorError("Open Codex, sign in and refresh the model picker, then try again. "
                          "Kittiwake needs models_cache.json in your Codex home.") from error
    check(isinstance(catalog, dict) and isinstance(catalog.get("models"), list),
          "Unexpected model catalog. Refresh the model picker in Codex and try again.")
    backup = home/UNDO
    current = state(files, catalog) | undo_status(undo_info(backup))
    if action == "firstLaunch":
        # Validate the home and model cache before making any first-run change.
        current["delegationSetup"] = setup_delegation(home, files)
        current["revision"] = revision(files, catalog)
        return current
    if action=="load":
        return current
    check(message.get("revision")==current["revision"],"Settings changed outside this window. Reload first.")
    check(not backup.is_symlink() and (not backup.exists() or backup.is_file()), "Invalid undo file.")
    if action == "clearUndo":
        check(current["undo"] and message.get("undoVersion") == current["undoVersion"],
              "The undo copy changed. Reload settings before deleting it.")
        backup.unlink()
        return undo_status(None)
    previous = backup.read_bytes() if action in ("save", "undo") and current["undo"] else None
    if action=="undo":
        check(previous,"No previous edit to undo.")
        try:
            undo = json.loads(previous)
        except ValueError:
            raise EditorError("Couldn’t read the undo copy. Check the file or delete it in Settings.") from None
        check(isinstance(undo, dict) and undo, "The undo copy is invalid. Check the file or delete it in Settings.")
        changes = {}
        for path, entry in undo.items():
            match = CATALOG_PATH.fullmatch(path)
            role_path = ROLE_PATH.fullmatch(path)
            restorable = match or role_path or PROFILE_PATH.fullmatch(path) or path == delegation.PATH
            check((path in files or (restorable and entry["before"] is not None))
                  and digest(files.get(path))==entry["after"],"Files changed since installation. Undo stopped.")
            changes[path] = base64.b64decode(entry["before"], validate=True) if entry["before"] is not None else None
            if role_path and path not in files:
                verify_role_file(path, changes[path])
            if match and changes[path] is not None:
                name = match.group(1) or ""
                read_pin(changes[path], name)
        check_references(home, files, changes)
        journal = None
    else:
        check(action in ("save","preview"),"Unknown action.")
        if "renameProfile" in message:
            check(not {"profile", "library", "changes", "deleteProfile", "scope"} & message.keys(),
                  "Review a profile rename separately.")
            changes = rename_profile(home, files, current, message["renameProfile"])
        elif "deleteProfile" in message:
            check("profile" not in message and "library" not in message and "changes" not in message,
                  "Review profile deletion separately.")
            changes = delete_profile(files, current, message["deleteProfile"])
        elif "tools" in message or "library" in message:
            check("profile" not in message, "Review profile settings separately.")
            target = library_target(files, scope)
            if "library" in message:
                check(message["library"] in LIBRARIES, "Unknown inventory.")
                tools = {message["library"]:message.get("changes")}
            else:
                tools = message["tools"]
            changes = {target:tools_plan(home, files.get("config.toml", b""), tools,
                                         scope=scope, local=files.get(target, b""))}
        else:
            draft = message["profile"]
            changes = plan(files, current, draft, message.get("overwrite"), catalog)
            if "tools" in draft:
                # A new profile starts with global tools. Install its choices
                # with the model and specialist files in one reviewed save.
                target = filename(draft["name"])
                check(draft["name"] and target not in files, "Invalid new profile switches.")
                changes[target] = tools_plan(home, files.get("config.toml", b""), draft["tools"],
                                             local=changes[target], new=True)
        if delegation.PATH in changes:
            path = home / delegation.PATH
            check(not path.is_symlink() and (not path.exists() or path.is_file()),
                  "Cannot safely edit a symlink or non-regular AGENTS.md.")
        check_references(home, files, changes)
        if action=="preview":
            preview = {"files":list(changes), "removed":[k for k,v in changes.items() if v is None]}
            if delegation.PATH in changes and delegation.START in (changes[delegation.PATH] or b""):
                preview["delegation"] = delegation.section().decode()
            return preview
        if not changes:
            return current
        journal = json.dumps({p:{"before":base64.b64encode(files[p]).decode() if p in files else None,
                                 "after":digest(data)} for p,data in changes.items()}).encode()
    # Undo restores the model list before its reference and deletes it after the reference.
    if action == "undo":
        changes = dict(reversed(list(changes.items())))
    for rel in changes:
        for parent in Path(rel).parents:
            check(not (home/parent).is_symlink(), "Cannot safely edit a symlinked profile folder.")
    updated = dict(files)
    for path,data in changes.items():
        if data is None:
            updated.pop(path,None)
        else:
            updated[path] = data
    result = state(updated,catalog)
    check(revision(read_files(home),json.loads(cache.read_bytes()))==current["revision"],
          "Settings changed. Reload first.")
    written = []
    try:
        for path,data in changes.items():
            write_one(home/path,files.get(path),data)
            written.append(path)
        info = write_one(backup,previous,journal)
    except BaseException:
        for path in reversed(written):
            write_one(home/path,changes[path],files.get(path))
        raise
    return result | undo_status(info)


if __name__=="__main__":
    os.umask(0o077)
    try:
        home=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
        print(json.dumps(request(home,json.load(sys.stdin))))
    # Only display errors we wrote. Parser and OS exceptions can include keys and private paths.
    except EditorError as e:
        print(json.dumps({"error":str(e)}))
    except tomllib.TOMLDecodeError:
        print(json.dumps({"error":"Couldn’t parse the settings. Check the TOML syntax in your Codex home."}))
    except OSError:
        print(json.dumps({"error":"Couldn’t access the settings. Check file permissions and available disk space."}))
    except Exception:
        print(json.dumps({"error":"Unexpected profile format. Check the local TOML and model catalog."}))
