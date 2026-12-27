// Letterfield's copy of the accounts' keys.js (accounts/ in mwarkentin/tools),
// which seals what an account keeps. A copy that makes anything else locks
// people out, so these are the answers that every copy must give, from the
// tests beside the original.

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const page = readFileSync(new URL('../../letterfield.html', import.meta.url), 'utf8');
const [, block] = page.match(/^\/\/ BEGIN KEYS.*\n([\s\S]*?)^\/\/ END KEYS$/m);
const names = ['passkeyKey', 'siteKey', 'codeKeys', 'WRAP', 'itemFor', 'seal', 'unseal', 'toBase64url'];
const { passkeyKey, siteKey, codeKeys, WRAP, itemFor, seal, unseal, toBase64url } = await import(
  `data:text/javascript;base64,${Buffer.from(`${block}\nexport { ${names.join(', ')} };`).toString('base64')}`);

const secret = (from) => Uint8Array.from({ length: 32 }, (_, i) => from + i);
const text = (value) => new TextEncoder().encode(value);

test('makes the same keys as every other copy', async () => {
  assert.equal(toBase64url(await passkeyKey(secret(0))), 'FZrZY1Q-hl4_j677bH6Po03z8ogIHLW1vTgwlVJGBv8');
  assert.equal(toBase64url(await siteKey(secret(32), 'games')), 'E_drFBw_M2bdbjG73dok8os2dViX0022GzDS191zJeM');
  const { id, key } = await codeKeys('ABCDEFGHJKMN');
  assert.deepEqual([id, toBase64url(key)], ['84oEdYhn9-dyVPD_nQLPNQ', 'jxz6X7cbM0Au6aNW1EhBuwf8uY7sIjsiA_-OarAoeko']);
});

test('makes and opens the same boxes, each only as what it was sealed as', async () => {
  const key = await siteKey(secret(32), 'tools');
  const box = 'AAAAAAAAAAAAAAAAF8-g6Nlm6TCYfCOqPq9kzLot69cr';
  assert.equal(await seal(key, text('hello'), itemFor('tools', 'a'), new Uint8Array(12)), box);
  assert.deepEqual(await unseal(key, box, itemFor('tools', 'a')), text('hello'));
  for (const purpose of [itemFor('tools', 'b'), itemFor('games', 'a'), WRAP]) await assert.rejects(unseal(key, box, purpose));
});
