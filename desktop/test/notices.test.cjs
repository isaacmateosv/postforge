// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// The notification area: keyed notices, sticky dismissal of conditions, fading success notes.
const {test}=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');
const fs=require('node:fs');const path=require('node:path');

class Node{
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attributes={};this.listeners={};this.hidden=false;this.textContent='';this.className='';this.parent=null;}
  append(...nodes){for(const node of nodes){node.parent=this;this.children.push(node);}}
  replaceChildren(...nodes){this.children=[];this.append(...nodes);}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(child=>child!==this);this.parent=null;}
  setAttribute(name,value){this.attributes[name]=value;}
  addEventListener(name,handler){(this.listeners[name]||=[]).push(handler);}
  set innerHTML(value){this.markup=value;}
  find(selector){return this.children.find(child=>child.className===selector);}
}
function area(){
  const timers=[],root=new Node('div');root.hidden=true;
  const context={state:{language:'en'},$:id=>id==='notices'?root:null,document:{createElement:tag=>new Node(tag)},
    text:(en)=>en,friendlyError:String,setTimeout:(fn,ms)=>{timers.push({fn,ms});return timers.length;},clearTimeout:id=>{if(timers[id-1])timers[id-1].fn=null;},Promise};
  vm.createContext(context);
  const source=fs.readFileSync(path.join(__dirname,'../ui/app.js'),'utf8');
  const start=source.indexOf('const notices = new Map()'),end=source.indexOf('async function engine(');
  vm.runInContext(source.slice(start,end)+';this.api={showNotice,notice,renderNotices,notices};',context);
  const shown=()=>root.children.map(node=>node.dataset.notice+':'+node.className+':'+node.children.find(child=>child.tag==='p').textContent);
  const close=key=>root.children.find(node=>node.dataset.notice===key).children.find(child=>child.className==='notice-close').onclick();
  return {api:context.api,root,timers,shown,close};
}

test('a key updates its notice in place and the area hides when empty',()=>{
  const {api,root,shown}=area();
  api.notice('Choose at least one destination.');
  api.notice('Choose a future date and time.');
  assert.deepEqual(shown(),['general:notice warning:Choose a future date and time.']);
  assert.equal(root.hidden,false);
  api.notice();
  assert.deepEqual(shown(),[]);assert.equal(root.hidden,true);
});

test('a dismissed condition stays away until it changes or resolves and returns',()=>{
  const {api,shown,close}=area();
  const network=message=>api.showNotice('network',message?{message,condition:true,action:()=>{},actionLabel:'Network settings'}:null);
  network('Public access could not be verified');close('network');
  network('Public access could not be verified');assert.deepEqual(shown(),[]);
  network('Public URL changed');assert.deepEqual(shown(),['network:notice warning:Public URL changed']);
  close('network');network(null);network('Public URL changed');
  assert.deepEqual(shown(),['network:notice warning:Public URL changed']);
});

test('event notices return after dismissal; busy notices cannot be dismissed',()=>{
  const {api,root,shown,close}=area();
  api.notice('Choose at least one destination.');close('general');
  api.notice('Choose at least one destination.');
  assert.deepEqual(shown(),['general:notice warning:Choose at least one destination.']);
  api.notice('Updating the reviewed time',true);
  const busy=root.children[0];
  assert.equal(busy.className,'notice busy');
  assert.equal(busy.children.some(child=>child.className==='notice-close'),false);
});

test('success notes fade on their own and errors stay',()=>{
  const {api,timers,shown}=area();
  api.notice('Status queued','success');api.showNotice('postiz',{message:'Postiz is unavailable',kind:'error'});
  const fade=timers.filter(timer=>timer.fn).at(-1);
  assert.equal(fade.ms,6000);fade.fn();
  assert.deepEqual(shown(),['postiz:notice error:Postiz is unavailable']);
});

test('messages given as functions follow a language change',()=>{
  const {api,shown}=area();let language='en';
  api.showNotice('postiz',{message:()=>language==='es'?'Postiz no está disponible':'Postiz is unavailable'});
  language='es';api.renderNotices();
  assert.deepEqual(shown(),['postiz:notice warning:Postiz no está disponible']);
});
