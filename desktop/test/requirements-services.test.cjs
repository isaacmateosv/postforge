// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// First use: backup encryption is built in, and one button downloads the service versions this release supports.
const {test}=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');
const fs=require('node:fs');const path=require('node:path');

const ITEMS=[
  {name:'Python 3.9+',key:'python',ready:true,url:'https://www.python.org/downloads/'},
  {name:'Backup encryption · built into PostForge',key:'openssl',builtin:true,installed:true,ready:true},
  {name:'Docker + Compose',key:'docker',ready:false,stopped:true,url:'https://docs.docker.com/get-docker/'},
  {name:'FFmpeg + ffprobe',key:'ffmpeg',ready:false,url:'https://ffmpeg.org/download.html'}];
const READY={ready:true,images:Array.from({length:9},()=>({}))};

function requirements({services={total:9,downloaded:3},after={total:9,downloaded:9},prepare=async()=>READY,language='en',busy=false}={}){
  const elements={},calls=[];let tick=null;
  const node=tag=>({tag,children:[],textContent:'',append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;}});
  const element=id=>elements[id]||=Object.assign(node('#'+id),{id,hidden:id==='requirements-progress',disabled:false,value:0,open:false});
  const report=current=>({items:ITEMS,services:current,ready_for_inspection:true,ready_for_restore:false,configured:false});
  const context={state:{language,busy},Promise,Array,
    text:(en,es)=>context.state.language==='es'?es:en,
    friendlyError:error=>{const parts=String(error).split(' / ');return parts.length===2?parts[context.state.language==='es'?1:0]:String(error);},
    $:element,document:{createElement:node,querySelector:()=>null},
    openDialog:id=>{element(id).open=true;},notice:()=>{},invoke:async()=>{},
    engine:async operation=>{calls.push(operation);
      if(operation==='requirements')return report(calls.includes('services_prepare')?after:services);
      if(operation==='services_prepare')return prepare();
      if(operation==='services_progress')return {running:true,action:'prepare',percent:40,stage:'Downloading 2 of 9: postgres:15-alpine / Descargando 2 de 9: postgres:15-alpine'};
      throw new Error('unexpected '+operation);},
    // Same contract as app.js work(): nothing runs while another task is busy, and errors are shown, not thrown.
    work:async(label,action)=>{if(context.state.busy)return;context.state.busy=true;try{await action();}catch{}finally{context.state.busy=false;}},
    setInterval:fn=>{tick=fn;return 7;},clearInterval:()=>{tick=null;}};
  vm.createContext(context);
  const source=fs.readFileSync(path.join(__dirname,'../ui/app.js'),'utf8');
  vm.runInContext(source.slice(source.indexOf('function renderRequirements(result)'),source.indexOf('bind("requirements-open"'))
    +';this.api={renderRequirements,requirementsOpen,requirementsPrepare};',context);
  return {api:context.api,$:element,calls,state:context.state,tick:()=>tick&&tick()};
}
const label=row=>row.children[0].textContent;

test('backup encryption is built in, so it has no download link while missing tools keep theirs',async()=>{
  const ui=requirements();
  await ui.api.requirementsOpen();
  const rows=ui.$('requirements-list').children;
  assert.deepEqual(rows.map(label),['✓ Python 3.9+','✓ Backup encryption · built into PostForge','Start Docker · Docker + Compose','Missing · FFmpeg + ffprobe']);
  assert.equal(rows[1].children.length,1);
  assert.match(rows[3].children[1].textContent,/Official download/);
  assert.equal(ui.$('requirements-restore').disabled,false);
});

test('the supported versions row counts what is downloaded and needs Docker to check',async()=>{
  for(const [services,note,disabled] of [
    [null,/^Start Docker to download the versions this release supports\.$/,true],
    [{total:9,downloaded:3},/^3 of 9 downloaded · get them before the first start$/,false],
    [{total:9,downloaded:9},/^✓ All 9 downloaded · download again to get their newest builds$/,false]]){
    const ui=requirements({services});
    await ui.api.requirementsOpen();
    assert.match(ui.$('requirements-services-note').textContent,note);
    assert.equal(ui.$('requirements-prepare').disabled,disabled);
  }
});

test('downloading shows live progress, then the new count and a ready message',async()=>{
  let finish;const ui=requirements({prepare:()=>new Promise(resolve=>{finish=resolve;})});
  await ui.api.requirementsOpen();
  const running=ui.api.requirementsPrepare();
  assert.equal(ui.$('requirements-prepare').disabled,true);
  assert.equal(ui.$('requirements-progress').hidden,false);
  assert.equal(ui.$('requirements-feedback').textContent,'Downloading the supported versions…');
  await ui.tick();
  assert.equal(ui.$('requirements-progress').value,40);
  assert.equal(ui.$('requirements-feedback').textContent,'Downloading 2 of 9: postgres:15-alpine');
  finish(READY);await running;
  assert.equal(ui.$('requirements-progress').hidden,true);
  assert.equal(ui.state.preparing,false);
  assert.match(ui.$('requirements-services-note').textContent,/^✓ All 9 downloaded/);
  assert.equal(ui.$('requirements-prepare').disabled,false);
  assert.equal(ui.$('requirements-feedback').textContent,'Ready: all 9 supported versions are downloaded.');
});

test('a failed download keeps its reason and can be tried again',async()=>{
  const ui=requirements({after:{total:9,downloaded:8},prepare:async()=>{throw 'Could not download redis:7-alpine. Check the internet connection and Docker, then try again. / No se pudo descargar redis:7-alpine. Revisa la conexión a internet y Docker, y vuelve a intentarlo.';}});
  await ui.api.requirementsOpen();
  await ui.api.requirementsPrepare();
  assert.match(ui.$('requirements-feedback').textContent,/^Could not download redis:7-alpine\./);
  assert.match(ui.$('requirements-services-note').textContent,/^8 of 9 downloaded/);
  assert.equal(ui.$('requirements-progress').hidden,true);
  assert.equal(ui.$('requirements-prepare').disabled,false);
});

test('while another task runs nothing is downloaded and the reason is shown',async()=>{
  const ui=requirements({busy:true});
  await ui.api.requirementsOpen();
  await ui.api.requirementsPrepare();
  assert.equal(ui.calls.includes('services_prepare'),false);
  assert.equal(ui.$('requirements-feedback').textContent,'Another task is running. Try again when it finishes.');
  assert.equal(ui.$('requirements-progress').hidden,true);
  assert.equal(ui.$('requirements-prepare').disabled,false);
});

test('Spanish shows the same rows and counts',async()=>{
  const ui=requirements({language:'es'});
  await ui.api.requirementsOpen();
  assert.equal(label(ui.$('requirements-list').children[1]),'✓ Cifrado de respaldos · incluido en PostForge');
  assert.equal(ui.$('requirements-services-note').textContent,'3 de 9 descargadas · obtenlas antes del primer inicio');
  await ui.api.requirementsPrepare();
  assert.equal(ui.$('requirements-feedback').textContent,'Listo: las 9 versiones compatibles están descargadas.');
});
