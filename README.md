# map-extractor

Batch-extracts clean, map-only deck plan PDFs from Holland America deck-plan
PDFs. Strips the title header and legend column, fixes a few PDF-redaction
artifacts along the way, and crops every deck of a ship to one shared,
pixel-consistent box — producing one combined PDF per ship, one deck per
page.

Inspired by The Kraken's deck map viewer, which displays a similar
map-only, per-ship PDF at runtime.

## Usage

```
pip install -r requirements.txt
python3 extract_decks.py [input_dir] [output_dir]
```

- `input_dir` defaults to `./input` and should contain files named
  `hal-<code>-deckplan.pdf`.
- `output_dir` defaults to `./output`.

Each output PDF is named `<input-stem>_extracted.pdf`.
