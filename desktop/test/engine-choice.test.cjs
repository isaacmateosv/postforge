// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// WhatsApp engine window: the tested build by default, an informed and confirmed opt-in to the latest release.
const {test}=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');
const fs=require('node:fs');const path=require('node:path');

const TESTED={engine:'tested',version:'2.3.7',tested_version:'2.3.7',requires_account:false,latest:'2.4.0',latest_checked:true,latest_available:true,latest_requires_account:true,backup_created:null};
const LATEST={...TESTED,engine:'latest',version:'2.4.0',requires_account:true,backup_created:1797480000};

function windowFor({approve=true,applied=LATEST,whatsapp={connected:true,state:'open'}}={}){
  const elements={},handlers={},calls=[],notices=[];
  const element=id=>elements[id]||=({id,hidden:false,open:false,disabled:false,value:0,textContent:'',classes:new Set(),
    classList:{toggle(name,on){on?this.owner.classes.add(name):this.owner.classes.delete(name);},remove(name){this.owner.classes.delete(name);},add(name){this.owner.classes.add(name);}},close(){this.open=false;}});
  const radios=['tested','latest'].map(value=>({value,checked:false,disabled:false,listeners:[],addEventListener(name,fn){this.listeners.push(fn);}}));
  const context={state:{language:'en'},text:en=>en,friendlyError:String,Promise,
    $:id=>{const item=element(id);item.classList.owner=item;return item;},
    document:{querySelectorAll:()=>radios,querySelector:selector=>selector.includes(':checked')?radios.find(radio=>radio.checked):radios.find(radio=>selector.includes('"'+radio.value+'"'))},
    bind:(id,fn)=>{handlers[id]=fn;},fromSettings:fn=>fn(),openDialog:id=>{element(id).open=true;},
    engine:async(operation,payload)=>{calls.push([operation,payload]);
      if(operation==='evolution_engine')return TESTED;
      if(operation==='evolution_engine_apply')return applied;
      if(operation==='whatsapp_state')return whatsapp;
      return {running:false};},
    invoke:async(command,args)=>{calls.push(['invoke:'+command,args]);},
    modal:async(title,body,label)=>{calls.push(['modal',{title,body,label}]);return approve;},
    work:async(label,fn)=>fn(),notice:(message,kind)=>notices.push([message,kind]),refreshDashboard:async()=>{},
    setInterval:()=>1,clearInterval:()=>{}};
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../ui/engine.js'),'utf8')+';this.api={renderEngine,engineOpen,engineApply,engineChoiceChanged};',context);
  const choose=value=>{radios.forEach(radio=>{radio.checked=radio.value===value;});radios.find(radio=>radio.value===value).listeners.forEach(fn=>fn());};
  return {api:context.api,$:context.$,handlers,calls,notices,radios,choose};
}

test('the tested build in use is recommended and cannot be applied again',async()=>{
  const ui=windowFor();
  await ui.api.engineOpen();
  assert.equal(ui.radios.find(radio=>radio.checked).value,'tested');
  assert.match(ui.$('engine-current').textContent,/Evolution 2\.3\.7 · tested/);
  assert.match(ui.$('engine-notice').textContent,/^Recommended\..*No account needed\.$/);
  assert.equal(ui.$('engine-apply').disabled,true);
  assert.equal(ui.$('engine-activation').hidden,true);
});

test('choosing 2.4 spells out support, backup, account and usage data before switching',async()=>{
  const ui=windowFor();
  await ui.api.engineOpen();
  ui.choose('latest');
  const notice=ui.$('engine-notice');
  assert.match(notice.textContent,/Not tested with PostForge/);
  assert.match(notice.textContent,/backs up the WhatsApp data first/);
  assert.match(notice.textContent,/free Evolution account/);
  assert.match(notice.textContent,/email, Google or GitHub/);
  assert.match(notice.textContent,/IP address\) every 5 minutes/);
  assert.equal(notice.classes.has('callout'),true);
  assert.equal(ui.$('engine-apply').disabled,false);
  assert.equal(ui.$('engine-apply').textContent,'Switch engine');
  assert.match(ui.$('engine-latest-note').textContent,/Untested · needs a free Evolution account/);
});

test('nothing newer than the tested build keeps the latest choice unavailable',()=>{
  const ui=windowFor();
  ui.api.renderEngine({...TESTED,latest:'2.3.7',latest_available:false,latest_requires_account:false},null);
  assert.equal(ui.radios.find(radio=>radio.value==='latest').disabled,true);
  assert.equal(ui.$('engine-latest-note').textContent,'Nothing newer than the tested build');
});

test('the latest release in use offers the return and its activation steps',()=>{
  const ui=windowFor();
  ui.radios.forEach(radio=>{radio.checked=radio.value==='latest';});
  ui.api.renderEngine(LATEST,{connected:false,state:'activation_required'});
  assert.match(ui.$('engine-current').textContent,/WhatsApp is paused until Evolution is activated/);
  assert.equal(ui.$('engine-activation').hidden,false);
  assert.equal(ui.$('engine-activation').open,true);
  assert.equal(ui.$('engine-apply').disabled,true);
  assert.equal(ui.$('engine-apply').textContent,'Switch engine');
  ui.choose('tested');
  assert.equal(ui.$('engine-apply').textContent,'Return to tested');
  assert.match(ui.$('engine-notice').textContent,/restores the backup from .*you may need to link the phone again/);
});

test('cancelling the confirmation sends no engine change',async()=>{
  const ui=windowFor({approve:false});
  await ui.api.engineOpen();
  ui.choose('latest');
  await ui.api.engineApply();
  const asked=ui.calls.find(([operation])=>operation==='modal')[1];
  assert.equal(asked.title,'Switch WhatsApp to Evolution 2.4.0?');
  assert.match(asked.body,/free Evolution account/);
  assert.equal(ui.calls.some(([operation])=>operation==='evolution_engine_apply'),false);
});

test('a confirmed switch sends the choice and points to activation',async()=>{
  const ui=windowFor({whatsapp:{connected:false,state:'activation_required'}});
  await ui.api.engineOpen();
  ui.choose('latest');
  await ui.api.engineApply();
  assert.deepEqual({...ui.calls.find(([operation])=>operation==='evolution_engine_apply')[1]},{engine:'latest',confirmed:true});
  assert.match(ui.$('engine-feedback').textContent,/Activate your free Evolution account below/);
  assert.deepEqual([...ui.notices.at(-1)],['WhatsApp engine: Evolution 2.4.0 · activate it to resume WhatsApp','warning']);
  assert.equal(ui.$('engine-progress').hidden,true);
});

test('copying the API key goes through the app and never through the page',async()=>{
  const ui=windowFor();
  await ui.handlers['engine-copy-key']();
  assert.deepEqual([...ui.calls.at(-1)],['invoke:copy_evolution_key',undefined]);
  assert.equal(ui.$('engine-feedback').textContent,'API key copied. Paste it in Evolution Manager.');
  await ui.handlers['engine-manager']();
  assert.deepEqual([...ui.calls.at(-1)],['invoke:open_evolution_manager',undefined]);
});
