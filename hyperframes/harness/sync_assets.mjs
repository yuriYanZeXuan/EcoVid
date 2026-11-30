#!/usr/bin/env node
// Copy the harness-owned assets (GSAP, KaTeX, narration) into a HyperFrames case.
// usage: node sync_assets.mjs <caseDir>
import path from 'node:path';
import {syncAssets} from './common.mjs';

syncAssets(path.resolve(process.argv[2] || '.'));
