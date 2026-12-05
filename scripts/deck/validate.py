#!/usr/bin/env python3
"""Validate a built .pptx as a FILE, not as geometry.

Usage:
  validate.py deck.pptx [--structural-only]

proof.py measures what the slides draw; a deck can measure clean and still be a package
PowerPoint refuses to open. This is the other defect class, in two arms:

  structural (stdlib only)
    - every Relationship target resolves to a part in the zip (TargetMode="External" excluded)
    - every `r:*` attribute value in a part names an Id of that part's own .rels
    - `p:sldLayoutId/@id`, `p:sldMasterId/@id`, `p:sldId/@id` are unique across the package
    - every part has a `[Content_Types].xml` Override, or a Default for its extension that is
      more specific than the generic `application/xml` python-pptx writes for `.xml`
  xsd (lxml + the vendored schemas under scripts/deck/schemas/, see its README)
    - every XML part whose root namespace has a vendored schema validates against it

Exit 0 with a one-line count; exit 1 listing every finding as `<part>: <what>`.
`--structural-only` skips the xsd arm (runs without lxml).
"""

import posixpath
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SCHEMAS = Path(__file__).resolve().parent / "schemas"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_PML = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_DML = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_APP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"

# root namespace -> the vendored entry schema that declares it (pml.xsd imports dml-main,
# so theme/tableStyles parts validate through the same compiled schema)
XSD_FOR_NS = {
    NS_PML: "pml.xsd",
    NS_DML: "pml.xsd",
    NS_CT: "opc-contentTypes.xsd",
    NS_PKG_REL: "opc-relationships.xsd",
    NS_APP: "shared-documentPropertiesExtended.xsd",
}
NS_CORE = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
# The ONLY root namespace allowed to lack a vendored schema: core.xml's Dublin Core
# imports are network-only, so it cannot be validated offline. Anything else unmapped
# is a finding -- a slide whose root xmlns is corrupted must not validate clean.
SKIP_ROOT_NS = {NS_CORE}
GENERIC_XML = "application/xml"
UNIQUE_IDS = ("sldLayoutId", "sldMasterId", "sldId", "notesMasterId")


def is_xml(name: str) -> bool:
    return name.endswith(".xml") or name.endswith(".rels")


def rels_name(part: str) -> str:
    d, f = posixpath.split(part)
    return posixpath.join(d, "_rels", f + ".rels")


def resolve(part: str, target: str) -> str:
    base = posixpath.dirname(part)
    return posixpath.normpath(posixpath.join(base, target)).lstrip("/")


def structural(z: zipfile.ZipFile) -> list[str]:
    names = set(z.namelist())
    findings: list[str] = []
    roots = {n: ET.fromstring(z.read(n)) for n in names if is_xml(n)}  # nosec B314  # own pptx

    # relationship targets + the source part of every .rels
    for n, root in roots.items():
        if not n.endswith(".rels"):
            continue
        source = (
            ""
            if n == "_rels/.rels"
            else posixpath.join(
                posixpath.dirname(posixpath.dirname(n)),
                posixpath.basename(n)[: -len(".rels")],
            )
        )
        for rel in root.findall(f"{{{NS_PKG_REL}}}Relationship"):
            if rel.get("TargetMode") == "External":
                continue
            target = resolve(source, rel.get("Target", ""))
            if target not in names:
                findings.append(f"{n}: {rel.get('Id')} targets missing part {target}")

    # every r:* reference names an Id in the part's own .rels
    for n, root in roots.items():
        if n.endswith(".rels"):
            continue
        ids = set()
        rels = rels_name(n)
        if rels in roots:
            ids = {
                r.get("Id")
                for r in roots[rels].findall(f"{{{NS_PKG_REL}}}Relationship")
            }
        for el in root.iter():
            for attr, val in el.attrib.items():
                if attr.startswith(f"{{{NS_REL}}}") and val not in ids:
                    findings.append(
                        f"{n}: dangling {attr.split('}')[1]}={val!r} on <{el.tag.split('}')[-1]}>"
                    )

    # every root namespace is one the xsd arm has a schema for (or is in SKIP_ROOT_NS):
    # the xsd arm can only skip an unmapped root, so THIS arm must be the one to say a
    # part's root xmlns names no schema we vendored -- stdlib, so the gate sees it too.
    for n, root in sorted(roots.items()):
        ns = root.tag[1:].partition("}")[0] if root.tag.startswith("{") else ""
        if ns not in XSD_FOR_NS and ns not in SKIP_ROOT_NS:
            findings.append(f"{n}: no vendored schema for root namespace {ns}")

    # unique layout/master/slide ids across the package
    seen: dict[tuple[str, str], str] = {}
    for n, root in sorted(roots.items()):
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            if tag in UNIQUE_IDS and el.get("id"):
                key = (tag, el.get("id"))
                if key in seen:
                    findings.append(
                        f"{n}: duplicate {tag} id={el.get('id')} (also in {seen[key]})"
                    )
                else:
                    seen[key] = n

    # [Content_Types].xml coverage
    ct = roots.get("[Content_Types].xml")
    if ct is None:
        findings.append("[Content_Types].xml: missing")
    else:
        defaults = {
            d.get("Extension", "").lower(): d.get("ContentType", "")
            for d in ct.findall(f"{{{NS_CT}}}Default")
        }
        overrides = {
            o.get("PartName", "").lstrip("/")
            for o in ct.findall(f"{{{NS_CT}}}Override")
        }
        for n in sorted(names):
            if n == "[Content_Types].xml" or n.endswith("/"):
                continue
            ext = n.rsplit(".", 1)[-1].lower() if "." in n else ""
            # python-pptx writes `Default Extension="xml" ContentType="application/xml"`, so
            # an office part that lost its Override would still be "covered" -- by the generic
            # type PowerPoint cannot open it as. Only a specific Default counts.
            specific = ext in defaults and defaults[ext] != GENERIC_XML
            if n not in overrides and not specific:
                findings.append(
                    f"{n}: no [Content_Types] Override (or specific Default) covers it"
                )
        for o in sorted(overrides):
            if o not in names:
                findings.append(f"[Content_Types].xml: Override for missing part {o}")
    return findings


def xsd(z: zipfile.ZipFile) -> list[str]:
    from lxml import etree  # lazy: the structural arm must run on stdlib alone

    compiled: dict[str, etree.XMLSchema] = {}
    findings: list[str] = []
    for n in sorted(z.namelist()):
        if not is_xml(n):
            continue
        root = etree.fromstring(z.read(n))
        ns = etree.QName(root).namespace
        file = XSD_FOR_NS.get(ns)
        if file is None:
            continue  # nothing to validate against; structural() already reported any
            # root namespace outside SKIP_ROOT_NS (core.xml's Dublin Core is network-only)
        if file not in compiled:
            compiled[file] = etree.XMLSchema(etree.parse(str(SCHEMAS / file)))
        schema = compiled[file]
        if not schema.validate(root):
            first = schema.error_log.filter_from_errors()[0]
            findings.append(f"{n}: xsd {file} line {first.line}: {first.message}")
    return findings


def validate(path: str, structural_only: bool = False) -> int:
    with zipfile.ZipFile(path) as z:
        parts = sum(1 for n in z.namelist() if is_xml(n))
        findings = structural(z)
        if not structural_only:
            findings += xsd(z)
    for f in findings:
        print(f)
    if findings:
        print(f"validate: {len(findings)} finding(s) in {path}")
        return 1
    arms = "structural" if structural_only else "structural + xsd"
    print(f"validate: {parts} XML part(s) clean ({arms}) in {path}")
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if len(args) != 1 or flags - {"--structural-only"}:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(validate(args[0], "--structural-only" in flags))
