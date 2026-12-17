// SPDX-License-Identifier: GPL-3.0-or-later
// The status patches in patches/evolution/status-receipts.js, run against a synthetic copy of
// Evolution 2.3.7's minified status code (same shape as dist/main.js, invented names and data).
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const {PATCHES,apply}=require('../../patches/evolution/status-receipts.js');
const {patch:interactivePatch}=require('../../patches/evolution/interactive-replies.js');

const STATUS_BRANCH='if(e==="status@broadcast"){let u=t.status.option.statusJidList;let m=10,d=Array.from({length:Math.ceil(u.length/m)},(S,w)=>u.slice(w*m,w*m+m)),h=null,g,f=d.shift();'+
  'return f&&(g=await this.client.sendMessage(e,t.status.content,{backgroundColor:t.status.option.backgroundColor,font:t.status.option.font,statusJidList:f}),h=g.key.id),'+
  'd.length===0||await Promise.allSettled(d.map(async S=>await this.client.sendMessage(e,t.status.content,{backgroundColor:t.status.option.backgroundColor,font:t.status.option.font,statusJidList:S,messageId:h}))),g}';
const SOURCE='class Engine{async sendMessage(e,t,o,i,n,r,a,c){'+
  'if(t.viewOnceMessage){let u=(0,R.generateWAMessageFromContent)(e,t,{}),m=await this.client.relayMessage(e,t,{messageId:r});return{m,u}}'+
  STATUS_BRANCH+'return t}async sendMessageWithTyping(e,t){return await this.sendMessage(e,t)}'+
  'async formatStatusMessage(e){return{content:{video:{url:e.content},caption:e.caption},option:{statusJidList:e.statusJidList}}}'+
  'async statusMessage(e,t){let o={...e};t&&(o.content=t.buffer.toString("base64"));let i=await this.formatStatusMessage(o);return await this.sendMessageWithTyping("status@broadcast",{status:i})}}';

const STATUS_PATCHES=PATCHES.filter(patch=>patch.name==='status batches'||patch.name==='status resume id');
const plain=value=>JSON.parse(JSON.stringify(value));
const people=count=>Array.from({length:count},(_,index)=>`5930000${String(index).padStart(5,'0')}@s.whatsapp.net`);

function patched(source=SOURCE){
  let out=source;
  for(const patch of STATUS_PATCHES){
    let result;[out,result]=apply(out,patch);
    assert.equal(result,'applied',patch.name);
  }
  return out;
}

function engine({failRelay=()=>false}={}){
  const calls={send:[],relay:[],warn:[],info:[]};
  let active=0;calls.maxActive=0;
  const context={R:{generateWAMessageFromContent:(_to,message)=>({message})}};
  vm.runInNewContext(patched()+';this.Engine=Engine;',context);
  const instance=new context.Engine();
  instance.logger={warn:line=>calls.warn.push(line),info:line=>calls.info.push(line)};
  instance.client={
    // Preparing media is the expensive step: it must happen once per status.
    sendMessage:async(jid,content,options)=>{calls.send.push(plain({jid,content,options}));
      return{key:{id:options.messageId||'3EB0AAAAAAAAAAAAAAAAAA'},message:{videoMessage:{url:'https://media.invalid/once'}}};},
    relayMessage:async(jid,message,options)=>{
      active++;calls.maxActive=Math.max(calls.maxActive,active);
      await new Promise(resolve=>setTimeout(resolve,2));active--;
      if(failRelay(calls.relay.length)){calls.relay.push(plain({jid,message,options,failed:true}));throw new Error('synthetic relay failure');}
      calls.relay.push(plain({jid,message,options}));return options.messageId;}
  };
  return{instance,calls};
}

test('a status to many people prepares its media once and relays it to each further batch in turn',async()=>{
  const {instance,calls}=engine();
  const audience=people(25);
  const sent=await instance.statusMessage({type:'video',content:'/media/whatsapp/synthetic.mp4',caption:'Synthetic',statusJidList:audience});
  assert.equal(calls.send.length,1);
  assert.deepEqual(calls.send[0].options.statusJidList,audience.slice(0,10));
  assert.equal(calls.send[0].options.messageId,undefined);
  assert.deepEqual(calls.relay.map(call=>call.options.statusJidList),[audience.slice(10,20),audience.slice(20)]);
  for(const call of calls.relay){
    assert.equal(call.jid,'status@broadcast');
    assert.equal(call.options.messageId,'3EB0AAAAAAAAAAAAAAAAAA');
    assert.equal(call.message.videoMessage.url,'https://media.invalid/once');
  }
  assert.equal(calls.maxActive,1,'batches are relayed one at a time');
  assert.equal(sent.key.id,'3EB0AAAAAAAAAAAAAAAAAA');
  assert.deepEqual(calls.info,['pm-status-batches: 3EB0AAAAAAAAAAAAAAAAAA reached 3 of 3 batches']);
});

test('a batch that fails is logged and the rest still go out',async()=>{
  const {instance,calls}=engine({failRelay:index=>index===0});
  await instance.statusMessage({type:'video',content:'/media/whatsapp/synthetic.mp4',statusJidList:people(35)});
  assert.equal(calls.relay.length,3);
  assert.equal(calls.relay.filter(call=>call.failed).length,1);
  assert.equal(calls.warn.length,1);
  assert.match(calls.warn[0],/a batch of 10 was not reached: synthetic relay failure/);
  assert.deepEqual(calls.info,['pm-status-batches: 3EB0AAAAAAAAAAAAAAAAAA reached 3 of 4 batches (1 failed)']);
});

test('a resumed status keeps its existing message id for every batch',async()=>{
  const {instance,calls}=engine();
  const sent=await instance.statusMessage({type:'video',content:'/media/whatsapp/synthetic.mp4',statusJidList:people(15),messageId:'3EB0C0FFEE0123456789AB'});
  assert.equal(calls.send[0].options.messageId,'3EB0C0FFEE0123456789AB');
  assert.deepEqual(calls.relay.map(call=>call.options.messageId),['3EB0C0FFEE0123456789AB']);
  assert.equal(sent.key.id,'3EB0C0FFEE0123456789AB');
});

test('a message id that is not a WhatsApp id is ignored',async()=>{
  for(const messageId of ['3eb0c0ffee0123456789ab','SHORT','3EB0-C0FF-EE01-2345-6789',42]){
    const {instance,calls}=engine();
    await instance.statusMessage({type:'video',content:'/media/whatsapp/synthetic.mp4',statusJidList:people(3),messageId});
    assert.equal(calls.send[0].options.messageId,undefined,String(messageId));
  }
});

test('a single batch sends as before, with nothing relayed or logged',async()=>{
  const {instance,calls}=engine();
  await instance.statusMessage({type:'video',content:'/media/whatsapp/synthetic.mp4',statusJidList:people(10)});
  assert.equal(calls.send.length,1);
  assert.equal(calls.relay.length,0);
  assert.deepEqual(calls.info,[]);
});

test('the reply-buttons patch still finds its single relay after the status patches',()=>{
  const both=interactivePatch(patched());
  assert.ok(both.includes('/*pm-interactive-replies*/'));
  assert.ok(both.includes('/*pm-status-batches*/'));
  new vm.Script(both);
});

test('a changed Evolution build is left unpatched and says so',()=>{
  for(const patch of STATUS_PATCHES){
    const [out,result]=apply('class Engine{async sendMessage(){return 1}}',patch);
    assert.equal(out,'class Engine{async sendMessage(){return 1}}');
    assert.match(result,/^NOT applied: expected 1 anchor, found 0/);
  }
});
