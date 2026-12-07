// Record one part of the showcase video.
//
//   node record.mjs part-a   # load the "fresh" state first: python3 state.py load fresh
//   node record.mjs part-b   # load the "ready" state first: python3 state.py load ready
//
// Writes out/<part>.mkv and out/<part>.timeline.json for render.py.

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Stage } from './lib/stage.mjs';
import { parts } from './scenes.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const part = process.argv[2];
if (!parts[part]) {
  console.error(`Give a part: ${Object.keys(parts).join(', ')}.`);
  process.exit(1);
}

const stage = new Stage({
  out: join(HERE, 'out', `${part}.mkv`),
  narration: JSON.parse(readFileSync(join(HERE, 'narration.json'), 'utf8')),
  durations: JSON.parse(readFileSync(join(HERE, 'out', 'audio', 'durations.json'), 'utf8')),
});

try {
  await parts[part](stage);
} finally {
  await stage.close();
}
console.log(`Recorded ${part}.`);
