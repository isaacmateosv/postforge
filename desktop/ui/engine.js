// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";
// Loaded after app.js, whose helpers it uses ($, text, engine, invoke, modal, work, notice, bind, ...).
// WhatsApp engine: the tested Evolution build (default) or Evolution's latest stable release,
// untested and, from 2.4 on, activated with the person's own free Evolution account.
let engineStatus=null;
const engineChoice=()=>document.querySelector('input[name="engine"]:checked')?.value||"";
const engineDate=seconds=>new Date(seconds*1000).toLocaleString(state.language==="es"?"es-EC":"en",{dateStyle:"medium",timeStyle:"short"});
const ACCOUNT_NOTICE=()=>text("Evolution 2.4 and later require activating a free Evolution account. After switching, WhatsApp stays paused until you open Evolution Manager, paste the API key PostForge copies for you, and sign in to Evolution with email, Google or GitHub. Evolution then sends its developers usage data (message counts, features in use and this computer's IP address) every 5 minutes; PostForge does not control that.",
  "Evolution 2.4 y posteriores exigen activar una cuenta gratuita de Evolution. Tras el cambio, WhatsApp queda en pausa hasta que abras Evolution Manager, pegues la clave de API que PostForge copia por ti e inicies sesión en Evolution con correo, Google o GitHub. Después, Evolution envía a sus desarrolladores datos de uso (conteos de mensajes, funciones en uso y la dirección IP de este computador) cada 5 minutos; PostForge no lo controla.");
const UNTESTED_NOTICE=()=>text("Not tested with PostForge: some PostForge fixes may not apply, and PostForge can't promise support for it.","Sin probar con PostForge: algunas correcciones de PostForge podrían no aplicarse y PostForge no puede garantizar soporte.");
function engineNotice(status,choice){
  if(choice==="tested"){
    if(status.engine==="tested")return text("Recommended. Includes PostForge's fixes for WhatsApp linking, Status receipts and reply buttons. No account needed.","Recomendado. Incluye las correcciones de PostForge para vincular WhatsApp, los recibos de Estado y los botones de respuesta. No necesita cuenta.");
    return text("Returns to the tested Evolution ","Vuelve al Evolution probado ")+status.tested_version+". "+(status.backup_created
      ?text("If the newer version changed the WhatsApp data, PostForge restores the backup from ","Si la versión más reciente cambió los datos de WhatsApp, PostForge restaura el respaldo del ")+engineDate(status.backup_created)+text(": messages and contacts received since then are not kept, and you may need to link the phone again.",": no se conservan los mensajes ni contactos recibidos desde entonces, y quizá debas vincular el teléfono otra vez.")
      :text("No backup of the tested engine was found, so returning works only if the newer version did not change the WhatsApp data.","No se encontró un respaldo del motor probado, así que volver solo funciona si la versión más reciente no cambió los datos de WhatsApp."));
  }
  if(choice!=="latest")return "";
  if(!status.latest_checked)return text("Evolution's releases could not be checked. Try again later.","No se pudieron consultar las versiones de Evolution. Vuelve a intentar más tarde.");
  if(status.engine==="latest" && status.version===status.latest)return text("In use. ","En uso. ")+UNTESTED_NOTICE()+" "+text("Choose Tested to return.","Elige Probado para volver.");
  if(!status.latest_available)return text("There is no stable Evolution release newer than the tested one.","No hay una versión estable de Evolution más reciente que la probada.");
  const account=status.latest_requires_account && !status.requires_account?"\n\n"+ACCOUNT_NOTICE():"";
  if(status.engine==="latest")return text("Updates Evolution ","Actualiza Evolution ")+status.version+" → "+status.latest+". "+UNTESTED_NOTICE()+" "+text("WhatsApp pauses for a minute or two while the engine changes.","WhatsApp se pausa uno o dos minutos durante el cambio.")+account;
  return UNTESTED_NOTICE()+" "+text("PostForge backs up the WhatsApp data first, so you can return to the tested engine. WhatsApp pauses for a minute or two while the engine changes.",
    "PostForge respalda primero los datos de WhatsApp para que puedas volver al motor probado. WhatsApp se pausa uno o dos minutos durante el cambio.")+account;
}
function renderEngine(status,whatsapp){
  engineStatus=status;
  const kind=status.engine==="tested"?text("tested","probado"):status.engine==="latest"?text("latest stable, untested","última estable, sin probar"):text("custom image from .env","imagen personalizada de .env");
  const paused=whatsapp?.state==="activation_required";
  $("engine-current").textContent=text("In use: Evolution ","En uso: Evolution ")+(status.version||"?")+" · "+kind+(paused?text(" · WhatsApp is paused until Evolution is activated"," · WhatsApp está en pausa hasta activar Evolution"):"");
  $("engine-current").classList.toggle("ok",status.engine==="tested");
  $("engine-tested-title").textContent=text("Tested · Evolution ","Probado · Evolution ")+status.tested_version;
  $("engine-tested-note").textContent=text("With PostForge's fixes · no account","Con las correcciones de PostForge · sin cuenta");
  $("engine-latest-title").textContent=text("Latest stable","Última estable")+(status.latest?" · Evolution "+status.latest:"");
  $("engine-latest-note").textContent=!status.latest_checked?text("Releases could not be checked","No se pudieron consultar las versiones"):!status.latest_available?text("Nothing newer than the tested build","Nada más reciente que la versión probada"):text("Untested","Sin probar")+(status.latest_requires_account?text(" · needs a free Evolution account"," · necesita una cuenta gratuita de Evolution"):"");
  document.querySelector('input[name="engine"][value="latest"]').disabled=!status.latest_available;
  $("engine-activation").hidden=!status.requires_account && !paused;
  if(paused)$("engine-activation").open=true;
  engineChoiceChanged();
}
function engineChoiceChanged(){
  const status=engineStatus,choice=engineChoice();
  if(!status)return;
  $("engine-notice").textContent=engineNotice(status,choice);
  // Leaving the tested build is a risk worth a second look; the account notice above all.
  $("engine-notice").classList.toggle("callout",choice==="latest" && status.latest_available && !(status.engine==="latest" && status.version===status.latest));
  const current=choice===status.engine && (choice==="tested" || status.version===status.latest);
  $("engine-apply").disabled=state.engineBusy || !choice || current || (choice==="latest" && !status.latest_available);
  $("engine-apply").textContent=choice==="latest" && status.engine==="latest" && !current?text("Update engine","Actualizar motor"):choice==="tested" && status.engine!=="tested"?text("Return to tested","Volver al probado"):text("Switch engine","Cambiar motor");
}
async function engineCheck(){
  const [status,whatsapp]=await Promise.all([engine("evolution_engine"),engine("whatsapp_state").catch(()=>null)]);
  renderEngine(status,whatsapp);
  return whatsapp;
}
async function engineOpen(){
  engineStatus=null;$("engine-feedback").textContent="";$("engine-progress").hidden=true;$("engine-notice").textContent="";$("engine-apply").disabled=true;
  $("engine-current").classList.remove("ok");$("engine-current").textContent=text("Checking the WhatsApp engine…","Comprobando el motor de WhatsApp…");
  openDialog("engine-dialog");
  try{
    const [status,whatsapp]=await Promise.all([engine("evolution_engine"),engine("whatsapp_state").catch(()=>null)]);
    document.querySelectorAll('input[name="engine"]').forEach(input=>{input.checked=input.value===status.engine;});
    renderEngine(status,whatsapp);
  }catch(error){$("engine-current").textContent=friendlyError(error);}
}
async function engineApply(){
  const status=engineStatus,choice=engineChoice();
  if(!status || !choice)return;
  const target=choice==="latest"?status.latest:status.tested_version;
  if(!await modal(text("Switch WhatsApp to Evolution "+target+"?","¿Cambiar WhatsApp a Evolution "+target+"?"),engineNotice(status,choice),$("engine-apply").textContent))return;
  openDialog("engine-dialog");
  state.engineBusy=true;$("engine-apply").disabled=true;$("engine-progress").hidden=false;$("engine-progress").value=0;$("engine-feedback").textContent="";
  let polling=false,failure="",result=null;
  const timer=setInterval(async()=>{if(polling)return;polling=true;try{const step=await engine("services_progress");if(step.running && step.action==="engine"){$("engine-progress").value=step.percent||0;$("engine-feedback").textContent=friendlyError(step.stage||"");}}catch{}finally{polling=false;}},1500);
  try{
    await work(text("Switching the WhatsApp engine","Cambiando el motor de WhatsApp"),async()=>{
      try{result=await engine("evolution_engine_apply",{engine:choice,confirmed:true});}catch(error){failure=friendlyError(error);throw error;}
      await refreshDashboard(true);
    });
  }finally{
    clearInterval(timer);state.engineBusy=false;$("engine-progress").hidden=true;
  }
  if(failure){notice();$("engine-feedback").textContent=failure;await engineCheck().catch(()=>{});return;}
  if(!result)return;
  const whatsapp=await engine("whatsapp_state").catch(()=>null);
  renderEngine(result,whatsapp);
  const activate=whatsapp?.state==="activation_required";
  $("engine-feedback").textContent=activate?text("Switched. Activate your free Evolution account below to resume WhatsApp.","Cambio listo. Activa abajo tu cuenta gratuita de Evolution para reanudar WhatsApp."):text("Switched to Evolution ","Cambio listo: Evolution ")+(result.version||"")+".";
  notice(text("WhatsApp engine: Evolution ","Motor de WhatsApp: Evolution ")+(result.version||"")+(activate?text(" · activate it to resume WhatsApp"," · actívalo para reanudar WhatsApp"):""),activate?"warning":"success");
}
document.querySelectorAll('input[name="engine"]').forEach(input=>input.addEventListener("change",engineChoiceChanged));
bind("engine-open",()=>fromSettings(engineOpen));
bind("engine-apply",engineApply);
bind("engine-close",()=>$("engine-dialog").close());
bind("engine-manager",()=>invoke("open_evolution_manager"));
bind("engine-copy-key",async()=>{
  try{await invoke("copy_evolution_key");$("engine-feedback").textContent=text("API key copied. Paste it in Evolution Manager.","Clave de API copiada. Pégala en Evolution Manager.");}
  catch(error){$("engine-feedback").textContent=friendlyError(error);}
});
bind("engine-recheck",async()=>{
  const whatsapp=await engineCheck().catch(error=>{$("engine-feedback").textContent=friendlyError(error);return undefined;});
  if(whatsapp!==undefined)$("engine-feedback").textContent=whatsapp?.state==="activation_required"?text("Evolution is not activated yet.","Evolution aún no está activado."):text("Evolution is active. WhatsApp can resume.","Evolution está activo. WhatsApp puede reanudarse.");
});
bind("wa-activate",async()=>{$("whatsapp-settings").close();await engineOpen();});
