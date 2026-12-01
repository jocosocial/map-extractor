import {readdirSync, readFileSync} from 'node:fs';
import {resolve} from 'node:path';

import react from '@vitejs/plugin-react';
import {defineConfig, type Plugin} from 'vite';

const outputDir = resolve(import.meta.dirname, '../output');

/**
 * `virtual:ship-index`: the id and name of every ship extract_decks.py has written, so the ship
 * list doesn't have to bundle each ship's full label index just to show its name.
 */
const shipIndex = (): Plugin => ({
  name: 'ship-index',
  resolveId: id => (id === 'virtual:ship-index' ? '\0virtual:ship-index' : undefined),
  load(id) {
    if (id !== '\0virtual:ship-index') return;
    const ships = readdirSync(outputDir, {withFileTypes: true})
      .filter(entry => entry.isDirectory())
      .flatMap(entry => {
        const file = resolve(outputDir, entry.name, 'ship.json');
        try {
          this.addWatchFile(file);
          const {shipName} = JSON.parse(readFileSync(file, 'utf8'));
          return [{id: entry.name, name: shipName as string}];
        } catch {
          return [];
        }
      });
    return `export default ${JSON.stringify(ships)};`;
  },
});

export default defineConfig({
  plugins: [react(), shipIndex()],
  // Relative asset paths so the build works from any subpath (GitHub Pages project site, etc.).
  base: './',
  // Deck images and ship.json are read straight out of ../output, the extractor's output folder.
  server: {fs: {allow: ['..']}},
});
