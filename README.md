# slide-pipeline

Builds PowerPoint decks from a directory of Markdown and JSON content.
A deck rendered with it: [Agents do the typing; I decide how it is checked](https://github.com/KristjanHS/talks/tree/main/agentic-delivery-meetup).

![Contact sheet of the sample deck: 23 slides, drawn by make sample-full](docs/sample-deck.png)

For developers who write talks from their own notes and let a model draft the slides. The build
refuses a slide with a number that is not in the sections it cites, and a quote slide whose text is
not word for word in a cited note. [Limitations](#limitations) lists what it does not check.

## How it works

1. A **content root** holds the source material: atoms (short Markdown notes with frontmatter),
   the order of the talk's sections (slots), a narrative brief and a policy file.
2. The engine bundles and parses it, then writes a **pack**: one Markdown file for a model. The model
   call is not part of this repo; you give the pack to a model of your choice, twice: once for the
   outline, once for the slides.
3. The answers are filed back as an outline and **slide JSON**. The engine audits each slide against
   the sections it cites and assembles a deck spec.
4. The spec renders to a `.pptx` and a **receipt**, which records the form drawn on each slide. The
   engine compares the receipt with the spec and checks the file against the Office file-format
   (OOXML) schemas included in this repo. A separate step, `make proof`, runs the **fit proof**: it
   measures whether text fits its box and shapes stay inside the slide, so nobody has to judge that
   by eye.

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

Run everything from the repo directory. The steps share one shell variable, the new content root. Run
the `export` line again in every new terminal: without it the scripts read and write in the current
directory.

### 1. Copy the sample and write your content

The new folder must not exist yet.

```sh
export SLIDE_CONTENT_ROOT="$HOME/my-deck"
cp -r examples/sample-deck "$SLIDE_CONTENT_ROOT"
rm -r "$SLIDE_CONTENT_ROOT/content/deck/slides" "$SLIDE_CONTENT_ROOT/content/deck/authored"
rm "$SLIDE_CONTENT_ROOT/content/deck/outline.json" "$SLIDE_CONTENT_ROOT/content/deck/outline.context.json"
rm "$SLIDE_CONTENT_ROOT/spec.json"
rm -r "$SLIDE_CONTENT_ROOT/content/journey" "$SLIDE_CONTENT_ROOT/content/sidecars"
rm -r "$SLIDE_CONTENT_ROOT/content/topics" "$SLIDE_CONTENT_ROOT/content/measurements"
```

The last two lines remove optional source folders. These files are required; replace the gardening
text in each:

| File | What to put in it |
| --- | --- |
| `content/atoms/<name>.md` | one note per file; delete the sample's notes. Write your own `title`, `question`, `notes` and text. `slot` is a slot id from `deck.json`, `audience` contains the policy's `AUDIENCE`. `rung` is a free label and is not checked. `level` and `evidence` must be there but can stay as in the sample; `order` and `quote_from` are optional. `## Evidence` holds one `>` paragraph: the only text a quote slide can quote |
| `content/deck.json` | the talk's title, date, room and thesis, then its `slots` (sections) in order. A slot needs `id`, `title` and `claim`. A slot with a `rung` needs one from `rungs.json` and also a `step`, and the rungs must not go down from slot to slot. `pin`, `chip` and `sections` are optional. You can drop the `qa` and `reserve` slots |
| `content/rungs.json` | the progress steps of the talk. Replace every row and keep all its keys |
| `docs/vision.md` | the storyline: one paragraph starting `**The through-line` |
| `content/deck/narrative/brief-v1.json` | keep `version`. Write `key_lines`, the claims the slides serve: each has a `message`, an `audience_move` and an `evidence` list of ids from `index.json`. Add `audience` and `big_idea` to guide the model. Delete every other field you do not rewrite: none is required, and the model reads them all |
| `content/deck/narrative/index.json` | one row per claim or question, with a `ref` to its source such as `atom:<name>`. Replace every row: the sample's `topic:` and `chapter:` rows break the pack once those folders are gone |
| `content/deck/media.json` | one picture slide. Set `path` to your own file name, not `watering-can.gif`: every build draws that file again. Set `slot`, `cites`, `title`, `description` and `notes`, and remove `after`. The slide is left out if its slot has no outline slide |
| `content/deck-policy.json` | set `AUDIENCE`, `BANNED` (refused words) and `OUTLINE_EXAMPLE` (shown to the model). Set `CHART_ATOMS` to `{}`. Leave the rest: the other garden values serve charts, dated timelines, date ranges and `src:` cites, which these steps do not use |
| `content/prompts/deck-visuals.md` | keep as it is |

### 2. Add the picture

Use a wide picture, about 5:1. Its name here must be the `path` in `media.json`:

```sh
mkdir -p dist/sample-full/media
cp "$HOME/my-picture.png" dist/sample-full/media/
```

### 3. Write the pack

```sh
make pack SAMPLE_ROOT="$SLIDE_CONTENT_ROOT"
```

This writes `dist/sample-full/deck2.md`. Output always lands in `dist/sample-full/`, whichever root you
build.

### 4. Pass 1: the outline

Give the model `dist/sample-full/deck2.md` and your files in `content/atoms/`, with this prompt:

> Read deck2.md. Do pass 1: return the outline JSON described under "The v2 contract". Use only the
> files I gave you. Return only the JSON.

Save the reply as `dist/outline.json`, then file it:

```sh
.venv/bin/python scripts/deck2/outline.py freeze dist/outline.json --context dist/sample-full/deck2.context.json
```

`freeze` checks the structure, the ids and the cites. It does not check numbers. If it prints problems,
fix `dist/outline.json` and run it again.

### 5. Pass 2: the slides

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

For a number, date, quote or banned word, the build stops and names the slide, the problem and the
text:

```
bed-2-01 · number three not in its cited sections: Push a finger three knuckles deep before watering.
```

- If the text is the slide's title, fix it in `content/deck/outline.json` in your root.
- If the slide is the picture slide, fix `content/deck/media.json`.
- Otherwise fix `content/deck/slides/<id>.json`, or send the line back to the model and file its new
  reply.

Then build again:

```sh
make sample-full SAMPLE_ROOT="$SLIDE_CONTENT_ROOT"
```

Some malformed entries, for example one with a missing field, end in a Python traceback that does not
name the slide. Compare the new entries with "Slide entry per kind" in `dist/sample-full/deck2.md`.

## Limitations

- No model call is included. You give the pack to a model by hand and file both replies.
- The audit checks the text and notes of each slide for numbers, dates, month names and banned words,
  and the text of each quote slide. A false claim without any of them is not caught: "double the
  harvest" passes. So does a wrong quote on any other kind of slide.
- Divider lines and summary rows are not checked at all.
- Some number words are not recognised, for example "one", "twice", "thirteen" to "nineteen",
  "million", "billion" and "percent". The month "May" and the digits 0 and 1 are not checked either.
- It has been set up and run on Debian or Ubuntu only.

## License

MIT, see [LICENSE](LICENSE).
