// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// Backups carry the WhatsApp Status audience: inspection and restore say what happens to those contacts.
const {test}=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');
const fs=require('node:fs');const path=require('node:path');

const INSPECTED={file:'/backups/PostForge.pfbackup',rows:306,media_files:67,gateway:true,telegram:true};

function backup(language='en'){
  const elements={};
  const element=id=>elements[id]||={id,textContent:'',hidden:true,checked:true};
  const context={state:{language},text:(en,es)=>context.state.language==='es'?es:en,$:element,backupClearInspection:()=>{}};
  vm.createContext(context);
  const source=fs.readFileSync(path.join(__dirname,'../ui/app.js'),'utf8');
  vm.runInContext(source.slice(source.indexOf('function backupWhatsAppNote(data)'),source.indexOf('async function backupObserve()'))
    +';this.api={backupComplete};',context);
  return {complete:context.api.backupComplete,result:()=>element('backup-result').textContent,$:element};
}

test('inspection counts the Status contacts that return with the same phone',()=>{
  const ui=backup();
  ui.complete('inspect',{...INSPECTED,whatsapp_contacts:1168});
  assert.match(ui.result(),/\nWhatsApp: 1,168 Status contacts · they return when you link the same phone$/);
  assert.equal(ui.$('backup-restore').hidden,false);
});

test('a backup without WhatsApp contacts only asks to link the phone by QR',()=>{
  const ui=backup();
  ui.complete('inspect',{...INSPECTED,whatsapp_contacts:0});
  assert.match(ui.result(),/\nWhatsApp: link the phone by QR after restoring$/);
});

test('after restoring, the contacts wait for the same phone or are already back',()=>{
  const ui=backup();
  ui.complete('restore',{...INSPECTED,whatsapp_contacts:1168,whatsapp_contacts_restored:0,rollback:null});
  assert.match(ui.result(),/\nWhatsApp: link the same phone to bring back its 1,168 Status contacts\.$/);
  ui.complete('restore',{...INSPECTED,whatsapp_contacts:1168,whatsapp_contacts_restored:1168,rollback:'/backups/rollback.pfbackup'});
  assert.match(ui.result(),/\nWhatsApp: 1,168 Status contacts restored for the linked phone\.\nRollback backup: \/backups\/rollback\.pfbackup$/);
  ui.complete('restore',{...INSPECTED,whatsapp_contacts:0,whatsapp_contacts_restored:0,rollback:null});
  assert.match(ui.result(),/Enable Telegram only after the previous host is stopped\.$/);
});

test('Spanish explains the same',()=>{
  const ui=backup('es');
  ui.complete('inspect',{...INSPECTED,whatsapp_contacts:1168});
  assert.match(ui.result(),/\nWhatsApp: 1\.?168 contactos de Estado · vuelven al vincular el mismo teléfono$/);
  ui.complete('restore',{...INSPECTED,whatsapp_contacts:1168,whatsapp_contacts_restored:0,rollback:null});
  assert.match(ui.result(),/\nWhatsApp: vincula el mismo teléfono para recuperar sus 1\.?168 contactos de Estado\.$/);
});

test('a restore says what happens to pending posts and Statuses',()=>{
  const ui=backup();
  ui.complete('restore',{...INSPECTED,restored:true,posts_scheduled:3,posts_held:2,statuses_waiting:1});
  assert.match(ui.result(),/3 scheduled posts continue here/);assert.match(ui.result(),/2 posts whose time already passed are drafts/);assert.match(ui.result(),/1 WhatsApp Statuses wait/);
});

test('a moved session is announced, needs no QR, and falls back to one if it did not arrive',()=>{
  const ui=backup();
  ui.complete('inspect',{...INSPECTED,whatsapp_contacts:1168,whatsapp_session:true});
  assert.match(ui.result(),/\nWhatsApp: the linked session moves here, no QR needed$/);
  ui.complete('restore',{...INSPECTED,whatsapp_contacts:1168,whatsapp_session:true,whatsapp_session_restored:true,rollback:null});
  assert.match(ui.result(),/connects without a QR when services start\.$/);
  ui.complete('restore',{...INSPECTED,whatsapp_contacts:1168,whatsapp_session:true,whatsapp_session_restored:false,rollback:null});
  assert.match(ui.result(),/could not be restored\. Link the phone by QR\.$/);
  ui.complete('export',{file:'/b.pfbackup',sha256:'x',whatsapp_moved:true});
  assert.match(ui.result(),/no longer runs on this computer/);
  ui.complete('export',{file:'/b.pfbackup',sha256:'x',whatsapp_moved:false});
  assert.match(ui.result(),/SHA-256: x$/);
});
