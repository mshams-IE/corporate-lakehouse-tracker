import {copyFileSync, mkdirSync} from 'node:fs';

const assets = [
  'index.html', 'cloudera.png', 'styles.css', 'overview.css', 'overview.mjs',
  'overview-data.mjs', 'model.mjs', 'views.mjs', 'assistant.mjs', 'board.mjs',
  'intelligence.mjs', 'task-review.mjs', 'workspace.mjs', 'ui.mjs', 'management.mjs',
  'reporting.mjs', 'replan.mjs', 'diagrams.mjs', 'exports.mjs', 'deck-theme.mjs'
];

mkdirSync('public', {recursive:true});
for (const asset of assets) copyFileSync(asset, 'public/' + asset);
console.log('Built Vercel public assets and API entrypoint.');

