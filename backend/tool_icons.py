"""Small, display-only images from the installed plugin cache."""
from base64 import b64encode
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET

from backend.mcp_details import installed_plugin


MAX_ICON_BYTES = 1024 * 1024
SVG_NS = "http://www.w3.org/2000/svg"
SHAPES = set("path rect circle ellipse line polyline polygon".split())
ELEMENTS = SHAPES | {"svg", "g", "defs", "linearGradient", "radialGradient", "stop"}
ATTRIBUTES = set("""width height viewBox preserveAspectRatio d points x y x1 y1 x2 y2 cx cy r rx ry
    transform fill fill-rule fill-opacity stroke stroke-width stroke-linecap stroke-linejoin
    stroke-opacity stroke-miterlimit opacity clip-rule shape-rendering id gradientUnits
    gradientTransform offset stop-color stop-opacity aria-hidden""".split())


def has_artwork(node, fill="black", stroke="none"):
    # Definitions and gradients don't paint anything on their own.
    fill, stroke = node.get("fill", fill), node.get("stroke", stroke)
    if node.tag in SHAPES:
        return fill != "none" or stroke != "none"
    return node.tag in ("svg", "g") and any(has_artwork(child, fill, stroke) for child in node)


def static_svg(data):
    # Rebuild only static geometry. Never forward scripts, styles, links, entities
    # or processing instructions from a plugin into the web view.
    source = data.decode("utf-8")
    if "\0" in source or "<!DOCTYPE" in source:
        return None
    root = ET.fromstring(source)
    if root.tag != f"{{{SVG_NS}}}svg":
        return None
    for style in root.findall(f"{{{SVG_NS}}}style"):
        root.remove(style)
        # Keep monochrome paths visible in either theme when their CSS is removed.
        root.attrib.setdefault("fill", "#808080")
    for node in root.iter():
        node.tag = node.tag.removeprefix(f"{{{SVG_NS}}}")
        if node.tag not in ELEMENTS or not ATTRIBUTES.issuperset(node.attrib):
            return None
        for value in node.attrib.values():
            if not re.fullmatch(r"[\w.,%#+()\s-]+", value):
                return None
            if "url" in value.lower() and not re.fullmatch(r"url\(#[\w.-]+\)", value):
                return None
        node.text = node.tail = None
    root.set("xmlns", SVG_NS)
    return ET.tostring(root, encoding="utf-8") if has_artwork(root) else None


def local_icon(root, value):
    if not isinstance(value, str) or ":" in value:
        return None
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or path.suffix.lower() not in (".png", ".svg"):
        return None
    file = root/path
    try:
        if file.resolve(strict=True) != file or not file.is_file():
            return None
        with file.open("rb") as stream:
            data = stream.read(MAX_ICON_BYTES + 1)
        if len(data) > MAX_ICON_BYTES:
            return None
        if file.suffix.lower() == ".png":
            if len(data) < 33 or not data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"):
                return None
            if not all(0 < size <= 2048 for size in struct.unpack_from(">II", data, 16)):
                return None
            mime = "png"
        else:
            data = static_svg(data)
            if not data or len(data) > MAX_ICON_BYTES:
                return None
            mime = "svg+xml"
        return f"data:image/{mime};base64," + b64encode(data).decode("ascii")
    except (OSError, RuntimeError, ValueError, ET.ParseError):
        return None


def add_plugin_icons(home, rows):
    # Share each icon across its tools in the catalog, with a bound on the
    # entire response even if many installed plugins declare large images.
    remaining = 4 * MAX_ICON_BYTES
    for row in rows:
        match = installed_plugin(home, row["name"]+"@"+row["marketplace"], row["version"])
        if not match:
            continue
        manifest, info = match
        interface = info.get("interface")
        if not isinstance(interface, dict):
            continue
        for suffix in ("", "Dark"):
            for field in ("logo", "composerIcon"):
                icon = local_icon(manifest.parents[1], interface.get(field+suffix))
                if icon and len(icon) <= remaining:
                    row["icon"+suffix] = icon
                    remaining -= len(icon)
                    break
