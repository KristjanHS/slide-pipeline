VENVPY := .venv/bin/python

SAMPLE_ROOT := examples/sample-deck
FULL := dist/sample-full

.PHONY: sample pack sample-full forms forms-smoke render proof test

sample:
	@mkdir -p dist
	$(VENVPY) scripts/deck/render.py examples/sample-deck/spec.json dist/sample.pptx --receipt=dist/sample.receipt.json
	$(VENVPY) scripts/deck/receipt.py reconcile examples/sample-deck/spec.json dist/sample.receipt.json
	$(VENVPY) scripts/deck/validate.py dist/sample.pptx
	$(VENVPY) scripts/deck/geometry.py verify dist/sample.pptx --min-slides=0

# The pack a model reads: bundle -> parse -> pack2. It needs no outline and no slides.
pack sample-full: export SLIDE_CONTENT_ROOT := $(SAMPLE_ROOT)
pack:
	@mkdir -p $(FULL)
	$(VENVPY) scripts/deck-bundle.py --stdout > $(FULL)/deck-input.md
	$(VENVPY) scripts/deck/parse_deck.py $(FULL)/deck-input.md $(FULL)/parsed.json > /dev/null
	$(VENVPY) scripts/deck2/pack2.py $(FULL)/parsed.json $(FULL)

# The finished deck from a root's filed slides, no model call: pack -> spec2 -> render.
# The sample's media picture is drawn at build time.
sample-full: pack
	@mkdir -p $(FULL)/media
	$(VENVPY) -c "from PIL import Image; Image.new('RGB', (640, 120), (90, 120, 70)).save('$(FULL)/media/watering-can.gif')"
	$(VENVPY) scripts/deck2/spec2.py --context $(FULL)/deck2.context.json --pack $(FULL)/deck2.md --out $(FULL)/spec.json --yield $(FULL)/yield.md
	$(VENVPY) scripts/deck/render.py $(FULL)/spec.json $(FULL)/sample-full.pptx --media $(FULL)/media --receipt=$(FULL)/receipt.json
	$(VENVPY) scripts/deck/receipt.py reconcile $(FULL)/spec.json $(FULL)/receipt.json
	$(VENVPY) scripts/deck/validate.py $(FULL)/sample-full.pptx
	$(VENVPY) scripts/deck/geometry.py verify $(FULL)/sample-full.pptx --min-slides=0

forms:
	$(VENVPY) scripts/deck/render.py --forms

forms-smoke:
	@mkdir -p dist
	@for t in S B; do echo "tier $$t"; $(VENVPY) scripts/deck/render.py --smoke examples/forms-smoke.json dist/forms-smoke-$$t.pptx $$t || exit 1; done

render: sample
	$(VENVPY) scripts/deck/proof.py --render dist/sample.pptx dist/sample-render

# --strict: without it render-fit and overlap findings print but exit 0.
proof: sample sample-full
	$(VENVPY) scripts/deck/proof.py --render dist/sample.pptx dist/proof
	$(VENVPY) scripts/deck/proof.py dist/sample.pptx --pdf dist/proof/sample.pdf --strict
	$(VENVPY) scripts/deck/proof.py --render $(FULL)/sample-full.pptx dist/proof-full
	$(VENVPY) scripts/deck/proof.py $(FULL)/sample-full.pptx --pdf dist/proof-full/sample-full.pdf --strict

# content_root binds SLIDE_CONTENT_ROOT at first import, so it is set for the whole run.
test: export SLIDE_CONTENT_ROOT := $(CURDIR)/$(SAMPLE_ROOT)
test:
	$(VENVPY) -m unittest discover -q -s tests/py -t .
