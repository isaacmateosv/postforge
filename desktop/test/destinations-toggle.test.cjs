// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// Destinations: one button selects every supported destination and undoes an accidental click.
const {test}=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');
const fs=require('node:fs');const path=require('node:path');

function composer(networks){
  const inputs=networks.map(([value,disabled=false,checked=false])=>({value,disabled,checked}));
  const elements={'select-all':{textContent:'',disabled:false},'youtube-options':{hidden:false},'wa-text-options':{hidden:false},
    destinations:{querySelectorAll:selector=>selector==='input:checked'?inputs.filter(input=>input.checked):selector==='input:not(:disabled)'?inputs.filter(input=>!input.disabled):inputs}};
  const handlers={},calls={invalidate:0};
  const context={state:{media:[],language:'en'},text:(en,es)=>context.state.language==='es'?es:en,$:id=>elements[id],
    renderYouTubeRoute:()=>{},renderLocation:()=>{},invalidate:()=>{calls.invalidate++;},bind:(id,fn)=>{handlers[id]=fn;}};
  vm.createContext(context);
  const source=fs.readFileSync(path.join(__dirname,'../ui/app.js'),'utf8');
  const functions=source.slice(source.indexOf('function updateNetworkOptions()'),source.indexOf('function form()'));
  const handler=source.slice(source.indexOf('bind("select-all"'),source.indexOf('bind("go-home"'));
  vm.runInContext(functions+handler+';this.api={updateNetworkOptions,renderSelectAll};',context);
  return {api:context.api,button:elements['select-all'],inputs,click:()=>handlers['select-all'](),calls,context};
}

test('with every supported destination selected the button offers Unselect all',()=>{
  const ui=composer([['facebook',false,true],['instagram',false,true],['tiktok',true,false]]);
  ui.api.updateNetworkOptions();
  assert.equal(ui.button.textContent,'Unselect all');
  assert.equal(ui.button.disabled,false);
});

test('Unselect all clears only the supported destinations and turns back into Select all',()=>{
  const ui=composer([['facebook',false,true],['instagram',false,true],['tiktok',true,false]]);
  ui.click();
  assert.deepEqual(ui.inputs.map(input=>input.checked),[false,false,false]);
  assert.equal(ui.button.textContent,'Select all supported');
  assert.equal(ui.calls.invalidate,1);
  ui.click();
  assert.deepEqual(ui.inputs.map(input=>input.checked),[true,true,false]);
  assert.equal(ui.button.textContent,'Unselect all');
});

test('a partial selection is completed first, and the label follows manual changes and language',()=>{
  const ui=composer([['facebook',false,true],['instagram',false,false]]);
  ui.api.updateNetworkOptions();
  assert.equal(ui.button.textContent,'Select all supported');
  ui.inputs[1].checked=true;ui.api.updateNetworkOptions();
  assert.equal(ui.button.textContent,'Unselect all');
  ui.context.state.language='es';ui.api.renderSelectAll();
  assert.equal(ui.button.textContent,'Desmarcar todos');
});

test('with no supported destination the button is unavailable',()=>{
  const ui=composer([['tiktok',true,false]]);
  ui.api.renderSelectAll();
  assert.equal(ui.button.disabled,true);
  assert.equal(ui.button.textContent,'Select all supported');
});
