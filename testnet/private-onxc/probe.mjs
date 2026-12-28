import https from 'node:https';
import { readFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';

const approved = JSON.parse(readFileSync('/approved-network.json', 'utf8'));
const hash = input => {
  assert.equal(typeof input, 'string');
  assert.match(input, /^(0x)?[0-9a-f]{64}$/i);
  return input.replace(/^0x/i, '').toLowerCase();
};
assert.equal(approved.chain_id, 2);
assert.equal(approved.node_revision, '7a0d17e5b7316fedbc46e90a351500943a3394e9');
assert.equal(new Set(approved.validators.map(hash)).size, 4);
const genesis = hash(approved.genesis);
const address = hash(approved.validators[0]); // Public read only; not a wallet reserve.
function rpc(host, method, params = []) {
  const credential = name => readFileSync('/' + host + '/' + name);
  const id = randomUUID();
  const body = JSON.stringify({ jsonrpc: '2.0', id, method, params });
  const token = credential('client.token').toString().trim();
  assert.match(token, /^[a-f0-9]{64}$/);
  return new Promise((resolve, reject) => {
    const req = https.request({
      hostname: host, port: 9443, path: '/', method: 'POST',
      ca: credential('server-ca.crt'), cert: credential('client.crt'), key: credential('client.key'),
      rejectUnauthorized: true, minVersion: 'TLSv1.3', maxVersion: 'TLSv1.3', ecdhCurve: 'X25519MLKEM768',
      headers: {'content-type': 'application/json', 'content-length': Buffer.byteLength(body), authorization: 'Bearer ' + token},
    }, async res => {
      try {
        assert.equal(res.statusCode, 200);
        const chunks = [];
        let size = 0;
        for await (const chunk of res) {
          size += chunk.length;
          assert.ok(size <= 2 * 1024 * 1024);
          chunks.push(chunk);
        }
        const data = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        assert.equal(data.jsonrpc, '2.0');
        assert.equal(data.id, id);
        assert.ok(!Object.hasOwn(data, 'error') && Object.hasOwn(data, 'result'));
        resolve(data.result);
      } catch (error) { reject(error); }
    });
    const timer = setTimeout(() => req.destroy(new Error('Probe timeout')), 15000);
    req.once('close', () => clearTimeout(timer));
    req.once('error', reject);
    req.end(body);
  });
}
async function inspect(host, index) {
  const info = await rpc(host, 'onxc_chainInfo');
  assert.equal(info.chain_id, 2);
  assert.equal(info.chainId, '2');
  assert.equal(info.network_id, 2);
  assert.equal(info.validators, 4);
  assert.equal(hash(info.validator_addr), hash(approved.validators[index]));
  assert.equal(info.peer_count, 3);
  assert.ok(Number.isSafeInteger(info.height) && info.height >= 2);
  const block = await rpc(host, 'onxc_blockByHeight', [0]);
  assert.equal(hash(block.hash), genesis);
  const nonce = await rpc(host, 'onxc_getTransactionCount', ['0x' + address]);
  assert.equal(hash(nonce.address), address);
  assert.ok(Number.isSafeInteger(nonce.nonce) && nonce.nonce >= 0);
  return {height: info.height, nonce: nonce.nonce};
}
async function sample() {
  const [a, b] = await Promise.all([inspect('rpc-a', 0), inspect('rpc-b', 1)]);
  assert.equal(a.nonce, b.nonce);
  const height = Math.min(a.height, b.height) - 1;
  const [x, y] = await Promise.all(['rpc-a', 'rpc-b'].map(host => rpc(host, 'onxc_blockByHeight', [height])));
  assert.equal(hash(x.hash), hash(y.hash));
  return height;
}
try {
  const first = await sample();
  await delay(15000);
  const second = await sample();
  assert.ok(second > first, 'Chain height did not advance');
  console.log(JSON.stringify({chain_id: 2, genesis, first_height: first, second_height: second, rpc_readiness: 'PASS'}));
} catch {
  console.error('RPC readiness FAILED; inspect isolated node/gateway health. No mutation attempted.');
  process.exitCode = 1;
}
