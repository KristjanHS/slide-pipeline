# slide-pipeline

Builds PowerPoint decks from a directory of Markdown and JSON content.
A deck rendered with it: [Agents do the typing; I decide how it is checked](https://github.com/KristjanHS/talks/tree/main/agentic-delivery-meetup).

The pipeline:

1. A **content root** holds the source material: atoms (short Markdown notes with frontmatter),
   a slot order, a narrative brief and a policy file.
2. The engine bundles and parses it, then writes **packs**: Markdown files sized for one manual
   LLM turn. The model call is not part of this repo; you paste a pack into a model of your choice.
3. The model's answer is filed back as **slide JSON**. The engine audits each slide against the
   sections it cites and assembles a deck spec.
4. The spec renders to a `.pptx` with a **receipt** (the form drawn on each slide), which is
   reconciled against the spec. The file is then checked against vendored OOXML **XSD** schemas,
   and a **fit proof** measures the drawn geometry (text sized to its box, shapes inside the
   slide) instead of relying on someone eyeballing a render.

`examples/sample-deck/` is a small synthetic content root that runs end to end.

## Prerequisites

- Python 3.12
- `fc-match` (fontconfig) and the Carlito and Caladea fonts
- LibreOffice Impress and `pdftoppm` (poppler-utils), for `make render` and `make test`

On Debian or Ubuntu:

```sh
sudo apt-get install fontconfig fonts-crosextra-carlito fonts-crosextra-caladea
sudo apt-get install libreoffice-impress poppler-utils
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The Makefile runs everything through `.venv/bin/python`.

## Usage

```sh
make sample        # render the committed sample spec to dist/sample.pptx, then validate it
make sample-full   # the whole chain on the sample content root, with no model call
make render        # make sample, then render each slide of dist/sample.pptx to a PNG
make test          # unit tests; needs .venv and soffice, or some tests skip
```

`make sample-full` runs bundle, parse, pack, spec and render against `examples/sample-deck/` and
writes its output under `dist/sample-full/`. With no model call, no slide JSON is filed, so every
content slide renders as a `todo` placeholder. To file a model's slide JSON (the reply to a pack),
run `.venv/bin/python scripts/deck2/merge2.py <return.json>`; it writes `content/deck/slides/` in
the content root, and the next spec and render pick it up.

## Your own content

A content root is laid out like `examples/sample-deck/`:

- `content/`: atoms, `deck.json`, the narrative brief, the policy file, and the required
  `content/deck/media.json` (spec assembly refuses a root without it)
- `sources/`: generated, never authored. Packs go to `sources/deck-upload/packs/`, and slug maps
  filed from model returns go to `sources/deck-upload/src-map.json`
- `dist/`: build output

`make sample-full SAMPLE_ROOT=/path/to/root` runs the whole chain on your own root. That target sets
`SLIDE_CONTENT_ROOT` from `SAMPLE_ROOT`, so an exported `SLIDE_CONTENT_ROOT` is ignored there. When
you run the scripts under `scripts/deck/` and `scripts/deck2/` directly, they read every content
path relative to `SLIDE_CONTENT_ROOT`, or to the current directory when it is unset.

## Limitations

- No model call is included. Packs are pasted into a model by hand and the reply is filed back
  with `merge2.py`.
- Without filed slide JSON, every content slide renders as a `todo` placeholder.
- Set up and run on Debian or Ubuntu only. It needs the Carlito and Caladea fonts, and
  `make render` and `make test` need LibreOffice.

## License

MIT, see `LICENSE`.
