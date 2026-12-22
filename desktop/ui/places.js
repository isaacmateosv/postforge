// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";
// Loaded after app.js, whose helpers it uses. The places window: saved places, the person's own
// Facebook Pages (the only ones Meta lets a connected channel look up) and "near me", which sorts
// the list by distance and never picks a place by itself.
const places={book:null,pages:[],here:null,editing:null,position:null,request:0};

function metersBetween(a,b){
  const rad=degrees=>degrees*Math.PI/180,dLat=rad(b.lat-a.lat),dLon=rad(b.lon-a.lon);
  const h=Math.sin(dLat/2)**2+Math.cos(rad(a.lat))*Math.cos(rad(b.lat))*Math.sin(dLon/2)**2;
  return 12742000*Math.asin(Math.min(1,Math.sqrt(h)));
}
const hasPosition=place=>typeof place.lat==="number" && typeof place.lon==="number";
function distanceLabel(meters){
  const number=(value,digits)=>new Intl.NumberFormat(state.language==="es"?"es-EC":"en",{maximumFractionDigits:digits}).format(value);
  return meters<950?number(Math.max(10,Math.round(meters/10)*10),0)+" m":number(meters/1000,meters<9950?1:0)+" km";
}
// Nearest first once the position is known; places without one keep their order at the end.
function sortedPlaces(list,here){
  if(!here)return list.map(place=>({place,meters:null}));
  return list.map(place=>({place,meters:hasPosition(place)?metersBetween(here,place):null}))
    .sort((a,b)=>(a.meters??Infinity)===(b.meters??Infinity)?0:(a.meters??Infinity)-(b.meters??Infinity));
}

function placesFeedback(message="",kind=""){$("places-feedback").textContent=message;$("places-feedback").dataset.kind=kind;}
function placeRow(title,detail,badges,buttons){
  const row=document.createElement("li"),copy=document.createElement("div"),name=document.createElement("strong"),small=document.createElement("small"),actions=document.createElement("span");
  name.textContent=title;copy.append(name);
  for(const label of badges){const badge=document.createElement("span");badge.className="place-badge";badge.textContent=label;copy.append(badge);}
  small.textContent=detail;copy.append(small);
  actions.className="row-actions";
  for(const [label,action,primary] of buttons){
    const button=document.createElement("button");button.type="button";button.textContent=label;button.setAttribute("aria-label",label+" · "+title);if(primary)button.className="primary";
    button.onclick=()=>Promise.resolve().then(action).catch(error=>placesFeedback(friendlyError(error),"error"));actions.append(button);
  }
  row.append(copy,actions);return row;
}
function renderPlaces(){
  if(!places.book)return;
  const saved=places.book.places,forPost=state.page==="delivery" && !$("preferences-dialog").open;
  const chosen=$("location-id").value;
  const rows=sortedPlaces(saved,places.here).map(({place,meters},index)=>{
    const badges=[];
    if(place.key===places.book.default_place)badges.push(text("Default","Predeterminada"));
    if(meters!==null)badges.push(distanceLabel(meters)+(index===0?text(" · closest"," · el más cercano"):""));
    const detail=place.address || (place.name?"":text("Give it a name so you can recognize it","Ponle un nombre para reconocerlo")) || "ID "+(place.id || place.threads_id);
    const buttons=[[place.name?text("Edit","Editar"):text("Name it","Ponerle nombre"),()=>placeEdit(place)],[text("Remove","Quitar"),()=>placeRemove(place)]];
    if(forPost && place.key===chosen)badges.unshift(text("✓ On this post","✓ En esta publicación"));
    else if(forPost)buttons.unshift([text("Use","Usar"),()=>placeUse(place.key),true]);
    return placeRow(placeName(place),detail,badges,buttons);
  });
  if(!rows.length){const empty=document.createElement("li");empty.className="hint";empty.textContent=text("No places saved yet.","Aún no hay lugares guardados.");rows.push(empty);}
  $("places-list").replaceChildren(...rows);
  // A Page that is the default by ID alone still belongs here: adding it gives it a name.
  const known=new Set(saved.filter(place=>place.name).map(place=>place.id)),offers=places.pages.filter(page=>!known.has(page.id));
  $("places-pages-box").hidden=!offers.length;
  $("places-pages").replaceChildren(...offers.map(page=>placeRow(page.name,page.has_address?page.address:text("Shows no address on Facebook, so it can't be tagged","No muestra una dirección en Facebook, así que no se puede etiquetar"),[],
    page.has_address?[[text("Add","Añadir"),()=>placeStore({...page,key:saved.some(place=>place.key===page.id)?page.id:""}),true]]:[])));
}
// Every screen that lists places follows the same saved data.
function placesUpdated(book){
  places.book=book;
  if(state.options){Object.assign(state.options,{places:book.places,default_place:book.default_place});fillLocations(true);}
  if(state.preferences){
    const before=state.preferences.default_place,shown=$("preference-location").value;
    Object.assign(state.preferences,{places:book.places,default_place:book.default_place});
    fillPlaces($("preference-location"),book,shown===before?book.default_place:shown);
  }
  renderPlaces();
}
async function placesOpen(){
  const request=++places.request;
  Object.assign(places,{book:null,pages:[],here:null});
  placeFormClose();$("places-list").replaceChildren();$("places-pages-box").hidden=true;
  placesFeedback(text("Loading places…","Cargando lugares…"));openDialog("places-dialog");
  try{
    const available=await invoke("position_available").catch(()=>false);
    $("places-near-row").hidden=$("place-position-row").hidden=!available;
    const book=await engine("places");if(request!==places.request)return;
    placesUpdated(book);placesFeedback();
  }catch(error){if(request===places.request)placesFeedback(friendlyError(error),"error");return;}
  // Meta may be slow or offline; saved places work without it.
  try{const found=await engine("places_pages");if(request===places.request){places.pages=found.pages;renderPlaces();}}catch{}
}
function placeUse(key){
  $("location-id").value=key;invalidate();renderLocation();$("places-dialog").close();
}
async function placeStore(place){
  placesFeedback(text("Saving…","Guardando…"));
  const result=await engine("places_save",{key:place.key || "",id:place.id,threads_id:place.threads_id || "",name:place.name,address:place.address || "",lat:place.lat ?? null,lon:place.lon ?? null});
  const chosen=place.key && $("location-id").value===place.key;
  placesUpdated(result);
  if(chosen && result.saved!==place.key){$("location-id").value=result.saved;renderLocation();}
  // A changed ID or name also changes what a review said, so that review is prepared again.
  if(chosen)invalidate();
  renderPlaces();
  placesFeedback(result.checked || places.pages.some(page=>page.id===place.id)?text("✓ Saved. Facebook confirms this Page and its address.","✓ Guardado. Facebook confirma esta página y su dirección.")
    :text("✓ Saved. Facebook only lets PostForge check Pages you manage, so try this one on a single post first.","✓ Guardado. Facebook solo permite comprobar las páginas que administras; pruébalo primero en una sola publicación."),"ok");
}
async function placeRemove(place){
  const isDefault=place.key===places.book.default_place;
  if(!await modal(text("Remove this place?","¿Quitar este lugar?"),placeName(place)+(isDefault?text(" is the default. New posts will start without a location."," es la ubicación predeterminada. Las publicaciones nuevas empezarán sin ubicación."):text(" leaves your list. Scheduled posts keep their location."," sale de tu lista. Las publicaciones programadas conservan su ubicación.")),text("Remove","Quitar")))return;
  const chosen=$("location-id").value===place.key;
  placesUpdated(await engine("places_remove",{key:place.key}));
  if(chosen)invalidate();
  if(places.editing===place.key)placeFormClose();
  placesFeedback(text("✓ Removed.","✓ Se quitó."),"ok");
}
function positionLabel(){
  $("place-position").textContent=places.position?text("✓ This place has a position","✓ Este lugar tiene una posición"):text("Lets PostForge tell you when this place is the closest.","Permite que PostForge te diga cuándo este lugar es el más cercano.");
}
function placeEdit(place={}){
  places.editing=place.key || "";places.position=hasPosition(place)?{lat:place.lat,lon:place.lon}:null;
  $("place-form-title").textContent=place.key?text("Edit place","Editar lugar"):text("Add a place","Añadir un lugar");
  $("place-name").value=place.name || "";$("place-id").value=place.id || "";$("place-threads-id").value=place.threads_id || "";$("place-address").value=place.address || "";
  $("place-threads-row").hidden=!places.book?.threads_location_enabled;
  positionLabel();placesFeedback();placeFormShown(true);$("place-name").focus();
}
// The form takes the list's place, so there is one thing to finish at a time.
function placeFormShown(shown){$("place-form").hidden=!shown;for(const id of ["places-view","places-footer","places-intro"])$(id).hidden=shown;}
function placeFormClose(){places.editing=null;places.position=null;placeFormShown(false);}
async function locate(button){
  button.disabled=true;button.classList.add("loading");
  placesFeedback(text("Finding this computer… macOS may ask for permission.","Buscando este computador… macOS puede pedir permiso."));
  try{return await invoke("current_position");}
  finally{button.disabled=false;button.classList.remove("loading");}
}
async function placesNear(){
  const request=places.request;
  const here=await locate($("places-near"));
  if(request!==places.request || !places.book)return;
  places.here=here;renderPlaces();
  const nearest=sortedPlaces(places.book.places,here)[0];
  placesFeedback(nearest && nearest.meters!==null?text("Closest: ","El más cercano: ")+placeName(nearest.place)+", "+distanceLabel(nearest.meters)+(here.accuracy>500?text(" (approximate position)"," (posición aproximada)"):"")
    :text("None of your places has a saved position. Edit one while you are there and save it.","Ninguno de tus lugares tiene una posición guardada. Edita uno mientras estés ahí y guárdala."));
}
async function placeSubmit(){
  const button=$("place-save");button.disabled=true;
  try{
    await placeStore({key:places.editing,name:$("place-name").value,id:$("place-id").value.trim(),threads_id:$("place-threads-id").value.trim(),address:$("place-address").value,...(places.position || {})});
    const message=$("places-feedback").textContent;placeFormClose();placesFeedback(message,"ok");
  }finally{button.disabled=false;}
}
const placeBind=(id,action)=>bind(id,()=>Promise.resolve().then(action).catch(error=>placesFeedback(friendlyError(error),"error")));
bind("places-open",placesOpen);bind("preference-places",placesOpen);
placeBind("places-near",placesNear);placeBind("place-add",()=>placeEdit());placeBind("place-cancel",()=>{placeFormClose();placesFeedback();});
placeBind("place-here",async()=>{const editing=places.editing,request=places.request,here=await locate($("place-here"));if(request!==places.request || places.editing!==editing)return;places.position={lat:here.lat,lon:here.lon};placesFeedback();positionLabel();});
bind("places-close",()=>$("places-dialog").close());
$("places-dialog").addEventListener("close",()=>{if(!$("places-dialog").open){++places.request;places.here=null;}});
$("place-form").addEventListener("submit",event=>{event.preventDefault();placeSubmit().catch(error=>placesFeedback(friendlyError(error),"error"));});
