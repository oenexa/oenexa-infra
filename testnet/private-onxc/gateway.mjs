import https from 'node:https';
import http from 'node:http';
import { readFileSync } from 'node:fs';
import { timingSafeEqual } from 'node:crypto';
import { pathToFileURL } from 'node:url';

export const GROUP = 'X25519MLKEM768';
const METHODS = new Set([
  'onxc_chainInfo', 'onxc_blockByHeight', 'onxc_getTransactionCount',
  'onxc_verifyPayment', 'onxc_getTransactionReceipt', 'onxc_getBalance',
  'onxc_feeEstimate', 'onxc_blockHeight',
]);
const LIMIT = 16384;
const MAX_RESPONSE = 2 * 1024 * 1024;
const TOKEN = /^[a-f0-9]{64}$/;
export function secret(path) {
  const value = readFileSync(path, 'utf8').trim();
  if (!TOKEN.test(value)) throw new Error('Invalid 256-bit token file');
  return value;
}
function equal(a, b) {
  const x = Buffer.from(a ?? ''), y = Buffer.from(b);
  return x.length === y.length && timingSafeEqual(x, y);
}
export function normalizeRequest(data) {
  if (!data || Array.isArray(data) || typeof data !== 'object' ||
      data.jsonrpc !== '2.0' || !METHODS.has(data.method) ||
      !(typeof data.id === 'string' && data.id.length <= 128 ||
        Number.isSafeInteger(data.id)) ||
      !(data.params === undefined || Array.isArray(data.params)) ||
      Object.keys(data).some(k => !['jsonrpc','id','method','params'].includes(k))) {
    throw new Error('Request is not an allowed read-only RPC');
  }
  return { jsonrpc: '2.0', id: data.id, method: data.method, params: data.params ?? [] };
}
async function boundedBody(stream, limit) {
  const chunks = [];
  let length = 0;
  for await (const chunk of stream) {
    length += chunk.length;
    if (length > limit) throw new Error('Body too large');
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString('utf8');
}
function forward(payload, token, port) {
  return new Promise((resolve, reject) => {
    const body = JSON.stringify(payload);
    const req = http.request({
      hostname: '127.0.0.1', port, path: '/', method: 'POST',
      headers: { authorization: 'Bearer ' + token, 'content-type': 'application/json',
        'content-length': Buffer.byteLength(body) },
    }, async res => {
      try {
        if (res.statusCode !== 200) throw new Error('Upstream status');
        const raw = await boundedBody(res, MAX_RESPONSE);
        const result = JSON.parse(raw);
        if (result.jsonrpc !== '2.0' || result.id !== payload.id ||
            (!Object.hasOwn(result, 'result') && !Object.hasOwn(result, 'error'))) {
          throw new Error('Invalid RPC response');
        }
        resolve(raw);
      } catch (error) { reject(error); }
    });
    const timer = setTimeout(() => req.destroy(new Error('Upstream deadline')), 10000);
    req.once('close', () => clearTimeout(timer));
    req.once('error', reject);
    req.end(body);
  });
}
export function makeGateway({ key, cert, ca, fingerprint, clientToken, backendToken, backendPort = 8545 }) {
  if (!/^([A-F0-9]{2}:){31}[A-F0-9]{2}$/.test(fingerprint) ||
      !TOKEN.test(clientToken) || !TOKEN.test(backendToken) || clientToken === backendToken) {
    throw new Error('Invalid gateway credentials');
  }
  const server = https.createServer({
    key, cert, ca, requestCert: true, rejectUnauthorized: true,
    minVersion: 'TLSv1.3', maxVersion: 'TLSv1.3', ecdhCurve: GROUP,
    handshakeTimeout: 5000, maxHeaderSize: 8192,
  }, async (req, res) => {
    const reply = (status, data) => {
      res.writeHead(status, {'content-type': 'application/json', 'cache-control': 'no-store', connection: 'close'});
      res.end(JSON.stringify(data));
    };
    if (!req.socket.authorized || !equal(req.socket.getPeerCertificate().fingerprint256, fingerprint) ||
        !equal(req.headers.authorization, 'Bearer ' + clientToken)) {
      return reply(403, {error: 'Forbidden'});
    }
    if (req.method !== 'POST' || req.url !== '/' ||
        req.headers['content-type']?.split(';')[0].trim() !== 'application/json') {
      return reply(405, {error: 'Only JSON RPC POST is allowed'});
    }
    let payload;
    try {
      if (Number(req.headers['content-length']) > LIMIT) throw new Error('Too large');
      payload = normalizeRequest(JSON.parse(await boundedBody(req, LIMIT)));
    } catch { return reply(400, {error: 'Invalid or disallowed request'}); }
    try {
      const raw = await forward(payload, backendToken, backendPort);
      res.writeHead(200, {'content-type': 'application/json', 'cache-control': 'no-store', connection: 'close'});
      res.end(raw); // Preserve native uint64 JSON digits without JS rounding.
    }
    catch { reply(502, {error: 'RPC unavailable'}); }
  });
  server.requestTimeout = 15000;
  server.headersTimeout = 5000;
  server.keepAliveTimeout = 1000;
  server.maxConnections = 32;
  return server;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const read = name => readFileSync('/gateway-credentials/' + name);
  makeGateway({
    key: read('server.key'), cert: read('server.crt'), ca: read('client-ca.crt'),
    fingerprint: read('client.fingerprint').toString().trim(),
    clientToken: secret('/gateway-credentials/client.token'),
    backendToken: secret('/gateway-credentials/backend.token'),
  }).listen(9443, '0.0.0.0', () => console.log('Private read-only RPC gateway listening'));
}
