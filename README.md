# slide-pipeline

Builds PowerPoint decks from a directory of Markdown and JSON content.
A deck rendered with it: [Agents do the typing; I decide how it is checked](https://github.com/KristjanHS/talks/tree/main/agentic-delivery-meetup).

![Contact sheet of the sample deck: 23 slides, drawn by make sample-full](docs/sample-deck.png)

For developers who write talks from their own notes and let a model draft the slides. The build
refuses a slide with a number that is not in the sections it cites, and a quote that is not word for
word in a cited note.

## How it works

1. A **content root** holds the source material: atoms (short Markdown notes with frontmatter),
   a slot order, a narrative brief and a policy file.
2. The engine bundles and parses it, then writes a **pack**: one Markdown file for a model. The model
   call is not part of this repo; you give the pack to a model of your choice, twice: once for the
   outline, once for the slides.
3. The answers are filed back as an outline and **slide JSON**. The engine audits each slide against
   the sections it cites and assembles a deck spec.
4. The spec renders to a `.pptx` with a **receipt** (the form drawn on each slide), which is
   reconciled against the spec. The file is then checked against vendored OOXML **XSD** schemas,
   and a **fit proof** measures the drawn geometry (text sized to its box, shapes inside the
   slide) instead of relying on someone eyeballing a render.

## Prerequisites

- Python 3.12
- `fc-match` (fontconfig) and the Carlito and Caladea fonts
- LibreOffice Impress and `pdftoppm` (poppler-utils), for `make render`, `make proof` and `make test`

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
make sample-full   # the finished sample deck above: dist/sample-full/sample-full.pptx
make sample        # render the committed sample spec to dist/sample.pptx, then validate it
make render        # make sample, then render each slide of dist/sample.pptx to a PNG
make proof         # the fit proof on both sample decks; fails on text that spills or overlaps
make test          # unit tests; needs .venv and soffice, or some tests skip
```

`make sample-full` runs bundle, parse, pack, audit and render on `examples/sample-deck/`, a small
synthetic content root with its slides already filed. It calls no model.

## Build your own deck

Run everything from the repo directory. The steps share one shell variable, the new content root.

### 1. Copy the sample and write your content

```sh
export SLIDE_CONTENT_ROOT="$HOME/my-deck"
cp -r examples/sample-deck "$SLIDE_CONTENT_ROOT"
rm -r "$SLIDE_CONTENT_ROOT"/content/deck/{slides,authored,outline.json,outline.context.json}
rm -r "$SLIDE_CONTENT_ROOT"/content/{journey,sidecars,topics,measurements}
```

The last line removes optional source folders. These files are required; replace the gardening text in
each:

| File | What to put in it |
| --- | --- |
| `content/atoms/<name>.md` | one note per file, with the sample's frontmatter keys. `slot` is a slot id from `deck.json`, `rung` a rung from `rungs.json`, `audience` contains the policy's `AUDIENCE`. `## Evidence` holds one `>` paragraph: the only text a quote slide can quote |
| `content/deck.json` | the talk's title, date, room and thesis, then its `slots` (sections) in order |
| `content/rungs.json` | the progress steps of the talk; a slot may name one as its `rung` |
| `docs/vision.md` | the storyline: one paragraph starting `**The through-line` |
| `content/deck/narrative/brief-v1.json` | audience, big idea and `key_lines`, the claims the slides serve. `evidence`, `failure_ref` and `counter_evidence` hold ids from `index.json`; `failure_ref` may be null |
| `content/deck/narrative/index.json` | one row per claim or question, with a `ref` to its source such as `atom:<name>` |
| `content/deck/media.json` | one picture slide, always drawn. Set `slot` and `cites`, remove `after`. The picture goes to `dist/sample-full/media/<path>` and must be wide, about 5:1 |
| `content/deck-policy.json` | set `AUDIENCE`, `BANNED` (refused words) and `OUTLINE_EXAMPLE` (shown to the model). Set `CHART_ATOMS` to `{}`. Leave the rest |
| `content/prompts/deck-visuals.md` | keep as it is |

### 2. Write the pack

```sh
make pack SAMPLE_ROOT="$SLIDE_CONTENT_ROOT"
```

This writes `dist/sample-full/deck2.md`. Output always lands in `dist/sample-full/`, whichever root you
build.

### 3. Pass 1: the outline

Give the model `dist/sample-full/deck2.md` and your files in `content/atoms/`, with this prompt:

> Read deck2.md. Do pass 1: return the outline JSON described under "The v2 contract". Use only the
> files I gave you. Return only the JSON.

Save the reply as `dist/outline.json`, then file it:

```sh
.venv/bin/python scripts/deck2/outline.py freeze dist/outline.json --context dist/sample-full/deck2.context.json
```

### 4. Pass 2: the slides

Give the model the same files plus the frozen `content/deck/outline.json` of your root and
`examples/forms-smoke.json` (one filled example per visual form), with this prompt:

> Read deck2.md and outline.json. The outline is final, so ignore the pass-1 instruction at the top of
> deck2.md. Do pass 2: return `{"slides": [...]}` with one entry per outline slide, as described under
> "Slide entry per kind". forms-smoke.json shows the shape of each form's params; do not use its text.
> Use only facts from the sections each slide cites. Return only the JSON.

Save the reply as `dist/slides.json`, then file it and build:

```sh
.venv/bin/python scripts/deck2/merge2.py dist/slides.json
make sample-full SAMPLE_ROOT="$SLIDE_CONTENT_ROOT"
```

The deck is `dist/sample-full/sample-full.pptx`. `make proof SAMPLE_ROOT="$SLIDE_CONTENT_ROOT"` checks
that its text fits. A slide with no filed JSON is drawn as a `todo`
placeholder. If you freeze a new outline, delete `content/deck/slides/` in your root first: old slides
do not match it.

### When a slide is refused

The build stops and names the slide, the problem and the text:

```
bed-2-01 · number three not in its cited sections: Push a finger three knuckles deep before watering.
```

Edit that slide's file in `content/deck/slides/`, or send the line back to the model and file its new
reply. Then run `make sample-full` again. `outline.py freeze` refuses an outline the same way.

## Limitations

- No model call is included. You give the pack to a model by hand and file both replies.
- The audit checks numbers, dates, quotes and banned words. A false claim without any of them is not
  caught: "double the harvest" passes.
- Set up and run on Debian or Ubuntu only. It needs the Carlito and Caladea fonts, and
  `make render`, `make proof` and `make test` need LibreOffice.

## License

MIT, see `LICENSE`.
