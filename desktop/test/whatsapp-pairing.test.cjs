// SPDX-License-Identifier: GPL-3.0-or-later
// patches/evolution/baileys-pairing.js against a synthetic copy of the Baileys rc.9 code it rewrites.
const {test}=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');
const {randomBytes}=require('node:crypto');
const {patch}=require('../../patches/evolution/baileys-pairing.js');

// Same anchors (text and indentation) as node_modules/baileys/lib/Socket/socket.js in Evolution v2.3.7.
const source=`const makeSocket = ({ ws, ev, creds, randomBytes, getBinaryNodeChild, getBinaryNodeChildren, qrTimeout }) => {
    let qrTimer;
    const end = (error) => {
        clearTimeout(qrTimer);
    };
    ws.on('CB:iq,type:set,pair-device', async (stanza) => {
        const pairDeviceNode = getBinaryNodeChild(stanza, 'pair-device');
        const refNodes = getBinaryNodeChildren(pairDeviceNode, 'ref');
        const noiseKeyB64 = 'noise';
        const identityKeyB64 = 'identity';
        const advB64 = creds.advSecretKey;
        let qrMs = qrTimeout || 60000;
        const genPairQR = () => {
            if (!ws.isOpen) {
                return;
            }
            const refNode = refNodes.shift();
            if (!refNode) {
                end(new Error('QR refs attempts ended'));
                return;
            }
            const ref = refNode.content.toString('utf-8');
            const qr = [ref, noiseKeyB64, identityKeyB64, advB64].join(',');
            ev.emit('connection.update', { qr });
            qrTimer = setTimeout(genPairQR, qrMs);
        };
        genPairQR();
    });
    // device paired for the first time
    ws.on('CB:iq,,pair-success', () => {});
    return { end };
};`;

const child=(node,tag)=>Array.isArray(node&&node.content)?node.content.find(item=>item.tag===tag):undefined;
const children=(node,tag)=>Array.isArray(node&&node.content)?node.content.filter(item=>item.tag===tag):[];
function socket(){
  const handlers={},events=[],timers=[],creds={advSecretKey:'old-secret'};
  const ws={isOpen:true,on:(name,handler)=>{handlers[name]=handler;}};
  const ev={emit:(name,data)=>events.push({name,data})};
  const context={setTimeout:fn=>{timers.push(fn);return timers.length;},clearTimeout:()=>{},console:{log:()=>{}}};
  vm.runInNewContext(patch(source)+';this.makeSocket=makeSocket;',context);
  const sock=context.makeSocket({ws,ev,creds,randomBytes,getBinaryNodeChild:child,getBinaryNodeChildren:children,qrTimeout:0});
  const qrs=()=>events.filter(event=>event.name==='connection.update').map(event=>event.data.qr.split(','));
  return {sock,handlers,events,creds,qrs,nextQR:()=>timers.shift()(),refresh:node=>handlers['CB:notification,type:companion_reg_refresh'](node)};
}
const pairDevice={tag:'iq',attrs:{},content:[{tag:'pair-device',attrs:{},content:['ref-1','ref-2'].map(ref=>({tag:'ref',attrs:{},content:ref}))}]};
const refresh=tag=>({tag:'notification',attrs:{type:'companion_reg_refresh'},content:[{tag,attrs:{}}]});

for(const tag of ['companion_reg_refresh','pair-device-rotate-qr'])test(`a ${tag} refresh rotates the pairing secret and re-renders the same ref`,async()=>{
  const s=socket();await s.handlers['CB:iq,type:set,pair-device'](pairDevice);
  assert.deepEqual(s.qrs(),[['ref-1','noise','identity','old-secret']]);
  s.refresh(refresh(tag));
  assert.notEqual(s.creds.advSecretKey,'old-secret');
  assert.equal(Buffer.from(s.creds.advSecretKey,'base64').length,32);
  // Evolution persists creds on creds.update, so the new secret has to be published.
  const saved=s.events.filter(event=>event.name==='creds.update').map(event=>event.data.advSecretKey);
  assert.deepEqual(saved,[s.creds.advSecretKey]);
  // Same ref (no ref spent), new secret.
  assert.deepEqual(s.qrs()[1],['ref-1','noise','identity',s.creds.advSecretKey]);
});
test('the next QR ref also advertises the rotated secret',async()=>{
  const s=socket();await s.handlers['CB:iq,type:set,pair-device'](pairDevice);
  s.refresh(refresh('companion_reg_refresh'));s.nextQR();
  assert.deepEqual(s.qrs()[2],['ref-2','noise','identity',s.creds.advSecretKey]);
});
test('a paired session, an unknown child or an ended connection is not re-rendered',async()=>{
  const paired=socket();await paired.handlers['CB:iq,type:set,pair-device'](pairDevice);
  paired.creds.me={id:'synthetic@s.whatsapp.net'};paired.refresh(refresh('companion_reg_refresh'));
  assert.equal(paired.creds.advSecretKey,'old-secret');assert.equal(paired.qrs().length,1);
  const unknown=socket();await unknown.handlers['CB:iq,type:set,pair-device'](pairDevice);
  unknown.refresh(refresh('something_else'));
  assert.equal(unknown.creds.advSecretKey,'old-secret');assert.equal(unknown.qrs().length,1);
  const ended=socket();await ended.handlers['CB:iq,type:set,pair-device'](pairDevice);
  ended.sock.end();ended.refresh(refresh('companion_reg_refresh'));
  assert.equal(ended.qrs().length,1);
});
test('the preboot patch is idempotent and rejects changed upstream anchors',()=>{
  const once=patch(source);assert.equal(patch(once),once);
  assert.throws(()=>patch('unrecognized baileys socket'));
  assert.throws(()=>patch(source.replace('let qrTimer;','let qrTimer;\n    let qrTimer2;\n    let qrTimer;')));
});
