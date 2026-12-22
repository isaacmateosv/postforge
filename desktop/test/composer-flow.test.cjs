// SPDX-License-Identifier: GPL-3.0-or-later
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const code=fs.readFileSync(path.join(__dirname,'../ui/app.js'),'utf8');
function fixture(){const nodes=new Map(),state={language:'en',media:[],history:[],selected:-1,options:{timezone:'UTC'}};const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',textContent:'',style:{},hidden:id==='caption-editor',focus(){}});return nodes.get(id);};const context={state,$,text:en=>en,Date,Intl,Set,current:()=>state.history[state.selected],notice(){},invalidate(){state.history=[];state.selected=-1;state.receipt=null;},renderMedia(){},showPage(){},renderReview(){}};vm.createContext(context);return context;}
function load(f,start,end){vm.runInContext(code.slice(code.indexOf(start),code.indexOf(end,code.indexOf(start))),f);}
test('selecting existing attachments again does not falsely exceed the ten-file limit',async()=>{const f=fixture();f.state.media=Array.from({length:10},(_,i)=>'/file'+i+'.mp4');f.invoke=async()=>['/file0.mp4'];load(f,'async function addMedia(', 'function delivery(');await f.addMedia();assert.equal(f.state.media.length,10);});
test('clearing media removes its timestamp before another video is chosen',()=>{const f=fixture();f.state.media=['/old.mp4'];f.$('cover-second').value='28';f.state.cover='/old.jpg';f.bind=(id,fn)=>fn();vm.runInContext(code.slice(code.indexOf('bind("clear-media"'),code.indexOf('bind("cover-image"')),f);assert.equal(f.$('cover-second').value,'');assert.equal(f.state.cover,null);assert.equal(f.state.media.length,0);});
test('a fresh composer clears the editor and moves an expired time into the future',async()=>{const f=fixture();f.modal=async()=>true;f.state.options.location_id='123456';f.$('location-id').value='999999';load(f,'function fillLocations(','function current(');f.$('body').value='Old request';f.$('post-at').value='2020-01-01T10:00';load(f,'function soon(', 'let waTimer');load(f,'async function reset(', 'function momentLabel(');await f.reset(true);const time=new Date(f.$('post-at').value+'Z').getTime();assert.ok(time>Date.now()+8*60000);assert.equal(f.$('body').value,'');assert.equal(f.$('location-id').value,'123456');assert.equal(f.$('caption-editor').hidden,true);});
test('confirmation distinguishes automatic delivery from TikTok inbox completion',()=>{const f=fixture();load(f,'function submissionMessage(', 'async function submit(');assert.doesNotMatch(f.submissionMessage({targets:[],notes:[]},'schedule'),/WhatsApp|TikTok/);const message=f.submissionMessage({targets:[{network:'whatsapp'}],notes:['TikTok: finish in the app']},'schedule');assert.match(message,/approves WhatsApp/);assert.match(message,/finish publishing there/);});
test('TikTok handoff stays visible for copying instead of automatically navigating away',async()=>{for(const inbox of [true,false]){const f=fixture(),timers=[];f.state.history=[{review_id:'synthetic',plan:{when_utc:'2027-01-01T10:00:00Z',targets:[{network:'tiktok'}],notes:inbox?['TikTok: finish in the app']:[]}}];f.state.selected=0;f.$('review-post-at').value='2027-01-01T10:00';f.modal=async()=>true;f.work=async(label,fn)=>fn();f.engine=async()=>({drafts:[{post_id:'synthetic'}],notes:inbox?['TikTok: finish in the app']:[]});f.refreshDashboard=()=>{};f.receiptReturn={start:n=>timers.push(n)};f.labels={create:['Create drafts']};load(f,'function submissionMessage(', 'async function approveStatus(');await f.submit('schedule');assert.equal(f.$('receipt-tiktok-copy').hidden,!inbox);assert.equal(timers.length,inbox?0:1);}});
test('an older ignored network response cannot decide which Postiz link to open',async()=>{const f=fixture(),latest={url:'https://current.example',needs_sync:true};f.state.network=latest;f.engine=async()=>({url:'https://stale.example',reachable:true});f.renderNetworkStatus=()=>false;load(f,'async function networkCheck(', 'async function networkOpen(');assert.equal(await f.networkCheck(),latest);});

test('an open caption edit blocks submission and caption navigation until applied or cancelled',async()=>{
 const f=fixture();f.state.history=[{plan:{direct_schedule_available:true}}];f.state.selected=0;f.$('caption-editor').hidden=false;
 load(f,'function updateVersionControls(', 'function navigateVersion(');f.updateVersionControls();for(const id of ['create','schedule','another','previous','next'])assert.equal(f.$(id).disabled,true);
 f.$('caption-editor').hidden=true;f.updateVersionControls();assert.equal(f.$('create').disabled,false);assert.equal(f.$('another').disabled,false);
});

test('a renewed public link leaves a reviewed plan sendable; only an unapplied change holds it',()=>{
 const f=fixture();f.state.history=[{plan:{direct_schedule_available:true,public_origin:'https://old.example.org'}}];f.state.selected=0;f.$('caption-editor').hidden=true;
 load(f,'function updateVersionControls(', 'function navigateVersion(');
 f.state.network={url:'https://new.example.org',reachable:true,needs_sync:false};f.updateVersionControls();
 assert.equal(f.$('schedule').disabled,false);assert.equal(f.$('create').disabled,false);
 f.state.network={url:'https://new.example.org',needs_sync:true};f.updateVersionControls();
 assert.equal(f.$('schedule').disabled,true);assert.equal(f.$('create').disabled,true);
});

test('About reports the running app version even when the backend differs or is offline',async()=>{
 const f=fixture();f.state.options={version:'newer-runtime'};let title;f.invoke=async command=>{assert.equal(command,'app_version');return 'installed-client';};f.modal=async value=>title=value;
 vm.runInContext(code.slice(code.indexOf('async function showAbout(')),f);await f.showAbout();assert.equal(title,'PostForge · installed-client');f.state.options=null;await f.showAbout();assert.equal(title,'PostForge · installed-client');
});
