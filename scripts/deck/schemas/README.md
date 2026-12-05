# Vendored OOXML schemas — `validate.py`

The XSD pass in `scripts/deck/validate.py` validates every XML part of a built `.pptx` against
these schemas. They are the standard's own files, unmodified:

- `pml.xsd`, `dml-*.xsd`, `shared-*.xsd` — ISO/IEC 29500-4:2016 (Transitional), the namespace
  set python-pptx emits (`schemas.openxmlformats.org/.../2006/...`). Only the transitive import
  closure of `pml.xsd` plus the `docProps/app.xml` schema is vendored; wml/sml/vml/math are not.
- `opc-contentTypes.xsd`, `opc-relationships.xsd` — ECMA-376 4th edition, Part 2 (Open Packaging
  Conventions), for `[Content_Types].xml` and every `.rels` part.

Not vendored: `opc-coreProperties.xsd` (its Dublin Core imports point at network URLs, so the
schema cannot compile offline) — `docProps/core.xml` gets the structural checks only.

Licence: see `NOTICE`; the schema files are not covered by this repository's MIT licence. The
validator is written from the standard's part list.
