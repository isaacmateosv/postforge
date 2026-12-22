// SPDX-License-Identifier: GPL-3.0-or-later
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../ui/app.js'),'utf8');
function fixture({answers=[],open=async()=>{}}={}){
  const nodes=new Map(),calls=[],state={language:'en'};let clock=0,shown=0,guide=null;
  const $=id=>{if(!nodes.has(id))nodes.set(id,{textContent:'',hidden:true});return nodes.get(id);};
  const button={textContent:'Reconnect Facebook',disabled:false};
  const context={state,$,text:en=>en,friendlyError:String,document:{querySelectorAll:()=>[button]},
    invoke:async(name,args)=>{calls.push([name,args.id]);return open();},
    engine:async()=>{const next=answers.length>1?answers.shift():answers[0];if(next instanceof Error)throw next;return {items:[next]};},
    showConnections:async()=>{shown++;},reconnectAccount:network=>{guide=network;},
    setTimeout:(done,wait)=>{clock+=wait;setImmediate(done);},Date:class extends Date{static now(){return clock;}},Promise};
  vm.createContext(context);
  vm.runInContext(source.slice(source.indexOf('const RECONNECT_WAIT'),source.indexOf('async function connectionsOpen(')),context);
  return {...context,button,calls,shown:()=>shown,guide:()=>guide};
}
const before={id:'c1',name:'My Page',network:'facebook',state:'connected',updated:'1',expires:'2026-12-30T20:00:00',can_renew:false};
const after={...before,updated:'2',expires:'2027-02-18T20:00:00'};
test('reconnecting opens that account and confirms only once Postiz records it',async()=>{
  const f=fixture({answers:[before,new Error('busy'),{...before,updated:'2'},after]});await f.reconnectDirect(before,f.button);
  assert.deepEqual(f.calls,[['open_reconnect','c1']]);assert.match(f.$('connection-reconnect').textContent,/^✓ Facebook is connected again until/);
  assert.equal(f.shown(),1);assert.equal(f.button.disabled,false);assert.equal(f.state.reconnecting,null);
});
test('a sign-in that never finishes stops waiting without claiming success',async()=>{
  const f=fixture({answers:[before]});await f.reconnectDirect(before,f.button);
  assert.match(f.$('connection-reconnect').textContent,/has not arrived/);assert.equal(f.button.disabled,false);assert.equal(f.$('connection-reconnect-cancel').hidden,true);
});
test('a link that cannot be prepared shows why and allows another try',async()=>{
  const f=fixture({open:async()=>{throw 'The public link is not ready';}});await f.reconnectDirect(before,f.button);
  assert.match(f.$('connection-reconnect').textContent,/not ready/);assert.equal(f.button.disabled,false);assert.equal(f.state.reconnecting,null);
});
test('stopping or asking for help ends the wait',async()=>{
  for(const id of ['cancel','help']){
    const f=fixture({answers:[before]}),waiting=f.reconnectDirect(before,f.button);await new Promise(setImmediate);
    f.$('connection-reconnect-'+id).onclick();await waiting;
    assert.equal(f.$('connection-reconnect').textContent,'');assert.equal(f.guide(),id==='help'?'facebook':null);assert.equal(f.state.reconnecting,null);
  }
});
