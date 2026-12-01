Deck Maps
=========

Browse the deck plans in `../output`. Pick a ship, then open the cabin category menu to highlight
where that category's rooms are. Matching rooms are outlined block by block, not one by one, and
the rest of the deck is dimmed. Tablets and wider show every deck side by side, with zoom and
drag-to-pan. Phones show one deck per screen: scroll down the deck, and swipe sideways to change
decks. The URL holds the ship and category (`#/hal-ko/VD`), so you can share a highlight as a link.

Development
-----------

```bash
nvm use
npm clean-install
npm run dev
```

Before committing, run `npm run lint` and `npm run build`. `npm run build` writes a static site to
`dist/` that works from any path.

Deployment
----------

The site is published at https://map.twitarr.com. Every push to `main` builds `web/` and deploys
it to GitHub Pages via `.github/workflows/deploy.yml` at the repository root. Pull requests run
the same lint and build without deploying. The build reads the committed `../output`, so commit
the extractor's output along with any app changes that depend on it.

Two things are set up by hand:

1. In the repository's Pages settings, set the source to GitHub Actions.
2. Add a DNS `CNAME` record pointing `map.twitarr.com` at `jocosocial.github.io`, then enter
   `map.twitarr.com` as the custom domain in the Pages settings. Pages ignores `CNAME` files when
   it's deployed from a workflow, so the setting is what counts; `public/CNAME` is only a record
   of the domain. Once the certificate is issued, turn on "Enforce HTTPS" there too.

Data
----

- **Ships, decks and cabins** come from `../output/<ship>/ship.json` and the deck PNGs, written by
  `extract_decks.py`. A Vite plugin (`virtual:ship-index`) lists the ships at build time. Each
  ship's labels load only when you open that ship.
- **Highlight clusters** use each cabin's `block`, the colored fill behind its run of rooms (see
  the main README). Blocks that touch, such as back-to-back interiors, merge into one cluster
  (`src/clusters.ts`).
- **Cabin categories** come from snapshots of the JoCo pricing pages in `src/pricing/<year>.json`,
  one per sailing. Each file names its ship, and a ship uses its newest sailing's file.
  `https://book.jococruise.com/bfcust_api/graphql` (`pricingTable(onVoyage: "<year>", ...)`) is
  where the page gets its data, but Cloudflare blocks requests from anywhere but a browser on
  jococruise.com. To refresh one, save `https://jococruise.com/<year>pricing` from a browser and
  run:

  ```bash
  python3 scripts/pricing_from_html.py "<year> Pricing _ JoCo Cruise.html" src/pricing/<year>.json
  ```

  Pages for sailings that sold out can have empty price tables (2026 does). Add
  `--codes-from src/pricing/<other year>.json`, using a year on a sister ship with the same
  category lettering, to fill each empty section with that year's codes for the same section,
  marked sold out. 2026 (Nieuw Amsterdam) borrows from 2027 (Eurodam) this way.

  HAL reuses category letters across ships with different meanings, so a file's grouping only
  applies to its own ship. Ships without a pricing file list the codes printed on their plans.
