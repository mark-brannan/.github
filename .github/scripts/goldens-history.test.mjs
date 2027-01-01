// Tests for goldens-history.mjs against the engine beside it. Run: node --test .github/scripts/goldens-history.test.mjs
// (after `npm ci` in .github/scripts/golden-diff).
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { after, test } from 'node:test';
import { PNG } from './golden-diff/deps.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const root = mkdtempSync(join(tmpdir(), 'goldens-history-'));
after(() => rmSync(root, { recursive: true, force: true }));

const git = (...a) => execFileSync('git', ['-C', root, '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', ...a], { stdio: 'pipe' });

function golden(shade) {
  const img = new PNG({ width: 40, height: 40 });
  for (let i = 0; i < 40 * 40; i++) img.data.set(i < 400 ? [shade, shade, shade, 255] : [255, 255, 255, 255], i * 4);
  mkdirSync(join(root, 'goldens'), { recursive: true });
  writeFileSync(join(root, 'goldens', 'a.png'), PNG.sync.write(img));
  git('add', 'goldens/a.png');
  git('commit', '-q', '-m', `shade ${shade}`);
}

test('a re-baselined golden is scored and graded, with its pictures', () => {
  git('init', '-q', '-b', 'main');
  golden(30);
  golden(200);
  const out = join(root, 'out');
  const r = spawnSync(process.execPath, [join(HERE, 'goldens-history.mjs'), '5'], {
    cwd: root,
    encoding: 'utf8',
    env: { ...process.env, GOLDEN_DIR: './goldens', ENGINE_DIR: HERE, OUT_DIR: out },
  });
  assert.equal(r.status, 0, r.stderr);
  const { rows } = JSON.parse(readFileSync(join(out, 'history.json'), 'utf8'));
  assert.deepEqual(rows.map((x) => [x.status, x.path]), [['added', 'goldens/a.png'], ['modified', 'goldens/a.png']]);
  const row = rows[1];
  assert.equal(row.error, undefined);
  for (const key of ['ssim', 'diffFrac', 'bboxUnionFrac']) assert.equal(typeof row[key], 'number', key);
  assert.ok(['large', 'medium', 'noise'].includes(row.grade));
  assert.ok(readFileSync(join(out, row.diff)).length > 0);
  assert.match(r.stdout, /\| a \|/);
});
