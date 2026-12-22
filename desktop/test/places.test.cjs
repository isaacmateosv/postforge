// SPDX-License-Identifier: GPL-3.0-or-later
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const near={key:'111111',id:'111111',name:'Shop',address:'',lat:-0.187,lon:-78.4977},far={key:'222222',id:'222222',name:'Market',address:'',lat:-0.3,lon:-78.5},unplaced={key:'333333',id:'333333',name:'Park',address:'',lat:null,lon:null};
function fixture(engine,invoke){
  const nodes=new Map(),handlers={},calls=[],state={language:'en',page:'delivery',options:{},preferences:null};
  const make=()=>({value:'',textContent:'',hidden:false,open:false,disabled:false,dataset:{},children:[],classList:{add(){},remove(){}},append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;},setAttribute(){},addEventListener(name,fn){this['on-'+name]=fn;},scrollIntoView(){},focus(){},close(){this.open=false;}});
  const $=id=>{if(!nodes.has(id))nodes.set(id,make());return nodes.get(id);};
  const context={state,$,Intl,Math,text:en=>en,engine:async(op,payload)=>{calls.push([op,payload]);return engine(op,payload);},invoke,openDialog:id=>{$(id).open=true;},friendlyError:error=>error.message||String(error),
    document:{createElement:make},bind:(id,fn)=>handlers[id]=fn,modal:async()=>true,invalidate(){state.invalidated=true;},renderLocation(){},fillLocations(){},fillPlaces(select,book,chosen){select.value=chosen;},placeName:place=>place.name||'Facebook Page '+place.id};
  vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../ui/places.js'),'utf8')+';this.places=places;',context);
  return {context,state,$,handlers,calls,titles:()=>$('places-list').children.map(row=>row.children[0]?.children[0].textContent)};
}
const book=(list,extra)=>({places:list,default_place:'222222',threads_location_enabled:false,...extra});
test('near me sorts by distance, names the closest and never picks a place',async()=>{
  const f=fixture(async op=>op==='places'?book([unplaced,far,near]):{pages:[]},async name=>name==='position_available'?true:{lat:-0.1871,lon:-78.4977,accuracy:40});
  await f.handlers['places-open']();assert.deepEqual(f.titles(),['Park','Market','Shop']);
  f.$('location-id').value='222222';await f.handlers['places-near']();
  assert.deepEqual(f.titles(),['Shop','Market','Park']);assert.match(f.$('places-feedback').textContent,/Closest: Shop, 10 m/);
  assert.equal(f.$('location-id').value,'222222');assert.equal(f.state.invalidated,undefined);
  assert.ok(!f.calls.some(([op,payload])=>JSON.stringify(payload||{}).includes('78.4977')),'the position stays in the window');
});
test('a refused position explains the fix and keeps the list',async()=>{
  const f=fixture(async op=>op==='places'?book([far,near]):{pages:[]},async name=>{if(name==='position_available')return true;throw new Error('Allow PostForge Desktop');});
  await f.handlers['places-open']();await f.handlers['places-near']();
  assert.equal(f.$('places-feedback').textContent,'Allow PostForge Desktop');assert.deepEqual(f.titles(),['Market','Shop']);assert.equal(f.$('places-near').disabled,false);
});
test('saved places stay usable when Facebook cannot be reached',async()=>{
  const f=fixture(async op=>{if(op==='places_pages')throw new Error('offline');return book([near]);},async()=>false);
  await f.handlers['places-open']();assert.deepEqual(f.titles(),['Shop']);assert.equal(f.$('places-pages-box').hidden,true);assert.equal(f.$('places-near-row').hidden,true);
});
test('own Pages are offered until saved, and one without an address cannot be added',async()=>{
  const pages=[{id:'111111',name:'Shop',address:'Main St',has_address:true},{id:'444444',name:'Bare',address:'',has_address:false}];
  const f=fixture(async op=>op==='places_pages'?{pages}:op==='places_save'?book([near],{saved:'111111',checked:true}):book([{...near,name:''}],{default_place:'111111'}),async()=>false);
  await f.handlers['places-open']();const rows=f.$('places-pages').children;assert.equal(rows.length,2);assert.equal(rows[1].children[1].children.length,0);
  await rows[0].children[1].children[0].onclick();
  assert.equal(f.calls.at(-1)[1].key,'111111');assert.equal(f.calls.at(-1)[1].name,'Shop');assert.equal(f.$('places-pages').children.length,1);assert.match(f.$('places-feedback').textContent,/confirms/);
});
test('choosing a place for the post asks for a fresh review; removing the chosen one does too',async()=>{
  const f=fixture(async op=>op==='places_pages'?{pages:[]}:book(op==='places_remove'?[far]:[near,far]),async()=>false);
  await f.handlers['places-open']();await f.$('places-list').children[0].children[1].children[0].onclick();
  assert.equal(f.$('location-id').value,'111111');assert.equal(f.state.invalidated,true);assert.equal(f.$('places-dialog').open,false);
  f.state.invalidated=false;await f.handlers['places-open']();assert.match(f.$('places-list').children[0].children[0].children[1].textContent,/On this post/);await f.$('places-list').children[0].children[1].children[1].onclick();
  assert.equal(f.calls.at(-1)[0],'places_remove');assert.equal(f.state.invalidated,true);
});
