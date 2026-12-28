import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { X509Certificate } from 'node:crypto';
import { once } from 'node:events';
import https from 'node:https';
import http from 'node:http';
import { makeGateway, normalizeRequest, GROUP } from './gateway.mjs';

const dir = mkdtempSync(join(tmpdir(), 'onxc-gateway-test-'));
const token = 'a'.repeat(64), backendToken = 'b'.repeat(64);
let gateway, upstream, seen = [];
const openssl = (...args) => execFileSync('openssl', args, {cwd: dir, stdio: 'ignore'});
const read = file => readFileSync(join(dir, file));
function ca() {
  openssl('req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1','-nodes',
    '-keyout','ca.key','-out','ca.crt','-days','1','-subj','/CN=Ephemeral Test CA',
    '-addext','basicConstraints=critical,CA:TRUE');
}
function leaf(name, usage) {
  openssl('req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1','-nodes',
    '-keyout', name+'.key','-out', name+'.csr','-subj','/CN=localhost');
  writeFileSync(join(dir,name+'.ext'), 'extendedKeyUsage='+usage+'\nsubjectAltName=DNS:localhost\n');
  openssl('x509','-req','-in',name+'.csr','-CA','ca.crt','-CAkey','ca.key','-CAcreateserial',
    '-out',name+'.crt','-days','1','-extfile',name+'.ext');
}
before(async () => {
  ca(); leaf('server','serverAuth'); leaf('client','clientAuth'); leaf('other','clientAuth');
  upstream = http.createServer(async (req,res) => {
    let raw = '';
    for await (const chunk of req) raw += chunk;
    seen.push({auth:req.headers.authorization,payload:JSON.parse(raw)});
    res.writeHead(200, {'content-type':'application/json'});
    res.end('{"jsonrpc":"2.0","id":'+JSON.stringify(JSON.parse(raw).id)+',"result":{"nonce":18446744073709551615}}');
  }).listen(0,'127.0.0.1');
  await once(upstream,'listening');
  gateway = makeGateway({
    ca:read('ca.crt'), key:read('server.key'), cert:read('server.crt'),
    fingerprint:new X509Certificate(read('client.crt')).fingerprint256,
    clientToken:token, backendToken, backendPort:upstream.address().port,
  }).listen(0,'127.0.0.1');
  await once(gateway,'listening');
});
after(async () => {
  if (gateway) gateway.close();
  if (upstream) upstream.close();
  rmSync(dir,{recursive:true,force:true});
});
const valid = {jsonrpc:'2.0',id:'read-1',method:'onxc_getTransactionCount',params:['0x'+'c'.repeat(64)]};
function call({body=valid, client='client', bearer=token, curve=GROUP, minVersion='TLSv1.3',maxVersion='TLSv1.3', path='/', method='POST'}={}) {
  return new Promise((resolve,reject) => {
    const raw=JSON.stringify(body);
    const req=https.request({
      hostname:'127.0.0.1', servername:'localhost', port:gateway.address().port, path, method,
      ca:read('ca.crt'), ...(client?{key:read(client+'.key'),cert:read(client+'.crt')}:{}),
      rejectUnauthorized:true, minVersion,maxVersion,ecdhCurve:curve,agent:false,
      headers:{authorization:'Bearer '+bearer,'content-type':'application/json','content-length':Buffer.byteLength(raw)},
    },async res=>{
      let text='';
      for await (const chunk of res) text+=chunk;
      resolve({status:res.statusCode,text});
    });
    req.on('error',reject);req.end(raw);
  });
}
test('real hybrid TLS1.3 + mTLS + token forwards only with backend token; preserves uint64 wire digits',async()=>{
  const result=await call();
  assert.equal(result.status,200);
  assert.match(result.text,/18446744073709551615/);
  assert.deepEqual(seen,[{auth:'Bearer '+backendToken,payload:valid}]);
});
test('classical-only group rejected',async()=>{
  await assert.rejects(call({curve:'X25519'}));
});
test('TLS1.2 rejected',async()=>{
  await assert.rejects(call({minVersion:'TLSv1.2',maxVersion:'TLSv1.2',curve:'X25519'}));
});
test('missing client cert rejected',async()=>{
  await assert.rejects(call({client:null}));
});
test('another CA-signed certificate is not the pinned client',async()=>{
  assert.equal((await call({client:'other'})).status,403);
});
test('incorrect bearer rejected',async()=>{
  assert.equal((await call({bearer:'c'.repeat(64)})).status,403);
});
test('write/admin methods and batch rejected before backend',async()=>{
  const count=seen.length;
  for (const body of [
    {...valid,method:'onxc_sendRawTransaction'}, {...valid,method:'onxc_admin'},
    [valid], {...valid,params:{}}, {...valid,unexpected:1},
  ]) assert.equal((await call({body})).status,400);
  assert.equal(seen.length,count);
});
test('wrong path/method refused',async()=>{
  assert.equal((await call({path:'/health'})).status,405);
  assert.equal((await call({method:'PUT'})).status,405);
});
test('oversized request rejected; normalizer rejects unsolicited method',async()=>{
  assert.equal((await call({body:{...valid,params:['x'.repeat(17000)]}})).status,400);
  assert.throws(()=>normalizeRequest({...valid,method:'eth_sendTransaction'}));
});
