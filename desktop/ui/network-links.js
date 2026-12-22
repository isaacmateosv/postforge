// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";
window.PostForgeNetworkLinks={
  create({field,copy,onURL}){
    let latest=null,language=null;
    return {
      update(result,{busy=false,lang="en",placeholder=""}={}){
        if(latest && Number(result.checked_at || 0)<Number(latest.checked_at || 0))return false;
        const changed=!latest || latest.url!==result.url || latest.needs_sync!==result.needs_sync || language!==lang;
        latest=result;language=lang;
        const blocked=busy || result.needs_sync || !result.url || result.reachable===false;
        field.value=result.needs_sync?"":result.url || "";
        field.placeholder=result.needs_sync?placeholder:"";
        field.disabled=!!blocked;copy.disabled=!!blocked;
        if(changed)onURL(result.needs_sync?"":result.url);
        return true;
      },
      resolve(requested){
        if(!latest || latest.needs_sync || !latest.url)throw new Error("Use the detected link before copying. / Usa el enlace detectado antes de copiar.");
        if(latest.reachable===false)throw new Error("Check public access before copying this link. / Comprueba el acceso público antes de copiar este enlace.");
        const path=new URL(requested).pathname;
        if(path!=="/" && !/^\/integrations\/social\/(youtube|facebook|instagram|instagram-standalone|threads|tiktok)$/.test(path))throw new Error("Choose a public or callback link. / Elige un enlace público o de redirección.");
        return latest.url.replace(/\/$/,"")+(path==="/"?"":path);
      }
    };
  }
};

// Keep everyday access separate from developer configuration and social login.
window.PostForgeNetworkGuidance={
  describe(result,lang="en"){
    const es=lang==="es",pick=(en,spanish)=>es?spanish:en;
    const auto=result.auto_renew && result.auto_renew.active ? result.auto_renew : null;
    if(result.needs_sync && auto)return {kind:"changed",sync:true,open:false,title:pick("A new temporary link was found","Se encontró un enlace temporal nuevo"),detail:pick("PostForge switches to it by itself within a minute, and scheduled posts move with it. You can also update it now.","PostForge cambia a este enlace por sí solo en un minuto y las publicaciones programadas se mueven con él. También puedes actualizarlo ahora.")};
    if(!result.reachable && auto){
      const detail=auto.state==="renewing"?pick("Requesting a new link now. It takes about a minute; scheduled posts move to the new link.","Pidiendo un enlace nuevo ahora. Tarda cerca de un minuto; las publicaciones programadas pasan al enlace nuevo.")
        :auto.state==="busy"?pick("PostForge renews it as soon as the post publishing now finishes.","PostForge lo renovará en cuanto termine la publicación en curso.")
        :auto.state==="retry"?pick("The last attempt did not work"+(auto.error?" ("+auto.error+")":"")+". PostForge keeps trying by itself; check that Docker and your internet connection are running.","El último intento no funcionó"+(auto.error?" ("+auto.error+")":"")+". PostForge seguirá intentándolo solo; revisa que Docker y tu conexión a internet estén funcionando.")
        :pick("PostForge renews it automatically if it does not come back within a few minutes. Your social accounts stay connected.","PostForge lo renovará automáticamente si no vuelve en unos minutos. Tus redes siguen conectadas.");
      return {kind:"renewing",sync:false,open:false,title:pick("Postiz’s public link stopped working · PostForge is renewing it","El enlace público de Postiz dejó de funcionar · PostForge lo está renovando"),detail};
    }
    if(result.needs_sync)return {kind:"changed",sync:true,open:false,title:pick("A new temporary link was found","Se encontró un enlace temporal nuevo"),detail:pick("Update PostForge to use the detected link. Your social accounts are not automatically signed out. Do not request another random link.","Actualiza PostForge para usar el enlace detectado. Este cambio no cierra automáticamente las sesiones de tus redes. No pidas otro enlace aleatorio.")};
    if(!result.reachable)return {kind:"unavailable",sync:false,open:false,title:pick("Postiz’s public link could not be reached","No se pudo acceder al enlace público de Postiz"),detail:pick("Check again after confirming Docker and your internet connection are running. This does not mean your social accounts need reconnecting. Start services so PostForge can renew the link by itself.","Confirma que Docker esté en ejecución y que tengas internet; luego vuelve a comprobar. Esto no significa que debas reconectar tus redes. Inicia los servicios para que PostForge renueve el enlace por sí solo.")};
    return {kind:"ready",sync:false,open:true,title:pick("✓ Your Postiz link is ready","✓ Tu enlace de Postiz está listo"),detail:pick("Open Postiz or copy this link. Keep using it while it works. Reconnect a social account only when Connections asks you to; a changed link alone is not a reason to reconnect.","Abre Postiz o copia este enlace. Sigue usándolo mientras funcione. Reconecta una red solo cuando Conexiones lo indique; cambiar de enlace no exige reconectarla.")};
  },
  account(item){return item.state==="reconnect"?"reconnect":item.state==="connected" && !item.can_renew && item.expires?"extend":item.state==="renewal"?"renew":item.state==="paused"?"manage":"none";}
};
