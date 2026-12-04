import { test } from 'node:test';
import assert from 'node:assert/strict';
import { records } from '../rsa/records.js';

test('the illustrated AES mask encrypts and recovers the byte authenticated by GCM', async () => {
  const pair = await records();
  for (const record of Object.values(pair)) {
    const encrypted = parseInt(record.hex, 16);
    assert.equal(0x41 ^ record.mask, encrypted);
    assert.equal(encrypted ^ record.mask, 0x41);
    assert.ok(record.accepts);
    assert.ok(record.rejects);
  }
});
