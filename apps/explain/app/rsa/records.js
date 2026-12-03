// A one-byte AEAD example, independent of the browser's encrypted TLS records.
async function record() {
  const keyBytes = crypto.getRandomValues(new Uint8Array(16));
  const aes = await crypto.subtle.importKey('raw', keyBytes, 'AES-GCM', false, ['encrypt', 'decrypt']);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const algorithm = { name: 'AES-GCM', iv };
  const data = new Uint8Array(await crypto.subtle.encrypt(algorithm, aes, new Uint8Array([65])));
  const plain = new Uint8Array(await crypto.subtle.decrypt(algorithm, aes, data));
  const hex = (n) => n.toString(16).padStart(2, '0');
  // With a 96-bit IV, the first GCM data block uses IV || 00000002 (NIST SP 800-38D §7.1).
  // Encrypting zero with that CTR stream exposes its first mask byte for the illustration.
  const counter = new Uint8Array(16);
  counter.set(iv);
  counter[15] = 2;
  const ctr = await crypto.subtle.importKey('raw', keyBytes, 'AES-CTR', false, ['encrypt']);
  const mask = new Uint8Array(
    await crypto.subtle.encrypt({ name: 'AES-CTR', counter, length: 32 }, ctr, new Uint8Array(1))
  )[0];
  const changed = data.slice();
  changed[0] ^= 1;
  let rejects = false;
  try {
    await crypto.subtle.decrypt(algorithm, aes, changed);
  } catch (error) {
    if (error.name !== 'OperationError') throw error;
    rejects = true;
  }
  return {
    mask,
    hex: hex(data[0]),
    bits: data[0].toString(2).padStart(8, '0'),
    changed: changed[0].toString(2).padStart(8, '0'),
    tag: Array.from(data.slice(1, 4), hex).join(' ') + ' …',
    accepts: plain.length === 1 && plain[0] === 65,
    rejects
  };
}
export async function records() {
  const [request, reply] = await Promise.all([record(), record()]);
  return { request, reply };
}
