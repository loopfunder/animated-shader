#!/usr/bin/env node
// Build parts/index.json from desk/items and built slots on disk.
import { writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildIndexData } from './registry-format.mjs';

const ROOT = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const local = process.argv.includes('--local');
const data = buildIndexData(ROOT, { local });
writeFileSync(join(ROOT, 'parts', 'index.json'), JSON.stringify(data, null, 2) + '\n', 'utf8');
console.log(`INDEX OK: ${data.counts.built}/${data.counts.total} built in parts/index.json`);
