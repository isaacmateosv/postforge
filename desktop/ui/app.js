// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
"use strict";

const invoke = (command, args = {}) => window.__TAURI__.core.invoke(command, args);
const $ = id => document.getElementById(id);
const state = {
  language: localStorage.getItem("language") || "en",
  page: "home", media: [], cover: null, options: null,
  history: [], selected: -1, busy: false, receipt: null
};
const text = (en, es) => state.language === "es" ? es : en;
let feedbackTimeout;
function selectionFeedback({state:result,message}) {
  clearTimeout(feedbackTimeout);
  const box=$("selection-feedback");box.textContent=message;box.dataset.state=result;box.hidden=false;
  feedbackTimeout=setTimeout(()=>{box.hidden=true;},4500);
}
const receiptReturn=window.PostForgeCompletionTimer.create({
  isActive:()=>state.page==="receipt" && !document.hidden && document.hasFocus() && !document.querySelector("dialog[open]"),
  onTick:seconds=>{
    $("receipt-countdown").textContent=text("Returning to Dashboard in ","Volverás al inicio en ")+seconds+text(" seconds"," segundos");
    $("receipt-progress").value=seconds;
  },
  onDone:()=>showPage("home")
});
function stopReceiptReturn(){receiptReturn.stop();$("receipt-return").hidden=true;}
function renderActionDock(){
  const page=state.page;$("workflow-actions").hidden=!["compose","delivery","review"].includes(page);
  for(const name of ["compose","delivery","review"])$(name+"-actions").hidden=name!==page;
  $("workflow-next-title").textContent=page==="compose"?text("Next: choose where and when","Siguiente: elige dónde y cuándo"):page==="delivery"?text("Next: bake and review your plan","Siguiente: hornea y revisa tu plan"):text("Ready to save or schedule?","¿Listo para guardar o programar?");
  $("workflow-next-detail").textContent=page==="delivery"?text("⌘ / Ctrl + Enter · nothing is published yet","⌘ / Ctrl + Enter · aún no se publica nada"):page==="review"?text("Drafts for later approval, or schedule the reviewed plan","Guarda borradores para aprobar después o programa el plan revisado"):text("Your caption and media stay with you","Se conservan tu texto y tus archivos");
}
const labels = {
  subtitle: ["Compose, choose delivery, then review", "Redacta, elige destinos y revisa"],
  help: ["Help", "Ayuda"], reconnect: ["Refresh status", "Actualizar estado"], workspace: ["Locate recovered installation", "Localizar instalación recuperada"],
  "add-media": ["Choose files", "Elegir archivos"], "clear-media": ["Clear files", "Quitar archivos"],
  "to-delivery": ["Choose delivery →", "Elegir destinos →"], "back-compose": ["← Compose", "← Redactar"],
  bake: ["👨‍🍳 Bake and review", "👨‍🍳 Hornea y revisa"],
  "cover-image": ["Choose cover image", "Elegir portada"], "cover-clear": ["Clear cover", "Quitar portada"],
  "edit-inputs": ["Edit inputs", "Editar opciones"], another: ["Try Another Caption", "Probar otro texto"],
  "edit-caption": ["Edit caption", "Editar texto"], "save-caption": ["Apply caption", "Aplicar texto"],
  "cancel-edit": ["Cancel", "Cancelar"], create: ["Create Drafts", "Crear borradores"],
  schedule: ["Schedule directly", "Programar directamente"],
  calendar: ["Open Postiz Calendar", "Abrir calendario de Postiz"],
  "new-plan": ["New post", "Nueva publicación"],
  "approve-status": ["Approve WhatsApp Status", "Aprobar Estado de WhatsApp"],
  new: ["Clear composer", "Limpiar formulario"],
  cleanup: ["Remove posts", "Eliminar publicaciones"]
};

function localize() {
  document.documentElement.lang = state.language === "es" ? "es-EC" : "en";
  $("language").value = state.language;
  $("language").setAttribute("aria-label", text("Language", "Idioma"));
  $("notices").setAttribute("aria-label", text("Notifications", "Notificaciones"));
  document.querySelectorAll("[data-en]").forEach(node => node.textContent = node.dataset[state.language]);
  renderNotices();
  Object.entries(labels).forEach(([id, values]) => $(id).textContent = values[state.language === "es" ? 1 : 0]);
  $("body-label").textContent = text("Your message or idea", "Tu mensaje o idea");
  $("body").placeholder = text("What would you like to share?", "¿Qué quieres compartir?");
  $("drop-label").textContent = text("Choose files or drop them here. You can also continue with text only.", "Elige archivos o arrástralos aquí. También puedes continuar solo con texto.");
  $("text-warning").textContent = text(
    "Text-only announcement. Facebook posts, Threads posts and WhatsApp Status accept text. The other placements need media.",
    "Anuncio solo de texto. Las publicaciones de Facebook, Threads y los Estados de WhatsApp admiten texto. Los otros formatos requieren archivos.");
  $("final-tag").placeholder = text("#MyBusiness", "#MiNegocio");
  $("previous").setAttribute("aria-label", text("Previous caption", "Texto anterior"));
  $("next").setAttribute("aria-label", text("Next caption", "Texto siguiente"));
  $("telegram-owners").setAttribute("aria-label", text("Detected private accounts", "Cuentas privadas encontradas"));
  $("wa-receipts").textContent=$("wa-receipt-history").hidden?text("View delivery receipts","Ver recibos de entrega"):text("Hide delivery receipts","Ocultar recibos de entrega");
  updateModeHint();
  renderMedia();
  renderSteps();
  renderDestinations();
  renderSelectAll();
  if (state.options) fillLocations(true);
  if (state.selected >= 0) renderReview();
  $("workspace-status").textContent = text("Private data · on your device", "Datos privados · en tu equipo");
  if (state.dashboard) renderDashboard();
}

function updateModeHint() {
  const exact = document.querySelector('input[name="mode"]:checked').value === "exact";
  $("mode-hint").textContent = exact
    ? text("Your wording is preserved. A configured business hashtag is added at the end.", "Se conserva tu redacción. La etiqueta del negocio se añade al final si está configurada.")
    : text("Give the facts and tone you want. Destinations and time are chosen separately.", "Indica los datos y el tono que buscas. Los destinos y la hora se eligen aparte.");
}

function renderSteps() {
  renderActionDock();
  $("steps").replaceChildren();
  const steps = [
    ["compose", text("1 · Compose", "1 · Redacta")],
    ["delivery", text("2 · Delivery", "2 · Destinos")],
    ["review", text("3 · Review & finish", "3 · Revisa y termina")]
  ];
  for (const [id, label] of steps) {
    const button = document.createElement("button");
    const done = id === "compose" ? !!$("body").value.trim() : id === "delivery" ? state.selected >= 0 : !!state.receipt;
    button.textContent = done ? "✓ " + label : label;
    button.classList.toggle("complete", done);
    button.classList.toggle("active", state.page === id);
    button.disabled = state.busy || (id === "review" && state.selected < 0)
      || (id === "delivery" && !$("body").value.trim());
    button.onclick = () => id === "delivery" ? delivery() : showPage(id);
    $("steps").append(button);
  }
}

function showPage(page) {
  window.PostForgeMedia.pause();
  if(page!=="receipt")stopReceiptReturn();
  state.page = page;
  document.querySelector("main").scrollTop = 0;
  $("steps").hidden = page === "home";
  if (page === "home") refreshDashboard(true);
  document.querySelectorAll(".page").forEach(node => node.hidden = node.id !== page);
  renderSteps();
  $("new").hidden = !["compose","delivery","review"].includes(page);
}

const openDialog = id => window.PostForgeDialogs.open(id);

// Notifications share one area under the steps. Each notice has a key: a repeated condition updates
// its notice in place and clears it once resolved. Warnings and errors stay until dismissed (a
// dismissed condition returns only if it changes), busy notices end with their task and success
// notes fade after a few seconds. Messages may be functions so they follow a language change.
const notices = new Map(), dismissedNotices = new Map();
const noticeIcons = {
  error: '<circle cx="8" cy="8" r="6.4"/><path d="M5.7 5.7l4.6 4.6M10.3 5.7l-4.6 4.6"/>',
  warning: '<path d="M8 2.2 14.4 13.4H1.6Z"/><path d="M8 6.5v3.1M8 11.3v.2"/>',
  success: '<circle cx="8" cy="8" r="6.4"/><path d="m5.2 8.2 1.9 1.9 3.8-4"/>'
};
const noticeText = value => typeof value === "function" ? value() : value;
function showNotice(key, spec = null) {
  clearTimeout(notices.get(key)?.timer);
  const message = spec && noticeText(spec.message);
  if (!message) { notices.delete(key); dismissedNotices.delete(key); }
  else if (spec.condition && dismissedNotices.get(key) === message) notices.delete(key);
  else notices.set(key, {kind: "warning", ...spec});
  renderNotice(key);
}
function fadeNotice(key, delay) {
  const entry = notices.get(key);
  if (entry?.kind !== "success") return;
  clearTimeout(entry.timer);
  entry.timer = setTimeout(() => showNotice(key), delay);
}
function renderNotice(key) {
  const area = $("notices"), entry = notices.get(key);
  let node = [...area.children].find(child => child.dataset.notice === key);
  if (!entry) { node?.remove(); area.hidden = !area.children.length; return; }
  if (!node) {
    node = document.createElement("div");
    node.dataset.notice = key;
    const hold = () => clearTimeout(notices.get(key)?.timer), release = () => fadeNotice(key, 3000);
    node.addEventListener("mouseenter", hold); node.addEventListener("focusin", hold);
    node.addEventListener("mouseleave", release); node.addEventListener("focusout", release);
    area.append(node);
  }
  node.className = "notice " + entry.kind;
  const icon = document.createElement("span");
  icon.className = entry.kind === "busy" ? "spinner" : "notice-icon";
  icon.setAttribute("aria-hidden", "true");
  if (entry.kind !== "busy") icon.innerHTML = '<svg viewBox="0 0 16 16">' + noticeIcons[entry.kind] + "</svg>";
  const body = document.createElement("p");
  body.textContent = noticeText(entry.message);
  node.replaceChildren(icon, body);
  if (entry.action) {
    const action = document.createElement("button");
    action.textContent = noticeText(entry.actionLabel);
    action.onclick = () => Promise.resolve().then(entry.action).catch(error => notice(friendlyError(error), "error"));
    node.append(action);
  }
  if (entry.kind !== "busy") {
    const close = document.createElement("button");
    close.className = "notice-close";
    close.setAttribute("aria-label", text("Dismiss notification", "Descartar notificación"));
    close.textContent = "×";
    close.onclick = () => {
      if (entry.condition) dismissedNotices.set(key, noticeText(entry.message));
      clearTimeout(entry.timer); notices.delete(key); renderNotice(key);
    };
    node.append(close);
  }
  fadeNotice(key, entry.timeout || 6000);
  area.hidden = false;
}
function renderNotices() { for (const key of notices.keys()) renderNotice(key); }
// The general notice, for validation and task results: kind is true (busy), "warning", "error" or "success".
function notice(message = "", kind = "warning") {
  showNotice("general", message ? {message, kind: kind === true ? "busy" : kind || "warning"} : null);
}

async function engine(operation, payload = {}) {
  return invoke("engine", { operation, payload });
}

// visual: true = baking whisk (captions), "send" = scheduling animation with rotating steps.
let sendingTimer=null;
function sendingVisual(show,title=""){
  clearInterval(sendingTimer);sendingTimer=null;
  $("sending-visual").hidden=!show;
  if(!show)return;
  const steps=[text("Preparing your media","Preparando tus archivos"),text("Uploading to Postiz","Subiendo a Postiz"),text("Queueing each network","Programando cada red"),text("Checking the schedule","Revisando la programación")];
  let index=0;$("sending-title").textContent=title;$("sending-step").textContent=steps[0];
  sendingTimer=setInterval(()=>{index=Math.min(index+1,steps.length-1);$("sending-step").textContent=steps[index];},2600);
}
async function work(message, action, visual=false) {
  const baking=visual===true,sending=visual==="send";
  if (state.busy) return;
  state.busy = true;
  // The pressed button shows a spinner in place of its label until the work ends.
  const pressed=document.activeElement?.tagName==="BUTTON"?document.activeElement:null;
  pressed?.classList.add("loading");
  updateTray();
  renderSteps();
  const controls = document.querySelectorAll("main button, main input, main textarea, main select, header button, header select, footer button, #workflow-actions button, #telegram-settings button, #telegram-settings input, #telegram-settings select");
  controls.forEach(node => node.disabled = true);
  notice(baking || sending ? "" : message, true);
  $("baking-visual").hidden = !baking;
  if(sending)sendingVisual(true,message);
  try {
    await action();
    notice();
  } catch (error) {
    notice(text("Please review this before continuing.\n", "Revisa esto antes de continuar.\n") + friendlyError(error), "error");
  } finally {
    $("baking-visual").hidden = true;
    sendingVisual(false);
    state.busy = false;
    pressed?.classList.remove("loading");
    updateTray();
    controls.forEach(node => node.disabled = false);
    $("placement").disabled = state.media.length === 0;
    renderDestinations();
    renderSteps();
    if (state.selected >= 0) updateVersionControls();
  }
}

function invalidate() {
  state.history = [];
  state.selected = -1;
  state.receipt = null;
  renderSteps();
}

function renderMedia() {
  $("media-list").replaceChildren();
  for (const path of state.media) {
    const row = document.createElement("li");
    row.textContent = path.split(/[\\/]/).pop();
    $("media-list").append(row);
  }
  $("clear-media").hidden = state.media.length === 0;
  $("cover-options").hidden = !state.media.some(path => /\.(mp4|mov|m4v|webm|mkv|avi|3gp)$/i.test(path));
  $("cover-name").textContent = state.cover?.split(/[\\/]/).pop() || "";
  window.PostForgeMedia.update(state.media,state.cover,$("cover-second").value || null,state.language);
}

async function addMedia() {
  const paths = await invoke("choose_files", { imagesOnly: false });
  if (!paths.length) return;
  const combined=[...new Set([...state.media,...paths])];
  if (combined.length > 10) {
    notice(text("Choose up to ten files.", "Elige hasta diez archivos."));
    return;
  }
  state.media = combined;
  invalidate();
  renderMedia();
}

function delivery() {
  if (!$("body").value.trim()) {
    notice(text("Write your message or idea first.", "Primero escribe tu mensaje o idea."));
    return;
  }
  if (!state.options) {
    showNotice("general", {message: text("Start local services first.", "Primero enciende los servicios locales."), action: servicesOpen, actionLabel: () => text("Open services", "Abrir servicios")});
    return;
  }
  $("text-warning").hidden = state.media.length > 0;
  $("placement").disabled = state.media.length === 0;
  $("wa-text-options").hidden = state.media.length > 0;
  suggestTime();
  renderDestinations();
  showPage("delivery");
}

function renderDestinations() {
  if (!state.options) return;
  const previous = new Set([...$("destinations").querySelectorAll("input:checked")].map(input => input.value));
  const first = $("destinations").childElementCount === 0;
  $("destinations").replaceChildren();
  for (const network of state.options.networks) {
    const blocked = state.media.length === 0 && !network.text;
    const label = document.createElement("label");
    label.className = "destination";
    label.classList.toggle("disabled", blocked);
    const input = document.createElement("input");
    input.type = "checkbox";
    input.value = network.id;
    input.disabled = blocked;
    input.checked = !blocked && (first || previous.has(network.id));
    input.onchange = () => { invalidate(); updateNetworkOptions(); };
    const description = document.createElement("span");
    description.textContent = network.id === "whatsapp" ? text("WhatsApp Status", "Estado de WhatsApp") : network.name;
    const sub = document.createElement("small");
    sub.textContent = network.id === "whatsapp" && !state.dashboard?.whatsapp?.connected ? text("Link WhatsApp before approving Status", "Vincula WhatsApp antes de aprobar el Estado") : blocked ? text("Photo or video required", "Requiere foto o video") : network.accounts.join(" · ");
    description.append(sub);
    label.append(input, description);
    $("destinations").append(label);
  }
  updateNetworkOptions();
}

function updateNetworkOptions() {
  const selected = new Set([...$("destinations").querySelectorAll("input:checked")].map(input => input.value));
  $("youtube-options").hidden = !selected.has("youtube");
  $("wa-text-options").hidden = state.media.length > 0 || !selected.has("whatsapp");
  renderSelectAll();
  renderYouTubeRoute();
  renderLocation();
}

// One button selects every supported destination and, once they all are, clears them again.
function allDestinationsSelected() {
  const inputs = [...$("destinations").querySelectorAll("input:not(:disabled)")];
  return inputs.length > 0 && inputs.every(input => input.checked);
}
function renderSelectAll() {
  const inputs = $("destinations").querySelectorAll("input:not(:disabled)");
  $("select-all").textContent = allDestinationsSelected() ? text("Unselect all", "Desmarcar todos") : text("Select all supported", "Elegir todos los compatibles");
  $("select-all").disabled = inputs.length === 0;
}

function form() {
  return {
    body: $("body").value,
    mode: document.querySelector('input[name="mode"]:checked').value,
    networks: [...$("destinations").querySelectorAll("input:checked")].map(input => input.value),
    post_at: $("post-at").value,
    media: state.media,
    placement: $("placement").value,
    cover_image: state.cover,
    cover_second: $("cover-second").value || null,
    final_tag: $("final-tag").value,
    ...locationFields(),
    language: state.language,
    youtube_mode: $("youtube-mode").value,
    whatsapp_background: $("wa-background").value,
    text_confirmed: state.media.length === 0
  };
}

// Locations are picked by name from the saved places (places.js manages them).
function placeName(place) {
  return place.name || text("Facebook Page ", "Página de Facebook ") + (place.id || place.threads_id);
}
function fillPlaces(select, book, chosen) {
  const options = [["", text("No location", "Sin ubicación")]].concat((book?.places || []).map(place =>
    [place.key, placeName(place) + (place.key === book.default_place && select.id === "location-id" ? text(" · default", " · predeterminada") : "")]));
  select.replaceChildren(...options.map(([value, label]) => {
    const option = document.createElement("option"); option.value = value; option.textContent = label; return option;
  }));
  select.value = options.some(([value]) => value === chosen) ? chosen : "";
}
// A new composer starts with the default; keep=true redraws the list around the current choice.
function fillLocations(keep = false) {
  fillPlaces($("location-id"), state.options, keep ? $("location-id").value : state.options.default_place || "");
  renderLocation();
}
function locationFields() {
  const place = (state.options?.places || []).find(item => item.key === $("location-id").value);
  return {location_id: place?.id || "", threads_location_id: state.options?.threads_location_enabled && place?.threads_id || ""};
}
// Says where the tag will show for these choices, and hides the field when nothing can carry one.
function renderLocation() {
  const chosen = new Set([...$("destinations").querySelectorAll("input:checked")].map(input => input.value));
  const threads = !!state.options?.threads_location_enabled && chosen.has("threads");
  const stories = state.media.length > 0 && $("placement").value === "story";
  const video = state.media.some(path => /\.(mp4|mov|m4v|webm|mkv|avi|3gp)$/i.test(path));
  $("location-row").hidden = stories || !chosen.has("instagram") && !chosen.has("facebook") && !threads;
  const place = (state.options?.places || []).find(item => item.key === $("location-id").value);
  if (!place) { $("location-hint").textContent = ""; return; }
  const shows = [];
  if (place.id && !stories && chosen.has("instagram")) shows.push("Instagram");
  if (place.id && !stories && chosen.has("facebook") && !video) shows.push("Facebook");
  if (place.threads_id && threads) shows.push("Threads");
  $("location-hint").textContent = [place.address, shows.length ? text("Shows on ", "Se muestra en ") + shows.join(", ")
    : text("None of these posts can show it", "Ninguna de estas publicaciones puede mostrarla")].filter(Boolean).join(" · ")
    + (video && chosen.has("facebook") && place.id && !stories ? text(". Facebook videos can't carry a location.", ". Los videos de Facebook no admiten ubicación.") : "");
}

function current() { return state.history[state.selected]; }

function remember(result) {
  const same = state.history.findIndex(item => item.plan.caption === result.plan.caption && item.plan.threads_caption === result.plan.threads_caption);
  if (same >= 0) { state.history[same] = result; state.selected = same; return; }
  state.history.push(result);
  if (state.history.length > 8) state.history.shift();
  state.selected = state.history.length - 1;
}

function renderReview() {
  const result = current();
  if (!result) return;
  const plan = result.plan;
  $("plan-meta").replaceChildren();
  const when = document.createElement("p");
  when.textContent = new Intl.DateTimeFormat(state.language === "es" ? "es-EC" : "en", {
    dateStyle: "medium", timeStyle: "short", timeZone: state.options.timezone
  }).format(new Date(plan.when_utc)) + " · " + state.options.timezone;
  const destinations = document.createElement("ul");
  for (const target of plan.targets) {
    const item = document.createElement("li");
    const network = target.network === "whatsapp" ? text("WhatsApp Status", "Estado de WhatsApp")
      : state.options.networks.find(item => item.id === target.network)?.name || target.network;
    const placement = target.network === "youtube" ? (plan.short ? " · Short" : text(" · Video", " · Video")) : target.placement === "story" ? text(" · Story", " · Historia")
      : target.placement === "feed" ? text(" · Post", " · Publicación") : "";
    item.textContent = network + (target.network === "whatsapp" ? "" : " · " + target.channel + placement)
      + (target.parts > 1 ? text(" · ", " · ") + target.parts + text(" segments / drafts", " segmentos / borradores") : "")
      + (target.cover ? text(" · ✓ Selected cover", " · ✓ Portada elegida") : "");
    destinations.append(item);
  }
  $("plan-meta").append(when, destinations);
  $("review-post-at").value = new Intl.DateTimeFormat("sv-SE", {timeZone:state.options.timezone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(plan.when_utc)).replace(" ","T");
  $("warnings").textContent = [...(plan.notes || []), ...(plan.warnings || [])].join("\n\n");
  renderCopy();
  updateVersionControls();
}

function renderCopy() {
  const plan = current().plan;
  $("copy").replaceChildren();
  const main = document.createElement("div");
  main.textContent = plan.caption;
  $("copy").append(main);
  main.className = "copy-primary";
  if (plan.youtube_title) {
    const section = document.createElement("div"); section.className = "platform-copy";
    const heading = document.createElement("h3"); heading.textContent = text("YouTube title", "Título de YouTube");
    const value = document.createElement("p"); value.textContent = plan.youtube_title;
    const button = document.createElement("button"); button.textContent = text("Edit title", "Editar título");
    button.onclick = editYoutubeTitle;
    const retry = document.createElement("button"); retry.textContent = text("Try another title", "Probar otro título");
    retry.onclick = async () => { await work(text("Preparing another title", "Preparando otro título"), async () => {
      state.history[state.selected] = await engine("revise", {review_id:current().review_id, regenerate_title:true});
      renderCopy();
    }); };
    const actions = document.createElement("div"); actions.className = "actions wrap"; actions.append(button,retry);
    section.append(heading,value,actions); $("copy").append(section);
  }
  if(plan.youtube_caption && plan.youtube_caption!==plan.caption){
    const section=document.createElement("div");section.className="platform-copy";
    const heading=document.createElement("h3");heading.textContent=text("YouTube description","Descripción de YouTube");
    const body=document.createElement("p");body.textContent=plan.youtube_caption;section.append(heading,body);$("copy").append(section);
  }
  if (plan.threads_caption) {
    const details = document.createElement("details");
    const summary = document.createElement("summary"); summary.textContent = text("Threads adaptation · same idea, shorter", "Adaptación para Threads · misma idea, más corta");
    const value = document.createElement("p"); value.textContent = plan.threads_caption;
    details.append(summary,value); $("copy").append(details);
  }

}

function updateVersionControls() {
  const editing=!$("caption-editor").hidden;
  $("another").disabled=state.busy || editing;
  $("edit-caption").disabled=state.busy || editing;
  $("previous").disabled = state.busy || editing || state.selected <= 0;
  $("next").disabled = state.busy || editing || state.selected >= state.history.length - 1;
  $("version").textContent = (state.selected + 1) + text(" of ", " de ") + state.history.length;
  // A renewed link needs no new review (sending signs media for the current link); only a link
  // change still waiting to be applied holds sending back, and the agent applies it within a minute.
  const stale=!!state.network?.needs_sync;
  $("schedule").disabled = state.busy || editing || stale || !current()?.plan.direct_schedule_available;
  $("create").disabled = state.busy || editing || stale || state.selected < 0;
}

function navigateVersion(offset) {
  const next = state.selected + offset;
  if (next < 0 || next >= state.history.length) return;
  state.selected = next;
  renderCopy();
  updateVersionControls();
}

function modal(title, content, confirmLabel = text("Continue", "Continuar")) {
  return new Promise(resolve => {
    $("modal-title").textContent = title;
    $("modal-body").replaceChildren();
    if (typeof content === "string") {
      const paragraph = document.createElement("p");
      paragraph.textContent = content;
      $("modal-body").append(paragraph);
    } else {
      $("modal-body").append(content);
    }
    $("modal-cancel").textContent = text("Cancel", "Cancelar");
    $("modal-confirm").textContent = confirmLabel;
    $("modal-confirm").onclick = () => { $("modal").close(); resolve(true); };
    $("modal-cancel").onclick = () => { $("modal").close(); resolve(false); };
    $("modal").oncancel = () => resolve(false);
    openDialog("modal");
  });
}

async function bake() {
  const data = form();
  if (!data.networks.length) {
    notice(text("Choose at least one destination.", "Elige al menos un destino."));
    return;
  }
  if (!data.post_at) {
    notice(text("Choose a future date and time.", "Elige una fecha y hora futuras."));
    return;
  }
  const hasVideo = data.media.some(path => /\.(mp4|mov|m4v|webm|mkv)$/i.test(path));
  if (hasVideo && !data.cover_image && data.cover_second === null) {
    const proceed = await modal(text("Continue without a selected cover?", "¿Continuar sin elegir portada?"),
      text("You can go back and choose an image or a frame. Supported platforms use their default cover if you continue.",
           "Puedes volver y elegir una imagen o un fotograma. Si continúas, las plataformas compatibles usarán su portada predeterminada."));
    if (!proceed) return;
  }
  await work(text("Baking your plan ✦", "Horneando tu plan ✦"), async () => {
    const result = await engine("preview", data);
    state.history = [];
    remember(result);
    renderReview();
    showPage("review");
  }, true);
}

async function revise(edited) {
  const id = current()?.review_id;
  if (!id) return;
  await work(text("Preparing another caption", "Preparando otro texto"), async () => {
    const payload = { review_id: id };
    if (edited !== undefined) payload.edited = edited;
    const revised = await engine("revise", payload);
    if (edited !== undefined) state.history[state.selected] = revised;
    else remember(revised);
    renderCopy();
    $("caption-editor").hidden = true;
    $("copy").hidden = false;
  });
}

function submissionMessage(plan,mode){
  const hasStatus=plan.targets?.some(target=>target.network==="whatsapp");
  const inbox=(plan.notes||[]).some(note=>note.startsWith("TikTok:"));
  let message=mode==="schedule"?text("Schedule this reviewed plan for the selected time?","¿Programar este plan revisado a la hora elegida?"):text("Create Postiz drafts for later review and approval?","¿Crear borradores en Postiz para revisarlos y aprobarlos después?");
  if(hasStatus)message+="\n\n"+(mode==="schedule"?text("This also approves WhatsApp Status delivery to the audience saved with this plan.","Esto también aprueba el Estado de WhatsApp para la audiencia guardada con este plan."):text("WhatsApp Status will wait for your separate approval.","El Estado de WhatsApp esperará tu aprobación por separado."));
  if(inbox)message+="\n\n"+text("TikTok Inbox Upload sends the video to TikTok. You must paste the caption, choose its cover and finish publishing there.","La carga a la bandeja de TikTok envía el video a TikTok. Debes pegar el texto, elegir la portada y terminar de publicar allí.");
  return message;
}

async function submit(mode) {
  if (!current() || state.busy) return;
  if (!$("caption-editor").hidden) { notice(text("Apply or cancel your caption edit before continuing.","Aplica o cancela la edición del texto antes de continuar.")); return; }
  if ($("review-post-at").value !== new Intl.DateTimeFormat("sv-SE", {timeZone:state.options.timezone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(current().plan.when_utc)).replace(" ","T")) { if (!await rescheduleReview()) return; }
  const result = current();
  if (!result) return;
  const prompt = submissionMessage(result.plan,mode);
  const confirm = mode === "schedule" ? text("Schedule posts", "Programar publicaciones") : labels.create[state.language === "es" ? 1 : 0];
  if (!await modal(text("Confirm this plan", "Confirma este plan"), prompt, confirm)) return;
  await work(mode === "schedule" ? text("Scheduling your posts", "Programando tus publicaciones") : text("Creating your drafts", "Creando tus borradores"), async () => {
    state.receipt = await engine("submit", { review_id: result.review_id, mode });
    refreshDashboard(true);
    $("receipt-title").textContent = mode === "schedule" ? text("Delivery scheduled", "Envío programado") : text("Drafts prepared", "Borradores preparados");
    $("receipt-content").textContent = text("Postiz entries: ", "Elementos de Postiz: ")
      + (state.receipt.drafts || []).filter(item => item.post_id).length
      + (state.receipt.whatsapp_scheduled ? text("\nWhatsApp Status is approved and scheduled.", "\nEl Estado de WhatsApp está aprobado y programado.") : state.receipt.whatsapp_pending_id ? text("\nWhatsApp Status is waiting for separate approval.", "\nEl Estado de WhatsApp espera su aprobación por separado.") : "");
    const tiktokInbox=(state.receipt.notes||[]).find(note=>note.startsWith("TikTok:"));
    if(tiktokInbox)$("receipt-content").textContent+="\n\n"+tiktokInbox;
    $("receipt-tiktok-copy").hidden=!tiktokInbox;
    $("approve-status").hidden = !state.receipt.whatsapp_pending_id || state.receipt.whatsapp_scheduled;
    showPage("receipt");
    $("receipt-title").focus({preventScroll:true});
    if(mode==="schedule" && !tiktokInbox) {$("receipt-return").hidden=false;receiptReturn.start(8);}
  }, "send");
}

async function approveStatus() {
  if (!await modal(text("Approve this WhatsApp Status?", "¿Aprobar este Estado de WhatsApp?"),
      text("It will go to the configured Status audience at the reviewed time, or soon if that time passed.",
           "Se enviará al público de Estados configurado a la hora revisada o cuanto antes si esa hora ya pasó."),
      text("Approve Status", "Aprobar Estado"))) return;
  await work(text("Approving Status", "Aprobando Estado"), async () => {
    await engine("approve_status", { id: state.receipt.whatsapp_pending_id });
    $("approve-status").hidden = true;
  });
}

async function cleanup() {
  const choices = document.createElement("select");
  for (const [value, label] of [
    ["drafts", text("Unpublished drafts (including failed attempts)", "Borradores sin publicar (incluye intentos fallidos)")],
    ["queue", text("Cancel scheduled posts and pending WhatsApp Status", "Cancelar publicaciones programadas y Estados pendientes")],
    ["all", text("Both drafts and scheduled posts", "Ambos: borradores y publicaciones programadas")]
  ]) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    choices.append(option);
  }
  if (!await modal(text("What would you like to remove?", "¿Qué publicaciones quieres eliminar?"), choices)) return;
  await work(text("Reading unpublished work", "Leyendo los elementos pendientes"), async () => {
    const snapshot = await engine("cleanup_preview", { scope: choices.value });
    const prompt = snapshot.post_count + text(" Postiz entries and ", " elementos de Postiz y ")
      + snapshot.whatsapp_count + text(" WhatsApp Status items. A send already underway may finish. Media follows its retention setting.",
                                       " Estados de WhatsApp. Un envío que ya empezó podría completarse. Los archivos siguen su retención.");
    if (!await modal(text("Review before removing", "Revisa antes de eliminar"), prompt, text("Clear selected work", "Eliminar elementos seleccionados"))) return;
    const result = await engine("cleanup", snapshot);
    await refreshDashboard(true);
    if (result.errors?.length) throw new Error(text("Some entries could not be cancelled. Review Postiz.", "No se pudieron cancelar algunos elementos. Revisa Postiz."));
    await modal(text("Cleanup finished", "Limpieza terminada"),
      result.deleted + text(" Postiz entries cleared. ", " elementos eliminados de Postiz. ") + result.cancelled_whatsapp + text(" Status items cancelled.", " Estados cancelados."),
      text("Done", "Listo"));
  });
}

async function reset(force=false) {
  if (!force && ($("body").value || state.history.length) && !await modal(text("Clear this composer?", "¿Limpiar este formulario?"),
      text("Saved Postiz drafts and queue are managed separately.", "Los borradores guardados y la cola se gestionan por separado."))) return;
  $("body").value = "";
  state.media = [];
  state.cover = null;
  $("cover-second").value = "";
  $("caption-editor").hidden=true;$("copy").hidden=false;
  if(state.options){$("final-tag").value=state.options.final_tag || "";fillLocations();}
  $("body").style.height="";
  soon();
  renderMedia();
  showPage("compose");
  notice();
}

function momentLabel(value) {
  if (!value) return text("Nothing scheduled", "Nada programado");
  const normalized = /(?:Z|[+-]\d\d:?\d\d)$/.test(value) ? value : value + "Z";
  return new Intl.DateTimeFormat(state.language === "es" ? "es-EC" : "en", {
    dateStyle: "medium", timeStyle: "short", timeZone: state.options?.timezone || "America/Guayaquil"
  }).format(new Date(normalized));
}

function renderDashboard() {
  const data = state.dashboard;
  if (!data) return;
  $("start-post").textContent = $("body").value.trim() && !state.receipt ? text("Continue your post →", "Continúa tu publicación →") : text("＋ New post", "＋ Nueva publicación");
  $("dash-drafts").textContent = data.available ? data.drafts : "—";
  $("dash-queue").textContent = data.available ? data.queue : "—";
  $("dash-next").textContent = data.available ? momentLabel(data.next) : text("Services offline", "Servicios apagados");
  $("dash-updated").textContent = text("Updated ", "Actualizado ") + new Date().toLocaleTimeString(state.language === "es" ? "es-EC" : "en", {hour:"2-digit",minute:"2-digit"});
  $("whatsapp-open").textContent = (data.whatsapp?.connected ? "✓ " : "○ ") + "WhatsApp";
  $("whatsapp-open").classList.toggle("ready", !!data.whatsapp?.connected);
  showNotice("evolution", data.whatsapp?.state === "activation_required" ? {condition: true,
    message: () => text("WhatsApp is paused: Evolution needs its free account activated.", "WhatsApp está en pausa: Evolution necesita activar su cuenta gratuita."),
    action: () => globalThis.engineOpen?.(), actionLabel: () => text("Activate", "Activar")} : null);
  $("telegram-open").textContent = (data.telegram?.running ? "✓ " : "○ ") + "Telegram";
  $("telegram-open").classList.toggle("ready", !!data.telegram?.running);
  $("health").replaceChildren();
  for (const [label, ready, configured, action] of [
    ["Postiz", data.postiz_online, data.available, openVerifiedPostiz]
  ]) {
    const button = document.createElement("span");
    button.className = "health-pill " + (ready ? "ready" : "waiting");
    button.textContent = (ready ? "✓ " : "○ ") + label + " · " + (ready ? text("Connected", "Conectado")
      : configured ? text("Paused", "En pausa") : text("Set up", "Configurar"));
    $("health").append(button);
  }
  const statusItems = data.status_items || [];
  $("status-card").hidden = false;
  const sending=statusItems.filter(item=>item.status==="sending").length;
  const attention=statusItems.filter(item=>item.status==="needs_review" || (item.status==="pending" && !item.approved)).length;
  $("status-count").textContent = " · " + statusItems.length + (statusItems.length === 1 ? text(" item", " estado") : text(" items", " estados"))+(sending?" · "+sending+text(" sending"," en envío"):"")
    +(attention?" · "+attention+(attention===1?text(" needs your decision"," espera tu decisión"):text(" need your decision"," esperan tu decisión")):"");
  // Open the section when a Status newly needs a decision; after that the person's choice stands.
  if (attention && !state.statusAttention) $("status-card").open = true;
  state.statusAttention = attention;
  $("dashboard-status").replaceChildren();
  for (const item of statusItems) {
    const row = document.createElement("article"); row.className = "post-row";
    const content = document.createElement("div");
    const title = document.createElement("strong"); title.textContent = item.caption.slice(0,120) || text("Media Status", "Estado con archivos");
    const note = document.createElement("p"); note.textContent = momentLabel(item.when) + " · " + (item.status === "needs_review"
      ? text("Held for your review · ", "Detenido para tu revisión · ") + heldReason(item)
      : item.status === "sending" ? (item.delivery_parts ? text("Sending part ","Enviando parte ")+item.delivery_part+text(" of "," de ")+item.delivery_parts : text("Sending to audience","Enviando a la audiencia"))+text(" · large audiences can take several minutes"," · las audiencias grandes pueden tardar varios minutos") : item.approved ? text("Approved · waiting for delivery", "Aprobado · esperando el envío") : text("Awaiting your approval", "Espera tu aprobación"));
    const audience=document.createElement("small");audience.textContent=item.audience==="test" ? text("Selected contacts: ","Contactos seleccionados: ")+item.recipient_count : text("Audience: all contacts","Audiencia: todos los contactos");
    content.append(title,note,audience); row.append(content);
    if (item.status === "pending" && !item.approved) {
      const approve = document.createElement("button"); approve.textContent = text("Review Status", "Revisar Estado");
      approve.onclick = async () => {
        const note = item.caption + "\n\n" + momentLabel(item.when) + "\n" + item.media.join("\n") + "\n" + text("Text background: ", "Fondo del texto: ") + item.background
          + text("\nIf the time has passed, approval sends it now.", "\nSi la hora ya pasó, aprobarlo lo enviará ahora.");
        if (!await modal(text("Approve this WhatsApp Status?", "¿Aprobar este Estado de WhatsApp?"), note, text("Approve Status", "Aprobar Estado"))) return;
        await work(text("Approving Status", "Aprobando Estado"), async () => { await engine("approve_status",{id:item.id}); await refreshDashboard(true); });
      };
      row.append(approve);
    }
    if (item.status === "needs_review") row.append(heldActions(item));
    $("dashboard-status").append(row);
  }
  $("dashboard-posts").replaceChildren();
  const list = (data.posts || []).filter(post => !state.dashFilter || post.state === state.dashFilter);
  if (!list.length) {
    const empty = document.createElement("p");
    empty.className = "dashboard-empty";
    empty.textContent = data.available ? text("A little room for your next idea. Your recent drafts and scheduled posts appear here.",
      "Aquí hay espacio para tu próxima idea. Tus borradores y publicaciones programadas aparecerán aquí.")
      : text("Start your local services, then refresh to see saved posts.", "Enciende los servicios locales y actualiza para ver tus publicaciones.");
    $("dashboard-posts").append(empty);
  }
  for (const post of list) {
    const row = document.createElement("article"); row.className = "post-row";
    const badge = document.createElement("span"); badge.className = "post-badge " + post.state.toLowerCase();
    badge.textContent = post.state === "DRAFT" ? text("Draft", "Borrador") : post.state === "QUEUE" ? text("Scheduled", "Programada") : text("Not published", "No publicada");
    const content = document.createElement("div");
    const heading = document.createElement("strong");
    const names = {facebook:"Facebook",instagram:"Instagram","instagram-standalone":"Instagram",threads:"Threads",youtube:"YouTube",tiktok:"TikTok"};
    heading.textContent = (names[post.network] || post.network) + " · " + post.channel;
    const caption = document.createElement("p"); caption.textContent = post.text || text("Media post", "Publicación con archivos");
    const date = document.createElement("small"); date.textContent = momentLabel(post.at);
    content.append(heading,caption,date); row.append(badge,content); $("dashboard-posts").append(row);
  }
}

// A Status is held when its delivery failed or was interrupted. Automatic retry stays off, since an
// unconfirmed send may have reached some contacts; the person decides to send it again or discard it.
const nothingSent = item => /zero valid recipients/i.test(item.review_detail || "");
function heldReason(item) {
  if (nothingSent(item)) return text("nothing was sent: the WhatsApp contact list was empty", "no se envió nada: la lista de contactos de WhatsApp estaba vacía");
  if (item.review_reason === "send_interrupted") return text("sending was interrupted; some contacts may already have it", "el envío se interrumpió; algunos contactos quizá ya lo tienen");
  return item.review_detail ? text("delivery failed: ", "la entrega falló: ") + item.review_detail : text("delivery could not be confirmed", "no se pudo confirmar la entrega");
}
function heldActions(item) {
  const actions = document.createElement("div"); actions.className = "row-actions";
  const retry = document.createElement("button"); retry.textContent = text("Send again", "Enviar de nuevo");
  const discard = document.createElement("button"); discard.textContent = text("Discard", "Descartar");
  retry.onclick = async () => {
    const note = (item.caption.slice(0, 160) || text("Media Status", "Estado con archivos")) + "\n\n"
      + (item.audience === "test" ? text("Selected contacts: ", "Contactos seleccionados: ") + item.recipient_count : text("Audience: all contacts", "Audiencia: todos los contactos"))
      + text("\nIt sends within a minute.", "\nSe enviará en menos de un minuto.")
      + (nothingSent(item) ? "" : text("\nIf part of it already reached people, they may see it twice.", "\nSi una parte ya llegó a algunas personas, podrían verlo dos veces."));
    if (!await modal(text("Send this WhatsApp Status again?", "¿Enviar de nuevo este Estado de WhatsApp?"), note, text("Send again", "Enviar de nuevo"))) return;
    let queued = false;
    await work(text("Queueing the Status again", "Volviendo a poner el Estado en cola"), async () => { await engine("status_resolve", {id: item.id, action: "retry"}); queued = true; await refreshDashboard(true); });
    if (queued) notice(text("Status queued · it sends within a minute", "Estado en cola · se enviará en menos de un minuto"), "success");
  };
  discard.onclick = async () => {
    if (!await modal(text("Discard this WhatsApp Status?", "¿Descartar este Estado de WhatsApp?"),
      text("It won't be sent. Your posts on the other networks are not affected.", "No se enviará. Tus publicaciones en las otras redes no cambian."), text("Discard", "Descartar"))) return;
    let removed = false;
    await work(text("Discarding the Status", "Descartando el Estado"), async () => { await engine("status_resolve", {id: item.id, action: "discard"}); removed = true; await refreshDashboard(true); });
    if (removed) notice(text("Status discarded", "Estado descartado"), "success");
  };
  actions.append(retry, discard);
  return actions;
}

async function refreshDashboard(force=false) {
  if (state.dashboardPending || (!force && Date.now() - (state.dashboardAt || 0) < 20000)) return;
  state.dashboardPending = true;
  try {
    const data = await engine("dashboard");
    const changed = JSON.stringify(data) !== JSON.stringify(state.dashboard);
    state.dashboard = data; state.dashboardAt = Date.now();
    showConnections();
    checkPublicAccess();
    updateTray();
    if (changed || force) { renderDashboard(); if (state.options) renderDestinations(); }
    // Services may come up after launch (Docker auto-start, tray, CLI); clear the stale startup notice.
    if (!state.options) loadOptions();
  }
  catch (error) { $("dashboard-posts").textContent = text("Local services are unavailable. Open Settings for recovery.", "Los servicios locales no están disponibles. Abre Ajustes para recuperarlos."); }
  finally { state.dashboardPending = false; }
}

function minutesFromNow(minutes) {
  return new Intl.DateTimeFormat("sv-SE", {timeZone:state.options?.timezone || "America/Guayaquil",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(Date.now() + minutes * 60000)).replace(" ", "T");
}
function soon() {
  $("post-at").value = state.suggestedTime = minutesFromNow(10);
  invalidate();
}
// Ten minutes from now, kept current until the person picks a time. A picked time stays unless it is
// already too close to schedule (5 minutes); a plan under review keeps the time it was prepared for.
function suggestTime() {
  const value = $("post-at").value;
  if (!state.history.length && (!value || value === state.suggestedTime || value < minutesFromNow(5))) soon();
}

let waTimer = null;
let waChecking = false;
let waHadQR = false;
function waClose() {
  clearInterval(waTimer); waTimer = null;
  $("wa-qr").removeAttribute("src"); $("wa-qr").hidden = true;
}
async function waState() {
  if (waChecking || !$("whatsapp-settings").open) return;
  waChecking = true;
  try {
    // While a QR is on screen, fetch the current one: Evolution replaces it every ~45 s, and since
    // July 2026 WhatsApp's companion_reg_refresh re-renders it after the first scan (scan it again).
    const showingQR = waHadQR && !$("wa-qr").hidden;
    const result = await engine(showingQR ? "whatsapp_connect" : "whatsapp_state");
    if (showingQR && result.qr && $("wa-qr").getAttribute("src") !== result.qr) $("wa-qr").src = result.qr;
    const who=[result.profile_name,result.number].filter(Boolean).join(" · ");
    const activation=result.state==="activation_required",moved=result.state==="moved";
    $("wa-state").textContent = result.connected ? text("✓ Connected","✓ Conectado")+(who?" · "+who:"") : activation ? text("○ Paused · Evolution needs its free account activated","○ En pausa · Evolution necesita activar su cuenta gratuita") : moved ? text("○ Moved to another computer","○ Trasladado a otro computador") : text("○ Not linked · get a QR and scan it with the phone","○ Sin vincular · obtén un QR y escanéalo con el teléfono");
    $("wa-activate").hidden = !activation;
    $("wa-state").classList.toggle("connected", result.connected);
    $("whatsapp-title").textContent = result.connected ? "WhatsApp" : text("Connect WhatsApp", "Conecta WhatsApp");
    $("wa-refresh").hidden = result.connected || activation || moved;
    $("wa-use-here").hidden = !moved;
    $("wa-logout").hidden = !result.connected;
    $("wa-pair-help").hidden = !!result.connected || activation || moved;
    $("wa-refresh").classList.toggle("primary", !result.connected);
    $("wa-close").classList.toggle("primary", !!result.connected);
    if (result.connected) {
      waClose();
      if (waHadQR) {
        waHadQR = false;
        const finish = await engine("whatsapp_finish");
        if (!finish.receipts_ready) $("wa-feedback").textContent = text("Linked. Status receipt setup still needs review.", "Vinculado. Falta revisar la configuración de los recibos de Estado.");
        if (finish.audience_restored) notice(text("Linked. ", "Vinculado. ") + finish.audience_restored.toLocaleString(state.language === "es" ? "es-EC" : "en") + text(" Status contacts were restored.", " contactos de Estado restaurados."), "success");
      }
      await refreshDashboard(true);
    }
  } catch (error) { $("wa-feedback").textContent = friendlyError(error); }
  finally { waChecking = false; }
}
async function whatsappSettings() {
  waClose(); waHadQR = false;
  $("wa-feedback").textContent = "";
  $("wa-state").textContent = text("Checking connection", "Comprobando conexión");
  $("wa-refresh").hidden = false;
  openDialog("whatsapp-settings");
  await readAudience();
  await waState();
  if ($("whatsapp-settings").open && !$("wa-refresh").hidden) waTimer = setInterval(waState, 4000);
}

async function editYoutubeTitle() {
  const input = document.createElement("textarea"); input.rows = 3; input.maxLength = 100;
  input.value = current().plan.youtube_title || "";
  input.setAttribute("aria-label", text("YouTube title · up to 100 characters", "Título de YouTube · hasta 100 caracteres"));
  if (!await modal(text("Edit YouTube title · 100 characters", "Editar título de YouTube · 100 caracteres"), input, text("Save title", "Guardar título"))) return;
  await work(text("Saving title", "Guardando título"), async () => {
    state.history[state.selected] = await engine("revise", {review_id:current().review_id, youtube_title:input.value});
    renderCopy();
  });
}

function friendlyError(error) {
  const parts = String(error).split(" / ");
  return parts.length === 2 ? parts[state.language === "es" ? 1 : 0] : String(error);
}

function renderTelegramStatus(config) {
  $("telegram-open").textContent = (config.running ? "✓ " : "○ ") + "Telegram";
  $("telegram-open").classList.toggle("ready", !!config.running);
  $("telegram-summary").classList.toggle("ok", !!config.running);
  $("telegram-enabled").checked = config.enabled && !config.migration_hold;
  $("telegram-owner").value = config.owner_id;
  $("telegram-language").value = config.language;
  $("telegram-heartbeat").value = config.heartbeat;
  $("telegram-owners").hidden = true;
  $("telegram-summary").textContent = (config.username ? "@" + config.username + " · " : "") + (config.migration_hold
    ? text("Restored settings · paused. Stop the old host, then enable this one.", "Ajustes restaurados · en pausa. Detén el equipo anterior y activa este.")
    : config.running ? text("Connected · owner ", "Conectado · cuenta ") + config.owner_id
    : config.configured ? text("Configured · paused", "Configurado · en pausa")
    : text("Not configured · bring your own bot", "Sin configurar · usa tu propio bot"));
  $("telegram-disconnect").hidden = !(config.has_token || config.owner_id);
  $("telegram-token").placeholder = config.has_token
    ? text("Saved token · leave empty to keep", "Token guardado · deja vacío para conservarlo")
    : text("Paste the token from BotFather", "Pega el token de BotFather");
}

async function telegramSettings() {
  $("telegram-token").value = "";
  $("telegram-feedback").textContent = "";
  renderTelegramStatus(await engine("telegram_status"));
  openDialog("telegram-settings");
  $("telegram-settings").querySelector(".telegram-body").scrollTop = 0;
}

async function telegramAction(action) {
  const buttons = $("telegram-settings").querySelectorAll("button, input, select");
  buttons.forEach(node => node.disabled = true);
  try { await action(); }
  catch (error) { $("telegram-feedback").textContent = friendlyError(error); }
  finally { buttons.forEach(node => node.disabled = false); }
}

let helpRequest=0;
async function help(technical=state.helpTechnical || false) {
  state.helpTechnical=technical;
  const request=++helpRequest;
  openDialog("help-dialog");
  $("help-feedback").textContent=text("Opening guide…","Abriendo guía…");$("help-retry").hidden=true;
  $("help-body").replaceChildren();$("help-body").setAttribute("aria-busy","true");
  $("help-quick").setAttribute("aria-pressed",String(!technical));$("help-technical").setAttribute("aria-pressed",String(technical));
  try {
    const result=await engine("help",{language:state.language,technical});
    if(request!==helpRequest || !$("help-dialog").open) return;
    $("help-body").append(renderHelpDocument(result.markdown));
    $("help-feedback").textContent="";
  } catch(error) {
    if(request!==helpRequest || !$("help-dialog").open) return;
    $("help-feedback").textContent=text("Could not open the guide. ","No se pudo abrir la guía. ")+friendlyError(error);$("help-retry").hidden=false;
  } finally { if(request===helpRequest) $("help-body").setAttribute("aria-busy","false"); }
}
function renderHelpDocument(markdown) {
  const content = document.createElement("div");
  content.className = "help-document";
  let code = false;
  let pre = null;
  let paragraph = [];
  let list = null;
  const inline = (element,value) => {
    const pattern=/\*\*([^*]+)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)]+)\)/g;
    let start=0,match;
    while((match=pattern.exec(value))){
      if(match.index>start)element.append(document.createTextNode(value.slice(start,match.index)));
      const label=match[1]||match[2]||match[3];
      if(match[1]||match[2]){const part=document.createElement(match[1]?"strong":"code");part.textContent=label;element.append(part);}
      else {
        let url;try{url=new URL(match[4],"https://github.com/isaacmateosv/postforge/blob/main/docs/help/");}catch(_){}
        const hosts=["github.com","developers.cloudflare.com","developers.google.com","developers.tiktok.com","docs.postiz.com","support.google.com"];
        if(url && url.protocol==="https:" && !url.username && !url.password && hosts.includes(url.hostname)){
          const link=document.createElement("button");link.className="help-link";link.textContent=label;link.type="button";
          link.addEventListener("click",async()=>{try{await invoke("open_help_link",{url:url.href});}catch(error){$("help-feedback").textContent=friendlyError(error);}});element.append(link);
        }else element.append(document.createTextNode(label));
      }
      start=pattern.lastIndex;
    }
    if(start<value.length)element.append(document.createTextNode(value.slice(start)));
  };
  const flush = () => {
    if (paragraph.length) {
      const element = document.createElement("p");
      inline(element,paragraph.join(" "));
      content.append(element);
      paragraph = [];
    }
  };
  const lines=markdown.split("\n");
  for (let index=0;index<lines.length;index++) {
    const line=lines[index];
    if (line.startsWith(String.fromCharCode(96).repeat(3))) {
      flush(); list = null; code = !code;
      if (code) { pre = document.createElement("pre"); content.append(pre); }
      continue;
    }
    if (code) { pre.textContent += line + "\n"; continue; }
    if(line.trim().startsWith("|") && /^\s*\|?\s*:?-{3,}/.test(lines[index+1]||"")){
      flush();list=null;const table=document.createElement("table"),head=document.createElement("thead"),body=document.createElement("tbody");
      const row=(source,header)=>{const tr=document.createElement("tr");for(const cell of source.trim().replace(/^\||\|$/g,"").split("|")){const td=document.createElement(header?"th":"td");inline(td,cell.trim());if(header)td.setAttribute("scope","col");tr.append(td);}return tr;};
      head.append(row(line,true));index++;
      while((lines[index+1]||"").trim().startsWith("|"))body.append(row(lines[++index],false));
      table.append(head,body);const wrapper=document.createElement("div");wrapper.className="help-table";wrapper.append(table);content.append(wrapper);continue;
    }
    const heading = line.match(/^(#{1,3}) (.+)/);
    const item = line.match(/^(- |\d+\. )(.+)/);
    if (!line.trim() || heading || item) flush();
    if (heading) {
      list = null;
      const element = document.createElement("h" + heading[1].length);
      inline(element,heading[2]);
      content.append(element);
    } else if (item) {
      const kind = item[1] === "- " ? "UL" : "OL";
      if (!list || list.tagName !== kind) { list = document.createElement(kind); content.append(list); }
      const element = document.createElement("li");
      inline(element,item[2]);
      list.append(element);
    } else if (line.trim()) {
      if (list && /^\s+/.test(line)) inline(list.lastElementChild," " + line.trim());
      else { list = null; paragraph.push(line.trim()); }
    } else { list = null; }
  }
  flush();
  return content;
}
bind("help-quick",()=>help(false));bind("help-technical",()=>help(true));
bind("help-retry",()=>help());bind("help-close",()=>{$("help-dialog").close();++helpRequest;});
$("help-dialog").addEventListener("cancel",()=>{++helpRequest;});

async function loadOptions() {
  try {
    state.options = await engine("options");
    $("storage-location").textContent = state.options.workspace;
    $("zone").textContent = state.options.timezone;
    const fresh=!state.defaultsLoaded && !$("body").value;
    if(fresh)$("final-tag").value = state.options.final_tag;
    fillLocations(!fresh && !!state.defaultsLoaded);
    suggestTime();
    state.defaultsLoaded=true;
    renderDestinations();
    showNotice("postiz");
  } catch (error) {
    state.options = null;
    showNotice("postiz", {condition: true, message: () => text("Postiz is unavailable. Start local services; this notice clears once Postiz responds.",
      "Postiz no está disponible. Enciende los servicios locales; este aviso desaparece cuando Postiz responda."),
      action: servicesOpen, actionLabel: () => text("Open services", "Abrir servicios")});
  }
}

function bind(id, action) {
  $(id).onclick = () => Promise.resolve().then(action).catch(error => notice(friendlyError(error), "error"));
}

$("language").onchange = () => {
  state.language = $("language").value;
  localStorage.setItem("language", state.language);
  localize();
  notice();
  if (!state.options) loadOptions();
};
bind("reconnect", async () => { await loadOptions(); await refreshDashboard(true); });
bind("workspace", async () => { if (await invoke("choose_workspace")) { await loadOptions(); await refreshDashboard(true); } });
$("body").oninput = () => {
  invalidate();
  $("body").style.height = "auto";
  $("body").style.height = Math.min(300, $("body").scrollHeight) + "px";
};
document.querySelectorAll('input[name="mode"]').forEach(input => input.onchange = () => { invalidate(); updateModeHint(); });
for (const id of ["post-at", "placement", "final-tag", "location-id", "cover-second", "youtube-mode", "wa-background"]) {
  $(id).onchange = () => { if (id === "cover-second") { state.cover = null; renderMedia(); } invalidate(); if(id==="youtube-mode")renderYouTubeRoute(); if(id==="placement" || id==="location-id")renderLocation(); };
}
bind("add-media", addMedia);
bind("clear-media", () => { state.media = []; state.cover = null; $("cover-second").value=""; invalidate(); renderMedia(); });
bind("cover-image", async () => {
  const selected = await invoke("choose_files", { imagesOnly: true });
  if (selected.length) { state.cover = selected[0]; $("cover-second").value = ""; invalidate(); renderMedia(); }
});
bind("cover-clear", () => { state.cover = null; $("cover-second").value = ""; invalidate(); renderMedia(); });
bind("select-all", () => {
  const checked = !allDestinationsSelected();
  $("destinations").querySelectorAll("input:not(:disabled)").forEach(input => input.checked = checked);
  invalidate();
  updateNetworkOptions();
});
bind("go-home", () => showPage("home"));
bind("start-post", async () => { if (state.receipt) await reset(true); else showPage("compose"); });
bind("home-calendar", openVerifiedPostiz);
bind("show-drafts", () => { state.dashFilter = state.dashFilter === "DRAFT" ? null : "DRAFT"; renderDashboard(); });
bind("show-queue", () => { state.dashFilter = state.dashFilter === "QUEUE" ? null : "QUEUE"; renderDashboard(); });
bind("asap", soon);
bind("settings-open", () => openDialog("app-settings"));
bind("settings-close", () => $("app-settings").close());
bind("whatsapp-open", whatsappSettings);
bind("wa-close", () => { waClose(); $("whatsapp-settings").close(); });
bind("wa-logout", async () => {
  const number=$("wa-state").textContent.replace(/^.*?·\s*/,"");
  if(!await modal(text("Unlink this phone?","¿Desvincular este teléfono?"),text("PostForge stops reading and replying in WhatsApp, and WhatsApp Status can't be sent until a phone is linked again. Drafts, Postiz and social accounts are not affected. Afterwards, get a QR to link the same or another number.\n\nLinked: ","PostForge deja de leer y responder en WhatsApp, y no se pueden enviar Estados hasta vincular un teléfono otra vez. Los borradores, Postiz y las redes no cambian. Después, obtén un QR para vincular el mismo u otro número.\n\nVinculado: ")+number,text("Unlink","Desvincular")))return;
  $("wa-logout").disabled=true;$("wa-feedback").classList?.add("working");$("wa-feedback").textContent=text("Unlinking…","Desvinculando…");
  try{await engine("whatsapp_logout",{confirmed:true});$("wa-feedback").textContent=text("✓ Unlinked. Get a QR to link a phone.","✓ Desvinculado. Obtén un QR para vincular un teléfono.");waHadQR=false;await waState();clearInterval(waTimer);waTimer=setInterval(waState,4000);await refreshDashboard(true);}
  catch(error){$("wa-feedback").textContent=friendlyError(error);}
  finally{$("wa-logout").disabled=false;$("wa-feedback").classList?.remove("working");}
});
bind("wa-use-here", async () => {
  if(!await modal(text("Use WhatsApp here again?","¿Volver a usar WhatsApp aquí?"),text("Do this only if the other computer never used this WhatsApp, or no longer does. Two computers sharing one session break it, and the phone would need a new QR.","Hazlo solo si el otro computador nunca usó este WhatsApp o ya no lo usa. Si dos computadores comparten una sesión, se daña y el teléfono necesitaría un QR nuevo."),text("Use here","Usar aquí")))return;
  $("wa-use-here").disabled=true;
  try{await engine("whatsapp_use_here",{confirmed:true});$("wa-feedback").textContent=text("Reconnecting. This takes a few seconds.","Reconectando. Tarda unos segundos.");clearInterval(waTimer);waTimer=setInterval(waState,4000);}
  catch(error){$("wa-feedback").textContent=friendlyError(error);}
  finally{$("wa-use-here").disabled=false;}
});
$("whatsapp-settings").oncancel = waClose;
bind("wa-refresh", async () => {
  $("wa-refresh").disabled = true;
  try {
    const result = await engine("whatsapp_connect");
    if (result.qr) { $("wa-qr").src = result.qr; $("wa-qr").hidden = false; waHadQR = true; }
    else await waState();
  } catch (error) { $("wa-feedback").textContent = friendlyError(error); }
  finally { $("wa-refresh").disabled = false; }
});
bind("to-delivery", delivery);
bind("back-compose", () => showPage("compose"));
bind("edit-inputs", () => showPage("delivery"));
bind("bake", bake);
bind("previous", () => navigateVersion(-1));
bind("next", () => navigateVersion(1));
bind("another", () => revise());
bind("edit-caption", () => { $("edited").value = current().plan.caption; $("copy").hidden = true; $("caption-editor").hidden = false; updateVersionControls(); $("edited").focus(); });
bind("save-caption", () => revise($("edited").value));
bind("cancel-edit", () => { $("copy").hidden = false; $("caption-editor").hidden = true; updateVersionControls(); });
bind("create", () => submit("draft"));
bind("schedule", () => submit("schedule"));
bind("calendar", openVerifiedPostiz);
bind("approve-status", approveStatus);
bind("new-plan", reset);
bind("new", reset);
bind("cleanup", () => fromSettings(cleanup));
bind("help", help);

bind("telegram-open", telegramSettings);
bind("telegram-inspect", () => telegramAction(async () => {
  const bot = await engine("telegram_inspect", { token: $("telegram-token").value });
  $("telegram-feedback").textContent = text("Validated bot: @", "Bot validado: @") + bot.username;
}));
bind("telegram-detect", () => telegramAction(async () => {
  const result = await engine("telegram_detect", { token: $("telegram-token").value });
  const choices = $("telegram-owners");
  choices.replaceChildren();
  if (result.owners.length > 1) {
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = text("Choose your account", "Elige tu cuenta");
    choices.append(placeholder);
  }
  for (const owner of result.owners) {
    const option = document.createElement("option");
    option.value = owner.id;
    option.textContent = owner.name + (owner.username ? " · @" + owner.username : "") + " · " + owner.id;
    choices.append(option);
  }
  choices.hidden = result.owners.length === 0;
  if (result.owners.length === 1) $("telegram-owner").value = result.owners[0].id;
  else $("telegram-owner").value = "";
  $("telegram-feedback").textContent = result.owners.length
    ? text("Choose your account and review its ID before saving.", "Elige tu cuenta y revisa su ID antes de guardar.")
    : text("No private /start found. Send /start to your bot, then try again.", "No se encontró un /start privado. Envía /start a tu bot y vuelve a intentar.");
}));
$("telegram-owners").onchange = () => { $("telegram-owner").value = $("telegram-owners").value; };
bind("telegram-close", () => { $("telegram-token").value = ""; $("telegram-settings").close(); });
$("telegram-settings").oncancel = () => { $("telegram-token").value = ""; };
bind("telegram-disconnect", async () => {
  if (!await modal(text("Disconnect this bot?", "¿Desconectar este bot?"),
    text("PostForge forgets the bot token and authorized owner on this computer and stops the Telegram receiver. The bot itself is not deleted; you can revoke its token in @BotFather. Then you can enroll a new bot here.",
         "PostForge olvida el token del bot y la cuenta autorizada en este equipo y detiene el receptor de Telegram. El bot no se elimina; puedes revocar su token en @BotFather. Después puedes configurar un bot nuevo aquí."),
    text("Disconnect", "Desconectar"))) return;
  await telegramAction(async () => {
    renderTelegramStatus(await engine("telegram_disconnect", { confirmed: true }));
    $("telegram-token").value = ""; $("telegram-owner").value = "";
    $("telegram-feedback").textContent = text("✓ Disconnected. Paste a new BotFather token to enroll another bot.", "✓ Desconectado. Pega un token nuevo de BotFather para configurar otro bot.");
  });
});
bind("telegram-save", async () => {
  const payload = { token: $("telegram-token").value, owner_id: $("telegram-owner").value,
    enabled: $("telegram-enabled").checked, language: $("telegram-language").value,
    heartbeat: $("telegram-heartbeat").value };
  let bot = null;
  if (payload.enabled) {
    try { bot = await engine("telegram_inspect", { token: payload.token }); }
    catch (error) { $("telegram-feedback").textContent = friendlyError(error); return; }
  }
  const message = payload.enabled
    ? text("Enable @", "¿Activar @") + bot.username + text(" for private owner ", " para la cuenta privada ") + payload.owner_id
      + text("? Ensure the previous receiver is stopped. New bot/owner or migrated setups ignore messages sent before activation. Heartbeat: ",
             "? Confirma que el receptor anterior esté detenido. Al cambiar el bot o propietario, o al migrar, se omiten los mensajes anteriores a la activación. Aviso de actividad: ")
      + payload.heartbeat + text(" minutes (0 = off).", " minutos (0 = apagado).")
    : text("Disable Telegram on this computer? Your saved credentials and preferences are kept.",
           "¿Desactivar Telegram en este equipo? Se conservan tus credenciales y preferencias guardadas.");
  if (!await modal(text("Confirm Telegram settings", "Confirma los ajustes de Telegram"), message, text("Save", "Guardar"))) return;
  await telegramAction(async () => {
    const saved = await engine("telegram_save", payload);
    $("telegram-token").value = "";
    renderTelegramStatus(saved);
    $("telegram-feedback").textContent = text("Settings saved. ", "Ajustes guardados. ") + (saved.running
      ? text("Your bot is ready for /new.", "Tu bot está listo para /new.")
      : text("Telegram is paused on this computer.", "Telegram está en pausa en este equipo."));
  });
});
document.addEventListener("keydown", event => {
  if (!document.querySelector("dialog[open]") && (event.metaKey || event.ctrlKey) && event.key === "Enter" && !event.isComposing && !state.busy) {
    event.preventDefault();
    if (state.page === "compose") delivery();
    else if (state.page === "delivery") bake();
  }
});
if (window.__TAURI__?.event) {
  window.__TAURI__.event.listen("tauri://drag-drop", event => {
    if (state.busy) return;
    const combined=[...new Set([...state.media,...event.payload.paths])];
    if (combined.length > 10) {notice(text("Choose up to ten files.","Elige hasta diez archivos."));return;}
    state.media = combined;
    invalidate();
    renderMedia();
  });
}
function renderYouTubeRoute() {
  const info=state.mediaInfo;
  let message=text("YouTube classifies the upload by its dimensions and duration.","YouTube clasifica el archivo según sus dimensiones y duración.");
  if(info?.video){
    const vertical=info.height>=info.width;const mode=$("youtube-mode").value;
    message=mode==="auto" ? (vertical ? text("Shorts · vertical or square. A separate 2:59 copy is made if needed.","Shorts · vertical o cuadrado. Se crea una copia de 2:59 si hace falta.") : text("Regular video · horizontal, full duration.","Video normal · horizontal, duración completa.")) :
      mode==="regular" && vertical && info.duration<=180 ? text("YouTube will classify this file as a Short. Choose a horizontal version for a regular video.","YouTube clasificará este archivo como Short. Elige una versión horizontal para un video normal.") :
      mode==="shorts" && !vertical ? text("Shorts need a vertical or square version; this horizontal file will not be cropped automatically.","Shorts necesita una versión vertical o cuadrada; este archivo horizontal no se recorta automáticamente.") : message;
  }
  $("youtube-route-hint").textContent=message;
}
window.PostForgeMedia.configure({onCover:selectionFeedback,onInfo:info=>{state.mediaInfo=info;renderYouTubeRoute();},onFrame:second=>{
  state.cover=null;$("cover-second").value=String(second);invalidate();renderMedia();
}});
localize();
showPage("home");
loadOptions();
setInterval(() => { if (!state.busy && state.page === "home" && document.visibilityState === "visible" && document.hasFocus()) refreshDashboard(); }, 30000);
window.addEventListener("focus", () => { if (state.page === "home") refreshDashboard(); });
engine("telegram_resume").catch(() => {
  $("telegram-open").textContent = text("Telegram · paused", "Telegram · en pausa");
});
// Docker can finish starting after the app does, and an agent can end: bring them back unattended.
setInterval(() => { if (!state.serviceBusy && !state.networkBusy && !state.updateInstalling) engine("telegram_resume").catch(() => {}); }, 5*60*1000);

// Native tray mirrors the same window workflows, without creating a second app.
function activityCount() {
  return Number(!!state.busy)+Number(!!state.serviceBusy)+Number(!!state.networkBusy)+Number(!!state.updateInstalling)+Number(!!(state.backupBusy || state.backupJob))+(state.dashboard?.status_items || []).filter(item=>item.status==="sending").length;
}
// A header pill with a spinner whenever anything runs, including work started from dialogs.
function updateActivity() {
  const count=activityCount(),pill=$("activity");
  if(!pill)return;
  pill.hidden=count===0;
  $("activity-text").textContent=count>1?count+text(" tasks running"," tareas en curso"):text("Working…","Trabajando…");
}
function updateTray() {
  updateActivity();
  invoke("tray_state", { language:state.language, drafts:state.dashboard?.drafts || 0,
    queued:state.dashboard?.queue || 0, busy:activityCount(), update:!!state.updateAvailable }).catch(() => {});
}
function renderRequirements(result) {
  $("requirements-list").replaceChildren();
  for(const item of result.items) {
    const row=document.createElement("p");
    const status=item.ready ? "✓ " : item.stopped ? text("Start Docker · ","Inicia Docker · ") : item.optional ? text("Optional · ","Opcional · ") : text("Missing · ","Falta · ");
    const label=document.createElement("strong");label.textContent=status+(item.builtin?text("Backup encryption · built into PostForge","Cifrado de respaldos · incluido en PostForge"):item.name);
    row.append(label);
    if(!item.builtin){
      const link=document.createElement("a");link.textContent=text(" Official download / instructions"," Descarga oficial / instrucciones");link.href=item.url;link.target="_blank";link.rel="noreferrer noopener";link.onclick=event=>{event.preventDefault();invoke("open_requirement",{key:item.key}).catch(error=>{$("requirements-feedback").textContent=friendlyError(error);});};
      row.append(link);
    }
    $("requirements-list").append(row);
  }
  const services=result.services;
  $("requirements-services-note").textContent=!services ? text("Start Docker to download the versions this release supports.","Inicia Docker para descargar las versiones que admite esta versión.")
    : services.downloaded===services.total ? text("✓ All "+services.total+" downloaded · download again to get their newest builds","✓ Las "+services.total+" están descargadas · descarga otra vez para obtener sus compilaciones más recientes")
    : text(services.downloaded+" of "+services.total+" downloaded · get them before the first start",services.downloaded+" de "+services.total+" descargadas · obtenlas antes del primer inicio");
  $("requirements-prepare").disabled=!services || !!state.preparing;
  $("requirements-restore").disabled=!result.ready_for_inspection;
}
async function requirementsOpen(automatic=false) {
  try {
    if(!automatic) {openDialog("requirements-dialog");$("requirements-feedback").textContent=text("Checking installed tools…","Revisando las herramientas instaladas…");}
    const result=await engine("requirements");
    if(automatic && (result.configured || document.querySelector("dialog[open]"))) return;
    if(automatic) openDialog("requirements-dialog");
    renderRequirements(result);
    $("requirements-feedback").textContent=result.ready_for_restore ? text("Ready to inspect and restore your backup.","Listo para revisar y restaurar tu respaldo.") : result.ready_for_inspection ? text("You can inspect a backup. Complete the requirements below before restoring.","Puedes revisar un respaldo. Completa los requisitos de abajo antes de restaurar.") : text("Complete the setup below before opening a backup.","Completa la instalación de abajo antes de abrir un respaldo.");
    if(result.runtime_error) $("requirements-feedback").textContent=friendlyError(result.runtime_error);
  } catch(error) {if(!automatic) $("requirements-feedback").textContent=friendlyError(error);else notice(friendlyError(error),"error");}
}
// Downloads the image versions this release supports (scripts/prepare_services.py); starts nothing.
async function requirementsPrepare() {
  state.preparing=true;$("requirements-prepare").disabled=true;$("requirements-progress").hidden=false;$("requirements-progress").value=0;
  $("requirements-feedback").textContent=text("Downloading the supported versions…","Descargando las versiones compatibles…");
  let polling=false,failure="",result=null;
  const timer=setInterval(async()=>{if(polling)return;polling=true;try{const step=await engine("services_progress");if(step.running && step.action==="prepare"){$("requirements-progress").value=step.percent||0;$("requirements-feedback").textContent=friendlyError(step.stage||"");}}catch{}finally{polling=false;}},1500);
  try{
    await work(text("Downloading the supported versions","Descargando las versiones compatibles"),async()=>{try{result=await engine("services_prepare");}catch(error){failure=friendlyError(error);throw error;}});
  }finally{
    clearInterval(timer);state.preparing=false;$("requirements-progress").hidden=true;
  }
  try{renderRequirements(await engine("requirements"));}catch{}
  $("requirements-feedback").textContent=failure || (result ? text("Ready: all "+result.images.length+" supported versions are downloaded.","Listo: las "+result.images.length+" versiones compatibles están descargadas.")
    : text("Another task is running. Try again when it finishes.","Hay otra tarea en curso. Inténtalo de nuevo cuando termine."));
}
bind("requirements-open",()=>fromSettings(()=>requirementsOpen()));bind("requirements-retry",()=>requirementsOpen());
bind("requirements-close",()=>$("requirements-dialog").close());bind("requirements-prepare",requirementsPrepare);
bind("requirements-restore",async()=>{$("requirements-dialog").close();await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));backupOpen("inspect");});
requirementsOpen(true);
let updateCheckTask=null,updateDialogRequest=0;
async function updateResult(components) {
  if(updateCheckTask) {
    const active=updateCheckTask;
    if(!components || active.components) return active.promise;
    try {await active.promise;} catch(_) {}
    return updateResult(components);
  }
  const task={components};updateCheckTask=task;state.updateChecking=true;updateTray();
  task.promise=Promise.resolve().then(()=>engine("updates",{components})).finally(()=>{
    if(updateCheckTask===task){updateCheckTask=null;state.updateChecking=false;updateTray();}
  });
  return task.promise;
}
async function checkUpdates(manual=false) {
  const request=manual ? ++updateDialogRequest : 0;
  if(manual) {
    openDialog("updates-dialog");$("updates-feedback").textContent=text("Checking the app and services…","Buscando actualizaciones de la app y los servicios…");
    $("updates-progress").hidden=false;$("updates-install").hidden=true;$("updates-services").hidden=true;$("updates-releases").hidden=true;$("updates-retry").disabled=true;
  }
  try {
    const result=await updateResult(manual);
    state.updateAvailable=result.available || !!(result.services?.updates_available || result.services?.evolution?.update_available);
    $("updates-open").textContent=state.updateAvailable ? text("Updates Available","Actualizaciones disponibles") : text("Check for Updates","Buscar actualizaciones");
    if(manual && request===updateDialogRequest && $("updates-dialog").open) {
      $("updates-feedback").textContent=text("Desktop installed: ","App instalada: ")+result.installed+"\n"+
        (!result.checked ? text("The check could not finish. Try again.","La consulta no pudo completarse. Vuelve a intentar.") : result.available ? text("Available: ","Disponible: ")+result.latest : text("Your desktop app is up to date.","Tu app está actualizada."))+
        (result.services ? "\n"+text("Services: ","Servicios: ")+((result.services.updates_available || result.services.evolution?.update_available) ? text("updates available.","hay actualizaciones disponibles.") : result.services.check_complete ? text("current.","actualizados.") : text("some checks could not finish.","algunas consultas no pudieron completarse.")) : "");
      const services=result.services;
      const serviceUpdate=!!(services?.updates_available || services?.evolution?.update_available);
      $("updates-services").hidden=!services;$("updates-releases").hidden=!serviceUpdate;
      if(services){
        let message=text("Service images are pinned to the versions tested with PostForge. Upstream releases are not installed automatically.","Las imágenes de los servicios están fijadas en versiones probadas con PostForge. Las versiones nuevas de los proveedores no se instalan automáticamente.");
        const evolution=services.evolution;
        if(evolution)message+="\nEvolution: "+evolution.installed+(evolution.update_available?" → "+evolution.latest:text(" (current)"," (actual)"))
          +"\n"+text("Settings → WhatsApp engine chooses between the tested build with PostForge's fixes (no account) and Evolution's latest stable release (untested; from 2.4 on it needs a free Evolution account).",
            "Ajustes → Motor de WhatsApp elige entre la versión probada con las correcciones de PostForge (sin cuenta) y la última versión estable de Evolution (sin probar; desde 2.4 necesita una cuenta gratuita de Evolution).");
        if(serviceUpdate)message+="\n"+text("Review a compatible PostForge release before changing service versions.","Revisa una versión compatible de PostForge antes de cambiar las versiones de los servicios.");
        $("updates-services").textContent=message;
      }
      $("updates-install").hidden=!result.available;
    }
  } catch(error) {
    if(manual && request===updateDialogRequest && $("updates-dialog").open) $("updates-feedback").textContent=friendlyError(error);
  } finally {
    if(manual && request===updateDialogRequest){$("updates-progress").hidden=true;$("updates-retry").disabled=false;}
    updateTray();
  }
}
async function installAvailableUpdate() {
  if(state.updateInstalling)return;
  if(state.backupBusy || state.backupJob){$("updates-feedback").textContent=text("Finish backup or migration before installing an update. Resume its progress in Backup & Move.","Termina el respaldo o la migración antes de instalar una actualización. Retoma su progreso en Respaldo y traslado.");return;}
  state.updateInstalling=true;globalThis.updateTray?.();$("updates-feedback").classList?.add("working");$("updates-install").disabled=true;$("updates-retry").disabled=true;$("updates-progress").hidden=false;
  $("updates-feedback").textContent=text("Downloading and verifying. PostForge will restart and refresh its services. Wait until publishing has finished before updating.","Descargando y verificando. PostForge se reiniciará y actualizará sus servicios. Espera a que termine cualquier publicación antes de actualizar.");
  try {await invoke("install_update");}
  catch(error){$("updates-feedback").textContent=friendlyError(error);}
  finally {state.updateInstalling=false;globalThis.updateTray?.();$("updates-feedback").classList?.remove("working");$("updates-install").disabled=false;$("updates-retry").disabled=false;$("updates-progress").hidden=true;}
}
bind("updates-releases",()=>invoke("open_releases"));
bind("updates-retry",()=>checkUpdates(true));bind("updates-install",installAvailableUpdate);
bind("updates-close",()=>{$("updates-dialog").close();++updateDialogRequest;});
$("updates-dialog").addEventListener("cancel",()=>{++updateDialogRequest;});
// Let WebKit finish removing the old modal from the top layer before opening
// another. Otherwise the new dialog can remain absent from the accessibility tree.
async function fromSettings(action) {
  if ($("app-settings").open) {
    $("app-settings").close();
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  }
  return action();
}
function backupSetMode(mode) {
  if (state.backupBusy || state.backupJob) return;
  $("backup-mode").value=mode;
  backupClearInspection();state.backupPath=null;
  ["backup-path","backup-stage","backup-result","backup-password","backup-confirm"].forEach(id=>{$(id).textContent="";if("value" in $(id)) $(id).value="";});
  $("backup-stage").dataset.error="false";$("backup-progress").hidden=true;$("backup-progress").value=0;
  const exporting=mode==="export";
  $("backup-confirm-row").hidden=!exporting;$("backup-move-row").hidden=!exporting;$("backup-move").checked=false;
  $("backup-pick").textContent=exporting ? text("Choose destination folder","Elegir carpeta de destino") : text("Choose backup file","Elegir archivo de respaldo");
  $("backup-start").textContent=exporting ? text("Create backup","Crear respaldo") : text("Inspect backup","Revisar respaldo");
  $("backup-instructions").textContent=exporting ? text("Choose a folder. The encrypted file includes all retained media, so videos can make it large.","Elige una carpeta. El archivo cifrado incluye todos los archivos conservados; los videos pueden hacerlo grande.") : text("Choose your .pfbackup file and enter its passphrase. Inspecting it does not replace data or stop services. Restore on the destination computer after inspection.","Elige tu archivo .pfbackup e ingresa su contraseña. Revisarlo no reemplaza datos ni detiene servicios. Restáuralo en el equipo de destino después de la revisión.");
  for (const name of ["export","inspect"]) $("backup-"+name+"-mode").setAttribute("aria-pressed",String(name===mode));
}
async function backupOpen(mode) {
  if (!state.backupBusy && !state.backupJob && (mode || !$("backup-instructions").textContent)) backupSetMode(mode || "export");
  openDialog("backup-dialog");
  if(state.backupBusy)return;
  if(!state.backupJob){
    try{const recent=await engine("backup_recent");if(recent.task)state.backupJob=recent.task;}
    catch(error){$("backup-stage").textContent=text("Could not check existing tasks. Check local services before starting another backup.","No se pudieron revisar las tareas existentes. Revisa los servicios locales antes de iniciar otro respaldo.");}
  }
  if(state.backupJob){
    const job=state.backupJob;state.backupPath=job.location || state.backupPath;
    const exporting=job.action==="export";$("backup-mode").value=exporting?"export":"inspect";
    $("backup-confirm-row").hidden=!exporting;$("backup-move-row").hidden=!exporting;
    $("backup-export-mode").setAttribute("aria-pressed",String(exporting));$("backup-inspect-mode").setAttribute("aria-pressed",String(!exporting));
    $("backup-path").textContent=state.backupPath || "";
    $("backup-stage").textContent=text("An operation is already running. Resume progress; do not start another one.","Ya hay una operación en curso. Retoma su progreso; no inicies otra.");
  }
  backupControls();updateTray();
}
function backupControls(){
  const locked=!!(state.backupBusy || state.backupJob);
  document.querySelectorAll("#backup-dialog input,#backup-dialog select,#backup-pick,#backup-start,#backup-restore,#backup-export-mode,#backup-inspect-mode").forEach(node=>node.disabled=locked);
  $("backup-resume").hidden=!state.backupJob || !!state.backupBusy;
  $("backup-resume").disabled=!!state.backupBusy;
}
function backupWhatsAppNote(data){
  const count=number=>number.toLocaleString(state.language==="es"?"es-EC":"en");
  if(data.whatsapp_session_restored)return "\n"+text("WhatsApp: the linked session arrived. It connects without a QR when services start.","WhatsApp: llegó la sesión vinculada. Se conecta sin QR al iniciar los servicios.");
  if(data.whatsapp_session)return "\n"+text("WhatsApp: the session could not be restored. Link the phone by QR.","WhatsApp: no se pudo restaurar la sesión. Vincula el teléfono con QR.");
  if(data.whatsapp_contacts_restored)return "\n"+text("WhatsApp: ","WhatsApp: ")+count(data.whatsapp_contacts_restored)+text(" Status contacts restored for the linked phone."," contactos de Estado restaurados para el teléfono vinculado.");
  if(data.whatsapp_contacts)return "\n"+text("WhatsApp: link the same phone to bring back its ","WhatsApp: vincula el mismo teléfono para recuperar sus ")+count(data.whatsapp_contacts)+text(" Status contacts."," contactos de Estado.");
  return "";
}
// What a move changes about pending work, so nothing goes out twice or gets forgotten.
function backupPendingNote(data){
  const lines=[];
  if(data.posts_scheduled)lines.push(data.posts_scheduled+text(" scheduled posts continue here once services start. They can go out up to an hour late; set the time again in Postiz if it must be exact."," publicaciones programadas continúan aquí cuando inicies los servicios. Pueden salir hasta una hora tarde; vuelve a fijar la hora en Postiz si debe ser exacta."));
  if(data.posts_held)lines.push(data.posts_held+text(" posts whose time already passed are drafts now, so they can't publish twice. Check whether the old computer sent them."," publicaciones cuya hora ya pasó ahora son borradores, para que no salgan dos veces. Revisa si el computador anterior las envió."));
  if(data.statuses_waiting)lines.push(data.statuses_waiting+text(" WhatsApp Statuses wait for your approval on the Dashboard."," Estados de WhatsApp esperan tu aprobación en Inicio."));
  return lines.length?"\n"+lines.join("\n"):"";
}
function backupComplete(action,data){
  if(action==="inspect"){
    if(data.file)state.backupPath=data.file;
    state.backupInspection=data;
    $("backup-result").textContent=text("Verified backup","Respaldo verificado")+"\n"+data.rows+text(" database rows · "," registros · ")+data.media_files+text(" media files"," archivos")+"\n"+text("Gateway: ","Acceso seguro: ")+(data.gateway?"✓":"—")+text(" · Telegram: "," · Telegram: ")+(data.telegram?"✓":"—")+"\n"+
      (data.whatsapp_session?text("WhatsApp: the linked session moves here, no QR needed","WhatsApp: la sesión vinculada se traslada aquí, sin QR"):data.whatsapp_contacts?text("WhatsApp: ","WhatsApp: ")+data.whatsapp_contacts.toLocaleString(state.language==="es"?"es-EC":"en")+text(" Status contacts · they return when you link the same phone"," contactos de Estado · vuelven al vincular el mismo teléfono"):text("WhatsApp: link the phone by QR after restoring","WhatsApp: vincula el teléfono con QR después de restaurar"));
    ["backup-restore","backup-replace-row","backup-old-host-row"].forEach(id=>$(id).hidden=false);
    $("backup-old-host").checked=false;$("backup-replace").checked=false;
    $("backup-stage").textContent=text("Enter the passphrase again when ready to restore.","Ingresa otra vez la contraseña cuando vayas a restaurarlo.");
  }else if(action==="export"){
    $("backup-result").textContent=text("Verified encrypted backup saved:\n","Respaldo cifrado y verificado guardado:\n")+data.file+"\nSHA-256: "+data.sha256+(data.whatsapp_moved?"\n"+text("WhatsApp travels in this file and no longer runs on this computer. If you cancel the move, open WhatsApp here and choose “Use WhatsApp here again”.","WhatsApp viaja en este archivo y ya no funciona en este computador. Si cancelas el traslado, abre WhatsApp aquí y elige “Volver a usar WhatsApp aquí”."):"");
    $("backup-stage").textContent=text("Complete","Completado");
  }else{
    backupClearInspection();$("backup-result").textContent=text("Restored. Services remain stopped. Before starting: verify the public URL, gateway login, channels and schedules. Check WhatsApp linking. Enable Telegram only after the previous host is stopped.","Restaurado. Los servicios siguen detenidos. Antes de iniciarlos, verifica la URL pública, el acceso seguro, los canales y los horarios. Revisa la vinculación de WhatsApp. Activa Telegram solo cuando el equipo anterior esté detenido.")+backupWhatsAppNote(data)+backupPendingNote(data)+(data.rollback?"\n"+text("Rollback backup: ","Respaldo de recuperación: ")+data.rollback:"");
  }
}
async function backupObserve(){
  const job=state.backupJob;if(!job || state.backupBusy)return;
  state.backupBusy=true;backupControls();updateTray();$("backup-stage").classList?.add("working");$("backup-progress").hidden=false;$("backup-stage").dataset.error="false";
  let failures=0;
  try{
    while(true){
      await new Promise(resolve=>setTimeout(resolve,1000));
      let result;
      try{result=await engine("backup_status",{id:job.id});failures=0;}
      catch(error){
        if(++failures<3){$("backup-stage").textContent=text("Reconnecting to task progress…","Retomando el progreso de la tarea…");continue;}
        throw Error(text("Progress could not be refreshed. The task may still be running. Use Resume progress; no second operation was started.","No se pudo actualizar el progreso. La tarea podría seguir en curso. Usa Retomar progreso; no se inició otra operación."));
      }
      $("backup-progress").value=result.percent || 0;$("backup-stage").textContent=result.stage?friendlyError(result.stage):"";
      if(result.state==="running")continue;
      state.backupJob=null;
      if(result.state!=="done")throw Error(result.error || text("The task did not finish.","La tarea no terminó."));
      backupComplete(job.action,result.result);break;
    }
  }catch(error){$("backup-progress").hidden=true;$("backup-stage").dataset.error="true";$("backup-stage").textContent=friendlyError(error);}
  finally{state.backupBusy=false;backupControls();updateTray();$("backup-stage").classList?.remove("working");}
}
function backupClearInspection() {
  state.backupInspection=null;
  ["backup-restore","backup-replace-row","backup-old-host-row"].forEach(id=>$(id).hidden=true);
  $("backup-old-host").checked=false;$("backup-replace").checked=false;
}
function backupClose() {
  $("backup-password").value="";$("backup-confirm").value="";backupClearInspection();$("backup-dialog").close();
}
async function backupRun(action) {
  if(state.backupBusy)return;
  if(state.backupJob){$("backup-stage").textContent=text("Resume the existing task before starting another.","Retoma la tarea existente antes de iniciar otra.");backupControls();return;}
  const password=$("backup-password").value;
  if(!state.backupPath || password.length<12){$("backup-stage").textContent=text("Choose a location and a passphrase of at least 12 characters.","Elige una ubicación y una contraseña de al menos 12 caracteres.");return;}
  if(action==="export" && password!==$("backup-confirm").value){$("backup-stage").textContent=text("Passphrases do not match.","Las contraseñas no coinciden.");return;}
  const payload={action,password};if(action==="export"){payload.folder=state.backupPath;if($("backup-move").checked)payload.move_whatsapp=true;}else payload.file=state.backupPath;
  if(action==="restore"){
    if(!state.backupInspection || !$("backup-old-host").checked){$("backup-stage").textContent=text("Confirm that the previous host is stopped.","Confirma que el equipo anterior esté detenido.");return;}
    if(!await modal(text("Restore local data?","¿Restaurar los datos locales?"),text("Local publishing services will stop. Verify restored channels before starting them again. Telegram stays paused.","Los servicios locales de publicación se detendrán. Verifica los canales restaurados antes de iniciarlos otra vez. Telegram queda en pausa."),text("Restore","Restaurar")))return;
    Object.assign(payload,{confirmed:true,fingerprint:state.backupInspection.fingerprint,replace:$("backup-replace").checked});
  }
  if(payload.move_whatsapp && !await modal(text("Move WhatsApp to another computer?","¿Trasladar WhatsApp a otro computador?"),text("WhatsApp disconnects here once the backup is ready, and connects on the other computer after you restore it there. The phone stays linked.","WhatsApp se desconecta aquí cuando el respaldo esté listo y se conecta en el otro computador después de restaurarlo. El teléfono sigue vinculado."),text("Create and move","Crear y trasladar")))return;
  state.backupBusy=true;backupControls();updateTray();$("backup-stage").classList?.add("working");$("backup-stage").dataset.error="false";$("backup-stage").textContent=text("Starting…","Iniciando…");$("backup-result").textContent="";$("backup-progress").hidden=false;$("backup-progress").value=0;
  try{
    const job=await engine("backup_start",payload);state.backupJob={id:job.id,action,location:state.backupPath};
    $("backup-password").value="";$("backup-confirm").value="";
  }catch(error){$("backup-progress").hidden=true;$("backup-stage").dataset.error="true";$("backup-stage").textContent=friendlyError(error);}
  finally{state.backupBusy=false;backupControls();updateTray();$("backup-stage").classList?.remove("working");}
  if(state.backupJob)await backupObserve();
}
bind("backup-resume",backupObserve);
bind("backup-open",()=>fromSettings(()=>backupOpen("export")));
bind("backup-import-open",()=>fromSettings(()=>backupOpen("inspect")));
bind("backup-export-mode",()=>backupSetMode("export"));
bind("backup-inspect-mode",()=>backupSetMode("inspect"));
bind("updates-open",()=>fromSettings(()=>checkUpdates(true)));
bind("backup-close",backupClose);
$("backup-dialog").addEventListener("cancel",()=>{$("backup-password").value="";$("backup-confirm").value="";backupClearInspection();});
bind("backup-pick",async()=>{
  try {
    const path=await invoke("backup_location",{restore:$("backup-mode").value!=="export"});
    if(path){state.backupPath=path;$("backup-path").textContent=path;backupClearInspection();$("backup-result").textContent="";$("backup-progress").hidden=true;$("backup-stage").dataset.error="false";$("backup-stage").textContent=text("File selected. Enter the passphrase and continue.","Archivo seleccionado. Ingresa la contraseña y continúa.");$("backup-password").focus();}
  } catch(error) {$("backup-stage").dataset.error="true";$("backup-stage").textContent=friendlyError(error);}
});
for (const id of ["backup-password","backup-confirm"]) $(id).addEventListener("keydown",event=>{
  if(event.key!=="Enter" || event.isComposing || state.backupBusy) return;
  event.preventDefault();
  if($("backup-mode").value==="export" && id==="backup-password") $("backup-confirm").focus();
  else backupRun($("backup-mode").value);
});
bind("backup-start",()=>backupRun($("backup-mode").value));
bind("backup-restore",()=>backupRun("restore"));
if (window.__TAURI__?.event) {
  window.__TAURI__.event.listen("postforge-tray-action",async event=>{
    if (document.querySelector("dialog[open]") || state.busy || state.networkBusy) return;
    try {
      const action=event.payload;
      if(action==="home") showPage("home");
      else if(action==="new") $("start-post").click();
      else if(action==="calendar") await openVerifiedPostiz();
      else if(action==="wa-review") {showPage("home");await refreshDashboard(true);$("status-card").open=true;$("status-card").scrollIntoView({block:"nearest"});}
      else if(action==="whatsapp") await whatsappSettings();
      else if(action==="telegram") await telegramSettings();
      else if(action==="backup") backupOpen();
      else if(action==="updates") await checkUpdates(true);
      else if(action==="network") await networkOpen();
      else if(action==="connections") await connectionsOpen();
      else if(action==="services") await servicesOpen();
      else if(action==="preferences") await preferencesOpen();
      else if(action==="settings") openDialog("app-settings");
      else if(action==="help") await help();
      else if(action==="about") await showAbout();
    } catch(error) {notice(friendlyError(error),"error");}
  });
  window.__TAURI__.event.listen("postforge-tray-refresh",updateTray);
}
checkUpdates();
setInterval(()=>checkUpdates(),6*60*60*1000);

let receiptPage=0,receiptRequest=0;
async function loadReceipts(){
  const request=++receiptRequest;
  $("receipt-rows").textContent=text("Loading receipts","Cargando recibos");
  $("receipt-prev").disabled=true;$("receipt-next").disabled=true;
  try{
    const result=await engine("whatsapp_receipts",{page:receiptPage,period:$("receipt-period").value,kind:$("receipt-kind").value});
    if(request!==receiptRequest || $("wa-receipt-history").hidden)return;
    $("receipt-rows").replaceChildren();
    for(const item of result.items){
      const row=document.createElement("article");row.className="receipt-row";
      const date=document.createElement("strong");date.textContent=new Date(Number(item.at)*1000).toLocaleString(state.language==="es"?"es-EC":"en");
      const caption=document.createElement("p");caption.textContent=item.text || (item.kind==="videoMessage"?"Video":item.kind==="imageMessage"?text("Image","Imagen"):text("Text","Texto"));
      const counters=document.createElement("small");counters.textContent=text("Received: ","Recibido: ")+(item.received ?? "—")+" · "+text("Viewed: ","Visto: ")+(item.viewed ?? "—");
      row.append(date,caption,counters);$("receipt-rows").append(row);
    }
    if(!result.items.length)$("receipt-rows").textContent=text("No receipts match these filters.","No hay recibos con estos filtros.");
    $("receipt-page").textContent=text("Page ","Página ")+(receiptPage+1);
    $("receipt-prev").disabled=receiptPage===0;$("receipt-next").disabled=!result.has_more;
  }catch(error){if(request===receiptRequest)$("receipt-rows").textContent=friendlyError(error);}
}
bind("wa-receipts",()=>{
  const open=$("wa-receipt-history").hidden;$("wa-receipt-history").hidden=!open;
  $("wa-receipts").setAttribute("aria-expanded",String(open));
  $("wa-receipts").textContent=open?text("Hide delivery receipts","Ocultar recibos de entrega"):text("View delivery receipts","Ver recibos de entrega");
  if(open)return loadReceipts();receiptRequest++;
});
bind("receipt-prev",()=>{receiptPage=Math.max(0,receiptPage-1);return loadReceipts();});
bind("receipt-next",()=>{receiptPage++;return loadReceipts();});
for(const id of ["receipt-period","receipt-kind"])$(id).onchange=()=>{receiptPage=0;loadReceipts();};
async function readAudience(){
  try{
    const settings=await engine("whatsapp_audience");$("wa-audience").value=settings.audience;$("wa-recipients").value=settings.recipients;
    $("wa-recipient-field").hidden=settings.audience!=="test";$("wa-audience-result").textContent="";
  }catch(error){$("wa-audience-result").textContent=friendlyError(error);}
}
$("wa-audience").onchange=()=>{$("wa-recipient-field").hidden=$("wa-audience").value!=="test";};
bind("wa-audience-save",async()=>{
  const audience=$("wa-audience").value,recipients=$("wa-recipients").value;
  if(!await modal(text("Apply this audience to new Status plans?","¿Aplicar esta audiencia a los planes nuevos de Estados?"),text("Already queued plans keep their previous audience.","Los planes que ya están en cola conservan su audiencia anterior."),text("Save audience","Guardar audiencia")))return;
  try{await engine("whatsapp_audience_save",{audience,recipients});$("wa-audience-result").textContent=text("Audience saved for new plans.","Audiencia guardada para los planes nuevos.");}
  catch(error){$("wa-audience-result").textContent=friendlyError(error);}
});
async function showConnections(renew=false){
  if(state.connectionsPending)return;state.connectionsPending=true;
  $("connections-refresh").disabled=true;
  $("connection-rows").textContent=renew?text("Checking connections and renewing expired access tokens","Revisando conexiones y renovando tokens de acceso vencidos"):text("Checking connections","Revisando conexiones");
  try{
    const result=await engine("connections",{renew});$("connection-rows").replaceChildren();
    const names={facebook:"Facebook",instagram:"Instagram","instagram-standalone":"Instagram Standalone",threads:"Threads",youtube:"YouTube",tiktok:"TikTok"};
    for(const item of result.items){
      const row=document.createElement("article");row.className="connection-row";
      const label=document.createElement("strong");label.textContent=(names[item.network] || item.network)+" · "+item.name;
      const stateLabel=document.createElement("span");stateLabel.className=item.state==="connected"?"connection-ok":item.state==="renewal"?"connection-renewal":"connection-attention";
      stateLabel.textContent=item.state==="connected"?text("✓ Connected","✓ Conectado"):item.state==="reconnect"?text("Reconnect required","Debes volver a conectar"):item.state==="renewal"?text("↻ Automatic renewal available","↻ Renovación automática disponible"):text("Paused","En pausa");
      row.append(label,stateLabel);
      if(item.state==="renewal"){const hint=document.createElement("small");hint.textContent=text("This is normal between uses: the temporary access token expired. Postiz can request a fresh one with the saved refresh credential. Use Check & renew to verify now; reconnect only if renewal fails.","Es normal entre usos: venció el token de acceso temporal. Postiz puede solicitar otro con la credencial de renovación guardada. Usa Revisar y renovar para comprobarlo ahora; reconecta solo si falla.");row.append(hint);}
      if(item.expires){const expiry=document.createElement("small");expiry.textContent=(item.state==="renewal"?text("Last access token expired: ","El último token de acceso venció: "):item.can_renew?text("Access token renews automatically · current validity: ","El token de acceso se renueva automáticamente · vigencia actual: "):text("Credential valid until: ","Credencial vigente hasta: "))+new Date(/(Z|[+-]\d{2}:\d{2})$/.test(item.expires)?item.expires:item.expires+'Z').toLocaleString(state.language==="es"?"es-EC":"en");row.append(expiry);}
      const action=window.PostForgeNetworkGuidance.account(item);
      if(Number.isFinite(item.days_left)){
        stateLabel.className="connection-attention";
        stateLabel.textContent=item.days_left<1?text("Expires today","Vence hoy"):text("Expires in "+item.days_left+(item.days_left===1?" day":" days"),"Vence en "+item.days_left+(item.days_left===1?" día":" días"));
      }
      if(action==="reconnect" || action==="extend" || action==="manage"){
        const button=document.createElement("button");button.type="button";button.dataset.reconnect=item.id || "";
        button.textContent=action==="manage"?text("Manage in Postiz","Administrar en Postiz"):text("Reconnect "+(names[item.network] || item.network),"Reconectar "+(names[item.network] || item.network));
        if(action==="reconnect" || Number.isFinite(item.days_left))button.classList.add("primary");
        button.onclick=()=>action==="manage"?openVerifiedPostiz():item.direct_login?reconnectDirect(item,button):reconnectAccount(item.network);row.append(button);
      }
      $("connection-rows").append(row);
    }
    const good=result.items.filter(item=>item.state==="connected").length;
    const renewal=result.items.filter(item=>item.state==="renewal").length;
    const attention=result.items.length-good-renewal,expiring=result.items.filter(item=>Number.isFinite(item.days_left)).length;
    $("connection-summary").dataset.state=attention || expiring?"attention":"ready";
    $("connection-summary").textContent=attention?text("Only the accounts marked below need attention. A temporary link change does not sign every social account out.","Solo las cuentas señaladas abajo requieren atención. Un cambio de enlace temporal no cierra las sesiones de todas tus redes."):expiring?text("A connection expires soon. Reconnect it now to restart its 60 days; scheduled posts stay as they are.","Una conexión vence pronto. Reconéctala ahora para reiniciar sus 60 días; las publicaciones programadas no cambian."):result.items.length?text("No account is currently marked for reconnection. Temporary tokens can renew on use; use Check & renew to verify now.","Ninguna cuenta está marcada para reconectar. Los tokens temporales pueden renovarse al usarlos; usa Revisar y renovar para comprobar ahora."):text("No channels found. Open Postiz to add your social accounts.","No se encontraron canales. Abre Postiz para añadir tus cuentas de redes.");
    $("connections-open").textContent=attention || expiring?text("Connections · needs attention","Conexiones · requiere atención"):renewal?text("Connections · refresh on use","Conexiones · renovación al usarse"):text("Connections ","Conexiones ")+good+"/"+result.items.length;
    $("connections-open").classList.toggle("ready",good===result.items.length && good>0);
    $("connection-checked").textContent=text("Checked: ","Revisado: ")+new Date(result.checked_at).toLocaleTimeString(state.language==="es"?"es-EC":"en")+(result.checks_incomplete?text(" · Some renewal checks could not finish. Check local services and try again."," · Algunas comprobaciones no terminaron. Revisa los servicios locales y vuelve a intentar."):"");
  }catch(error){$("connection-rows").textContent=friendlyError(error);}
  finally{state.connectionsPending=false;$("connections-refresh").disabled=false;}
}
// Opens the network's sign-in for this account and watches until Postiz records the new connection.
const RECONNECT_WAIT=15*60*1000,RECONNECT_POLL=5000;
async function reconnectDirect(item,button){
  if(state.reconnecting)return;
  const name=button.textContent.replace(/^\S+\s/,""),note=$("connection-reconnect"),run=state.reconnecting={};
  document.querySelectorAll("[data-reconnect]").forEach(other=>{other.disabled=true;});
  const finish=()=>{if(state.reconnecting===run)state.reconnecting=null;document.querySelectorAll("[data-reconnect]").forEach(other=>{other.disabled=false;});$("connection-reconnect-cancel").hidden=true;$("connection-reconnect-help").hidden=true;};
  $("connection-reconnect-cancel").onclick=()=>{finish();note.textContent="";};
  $("connection-reconnect-help").onclick=()=>{finish();note.textContent="";reconnectAccount(item.network);};
  note.textContent=text("Preparing the "+name+" sign-in…","Preparando el inicio de sesión de "+name+"…");
  try{await invoke("open_reconnect",{id:item.id});}
  catch(error){if(state.reconnecting===run){finish();note.textContent=friendlyError(error);}return;}
  if(state.reconnecting!==run)return;
  note.textContent=text("Finish in your browser: sign in to "+name+", choose “"+item.name+"” and keep every permission on. This window confirms it by itself.","Termina en tu navegador: inicia sesión en "+name+", elige «"+item.name+"» y deja todos los permisos activados. Esta ventana lo confirma sola.");
  $("connection-reconnect-cancel").hidden=false;$("connection-reconnect-help").hidden=false;
  const until=Date.now()+RECONNECT_WAIT;
  while(state.reconnecting===run && Date.now()<until){
    await new Promise(resolve=>setTimeout(resolve,RECONNECT_POLL));
    if(state.reconnecting!==run)return;
    let current;try{current=(await engine("connections")).items.find(other=>other.id===item.id);}catch(_){continue;}
    if(state.reconnecting!==run)return;
    if(current && current.state==="connected" && current.updated!==item.updated && current.expires!==item.expires){
      finish();await showConnections();
      const expires=current.expires && !current.can_renew?new Date(/(Z|[+-]\d{2}:\d{2})$/.test(current.expires)?current.expires:current.expires+"Z").toLocaleDateString(state.language==="es"?"es-EC":"en"):"";
      note.textContent=text("✓ "+name+" is connected again"+(expires?" until "+expires:"")+".","✓ "+name+" está conectado otra vez"+(expires?" hasta el "+expires:"")+".");return;
    }
  }
  if(state.reconnecting===run){finish();note.textContent=text("The new sign-in has not arrived. Try again, or check the message on the browser page.","El nuevo inicio de sesión no llegó. Vuelve a intentar o revisa el mensaje en la página del navegador.");}
}
async function connectionsOpen(){openDialog("connections-dialog");await showConnections();}
bind("connections-open",connectionsOpen);
bind("connections-refresh",()=>showConnections(true));
bind("connections-close",()=>$("connections-dialog").close());

function networkFields(){
  const provider=$("network-provider").value;
  $("network-custom-fields").hidden=provider!=="cloudflare";$("network-ngrok-fields").hidden=provider!=="ngrok";
  $("network-rotate").hidden=provider!=="trycloudflare";
  $("network-hint").textContent=provider==="trycloudflare"?text("Temporary link: Cloudflare can drop or change it at any time. While services run, PostForge notices within a minute and renews it by itself, moving scheduled posts to the new address. For a permanent address, configure your own domain. No uptime guarantee.","Enlace temporal: Cloudflare puede cortarlo o cambiarlo en cualquier momento. Mientras los servicios estén activos, PostForge lo detecta en un minuto y lo renueva por sí solo, moviendo las publicaciones programadas a la dirección nueva. Para una dirección permanente, configura tu dominio. No tiene garantía de disponibilidad."):provider==="cloudflare"?text("A named tunnel keeps your domain stable. You can return to TryCloudflare without erasing these settings.","Un túnel con nombre mantiene tu dominio estable. Puedes volver a TryCloudflare sin borrar estos ajustes."):text("Uses your saved ngrok domain and credentials. The account must have bandwidth available.","Usa el dominio y las credenciales guardados de ngrok. La cuenta debe tener ancho de banda disponible.");
}
const copyFeedbackTimers=new WeakMap();
let copyNoticeTimer;
async function copyPublicLink(url,target,label){
  if(!url || state.networkBusy || state.copyPending)return;
  state.copyPending=true;
  $("network-copy-feedback").textContent=text("Checking current link","Comprobando el enlace actual");
  try{
    const current=await engine("network_status",{force:true});
    renderNetworkStatus(current);
    url=networkLinkView.resolve(url);
    await invoke("copy_public_url",{url});
    if(!target.isConnected)target=$("network-current");
    clearTimeout(copyFeedbackTimers.get(target));clearTimeout(copyNoticeTimer);
    target.classList.add("copied");
    if(label)target.textContent=text("✓ Copied","✓ Copiado");
    $("network-copy-feedback").classList.remove("copy-error");
    $("network-copy-feedback").textContent=text("✓ Link copied","✓ Enlace copiado");
    copyFeedbackTimers.set(target,setTimeout(()=>{target.classList.remove("copied");if(label)target.textContent=text("Copy link","Copiar enlace");},2000));
    copyNoticeTimer=setTimeout(()=>{$("network-copy-feedback").textContent="";},2500);
  }catch(error){target.classList.remove("copied");$("network-copy-feedback").classList.add("copy-error");$("network-copy-feedback").textContent=friendlyError(error);}
  finally{state.copyPending=false;}
}
function networkCallbacks(url){
  $("network-callbacks").replaceChildren();
  if(!url)return;
  const names={youtube:"YouTube",facebook:"Facebook",instagram:"Instagram · Facebook Login","instagram-standalone":"Instagram · Standalone",threads:"Threads",tiktok:"TikTok"};
  for(const name of Object.keys(names)){
    const row=document.createElement("div");row.className="callback-copy-row";row.dataset.network=name;row.hidden=!!state.reconnectNetwork && state.reconnectNetwork!==name;
    const label=document.createElement("strong");label.textContent=names[name];
    const value=document.createElement("button");value.type="button";value.className="copyable-url";
    const link=url+"/integrations/social/"+name;value.textContent=link;
    value.title=text("Click to copy","Haz clic para copiar");
    value.setAttribute("aria-label",text("Copy "+names[name]+" callback URL","Copiar URL de redirección de "+names[name]));
    value.onclick=()=>copyPublicLink(link,value,false);row.append(label,value);$("network-callbacks").append(row);
  }
}
bind("network-copy",()=>copyPublicLink($("network-current").value,$("network-copy"),true));
$("network-current").onclick=()=>copyPublicLink($("network-current").value,$("network-current"),false);
$("network-current").onkeydown=event=>{if(event.key==="Enter" || event.key===" "){event.preventDefault();copyPublicLink(event.currentTarget.value,event.currentTarget,false);}};

const networkLinkView=window.PostForgeNetworkLinks.create({field:$("network-current"),copy:$("network-copy"),onURL:networkCallbacks});
function renderNetworkStatus(result){
  if(!networkLinkView.update(result,{busy:!!state.networkBusy,lang:state.language,placeholder:text("Use the detected link first","Primero usa el enlace detectado")}))return false;
  state.network=result;
  if(state.selected>=0) updateVersionControls();
  $("network-detected").hidden=!result.needs_sync;
  $("network-detected").textContent=result.needs_sync?text("Detected address: ","Dirección detectada: ")+result.discovered_url:"";
  const guidance=window.PostForgeNetworkGuidance.describe(result,state.language);
  $("network-result").textContent=guidance.title;$("network-result").dataset.state=guidance.kind;
  $("network-next").textContent=guidance.detail;
  $("network-repair-actions").hidden=!guidance.sync;$("network-sync").disabled=!!state.networkBusy;
  $("network-postiz").disabled=!!state.networkBusy || !guidance.open;
  $("network-apply").textContent=text("Save access settings","Guardar ajustes de acceso");
  return true;
}
async function networkCheck(fill=false){
  $("network-result").textContent=text("Checking public access","Comprobando el acceso público");
  try{const result=await engine("network_status",{force:true});
    if(fill){$("network-provider").value=result.provider;$("network-domain").value=result.custom_domain;$("network-ngrok-domain").value=result.ngrok_domain;$("network-token").value="";networkFields();}
    return renderNetworkStatus(result)?result:state.network;
  }catch(error){renderNetworkStatus({...state.network,reachable:false,checked_at:Date.now()/1000});$("network-result").textContent=friendlyError(error);return null;}
}
async function networkOpen(){state.reconnectNetwork=null;document.querySelectorAll("#network-callbacks [data-network]").forEach(row=>{row.hidden=false;});$("network-advanced").open=false;$("network-reconnect-guide").open=false;$("network-callback-details").open=false;$("network-reconnect-target").textContent="";$("network-copy-feedback").textContent="";$("network-current").title=text("Click to copy link","Haz clic para copiar el enlace");openDialog("network-dialog");await networkCheck(true);}
async function networkApply(rotate=false,synchronize=false){
  if(state.networkBusy || (synchronize && !state.network?.needs_sync))return;
  const provider=synchronize?state.network.provider:$("network-provider").value;
  const syncing=!rotate && state.network?.needs_sync && provider===state.network.provider;
  const confirmed=await modal(rotate?text("Request a different link?","¿Pedir otro enlace?"):syncing?text("Use the detected Postiz link?","¿Usar el enlace detectado de Postiz?"):text("Save public access settings?","¿Guardar los ajustes de acceso público?"),rotate?text("This deliberately replaces the temporary address. It does not reconnect social accounts. You may need to sign into the gateway and Postiz again and update developer callbacks before reconnecting a channel. Finish queued posts first.","Se reemplazará la dirección temporal. Esto no reconecta tus redes. Puede que debas volver a iniciar sesión en el gateway y Postiz, y actualizar las redirecciones antes de reconectar un canal. Primero completa las publicaciones en cola."):text("PostForge will update the gateway and Postiz together. Your existing social accounts are kept; do not reconnect working accounts. Queued posts must finish first. Keep this window open while the services restart.","PostForge actualizará el gateway y Postiz juntos. Se conservan tus cuentas de redes; no reconectes las que funcionan. Las publicaciones en cola deben terminar primero. Mantén esta ventana abierta mientras se reinician los servicios."),syncing?text("Use detected link","Usar enlace detectado"):text("Continue","Continuar"));
  if(!confirmed)return;
  state.networkBusy=true;globalThis.updateTray?.();$("network-result").classList?.add("working");document.querySelectorAll("#network-dialog input,#network-dialog select,#network-dialog button").forEach(node=>node.disabled=true);
  $("network-result").textContent=text("Applying configuration and verifying the gateway. This can take a few minutes. Keep this window open.","Aplicando la configuración y verificando el gateway. Puede tardar unos minutos. Mantén esta ventana abierta.");
  try{await engine("network_apply",{provider,custom_domain:$("network-domain").value,ngrok_domain:$("network-ngrok-domain").value,token:$("network-token").value,rotate,confirm:true});$("network-token").value="";state.options=await engine("options");const checked=await networkCheck(true);if(checked?.reachable && !checked.needs_sync){$("network-result").textContent=text("✓ Public access verified. Open Postiz with this link. Keep working social accounts connected; update a callback only before a needed reconnection.","✓ Acceso público verificado. Abre Postiz con este enlace. Conserva las cuentas que funcionan; actualiza una redirección solo antes de una reconexión necesaria.");networkCallbacks(checked.url);}}
  catch(error){$("network-result").textContent=friendlyError(error);}
  finally{state.networkBusy=false;globalThis.updateTray?.();$("network-result").classList?.remove("working");document.querySelectorAll("#network-dialog input,#network-dialog select,#network-dialog button").forEach(node=>node.disabled=false);if(state.network){networkLinkView.update(state.network,{busy:false,lang:state.language,placeholder:text("Use the detected link first","Primero usa el enlace detectado")});$("network-postiz").disabled=!state.network.reachable || !!state.network.needs_sync;}}
}
bind("network-open",()=>fromSettings(networkOpen));bind("network-check",()=>networkCheck());bind("network-sync",()=>networkApply(false,true));bind("network-apply",()=>networkApply());bind("network-rotate",()=>networkApply(true));bind("network-close",()=>$("network-dialog").close());$("network-provider").onchange=networkFields;
bind("network-accounts",async()=>{$("network-dialog").close();await connectionsOpen();});
bind("network-postiz",openVerifiedPostiz);
async function openVerifiedPostiz(){
  if(state.networkBusy)return;
  const source=document.querySelector("dialog[open]");
  if(source && source.id!=="network-dialog")source.close();
  try{
    const result=await networkCheck(true);
    if(!result || !result.reachable || result.needs_sync){openDialog("network-dialog");return;}
    await invoke("open_calendar");
  }catch(error){openDialog("network-dialog");$("network-result").textContent=friendlyError(error);}
}
async function reconnectAccount(network){
  $("connections-dialog").close();await networkOpen();state.reconnectNetwork=network;
  $("network-reconnect-target").textContent=text("Reconnect only the selected account: ","Reconecta solo la cuenta seleccionada: ")+({facebook:"Facebook",instagram:"Instagram · Facebook Login","instagram-standalone":"Instagram · Standalone",youtube:"YouTube",threads:"Threads",tiktok:"TikTok"}[network]||network);
  $("network-reconnect-guide").open=true;$("network-callback-details").open=true;
  document.querySelectorAll("#network-callbacks [data-network]").forEach(row=>{row.hidden=row.dataset.network!==network;});
  $("network-reconnect-guide").scrollIntoView({block:"nearest"});
}
$("network-dialog").addEventListener("cancel",event=>{if(state.networkBusy)event.preventDefault();else $("network-token").value="";});

async function checkPublicAccess(){
  if(state.networkBusy || state.publicCheckPending)return;
  state.publicCheckPending=true;
  try{
    const result=await engine("network_status");if(!renderNetworkStatus(result))return;
    networkNotice(result.reachable && !result.needs_sync ? null
      : result.auto_renew?.active ? (result.needs_sync ? ()=>text("Public URL changed · PostForge is switching to it automatically","La URL pública cambió · PostForge la está actualizando automáticamente")
        : ()=>text("Postiz’s public link dropped · PostForge is renewing it automatically","El enlace público de Postiz se cayó · PostForge lo está renovando automáticamente"))
      : result.needs_sync ? ()=>text("Public URL changed · synchronize it before publishing","La URL pública cambió · sincronízala antes de publicar")
      : ()=>text("Public access could not be verified · check it before publishing","No se pudo verificar el acceso público · revísalo antes de publicar"));
  }
  catch(error){networkNotice(()=>text("Public access could not be checked","No se pudo comprobar el acceso público"));}
  finally{state.publicCheckPending=false;}
}
function networkNotice(message){
  showNotice("network",message?{message,condition:true,action:networkOpen,actionLabel:()=>text("Network settings","Ajustes de red")}:null);
}

window.addEventListener("focus",()=>{if($("network-dialog").open && !state.networkBusy)networkCheck();});
setInterval(()=>{if($("network-dialog").open && document.visibilityState==="visible" && document.hasFocus() && !state.networkBusy && !state.copyPending)networkCheck();},15000);

async function rescheduleReview() {
  const post_at = $("review-post-at").value;
  let saved = false;
  await work(text("Updating the reviewed time", "Actualizando la hora del plan"), async () => {
    // Every caption iteration keeps its text and receives the same reviewed delivery time.
    const updated = [];
    for (const version of state.history) updated.push(await engine("revise", {review_id:version.review_id, post_at}));
    state.history = updated;
    $("post-at").value = post_at;
    renderReview();
    saved = true;
  });
  return saved;
}
bind("review-save-time", rescheduleReview);
bind("review-asap", () => {
  $("review-post-at").value = new Intl.DateTimeFormat("sv-SE", {timeZone:state.options.timezone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(Date.now()+10*60000)).replace(" ","T");
  rescheduleReview();
});

bind("receipt-tiktok-copy",async()=>{
  stopReceiptReturn();
  try{await invoke("copy_review_text",{value:state.receipt?.caption || current()?.plan.caption || ""});selectionFeedback({state:"ready",message:text("Caption copied. Paste it in TikTok before publishing.","Texto copiado. Pégalo en TikTok antes de publicar.")});}
  catch(error){selectionFeedback({state:"error",message:friendlyError(error)});}
});
bind("receipt-stay",stopReceiptReturn);
bind("receipt-dashboard",()=>showPage("home"));
$("receipt").addEventListener("pointerdown",stopReceiptReturn);
$("receipt").addEventListener("keydown",stopReceiptReturn);
// Suspend the countdown's interval when the window is away; no background timer wakeups.
window.addEventListener("blur",()=>receiptReturn.pause());
window.addEventListener("focus",()=>{if(state.page==="receipt")receiptReturn.resume();});
document.addEventListener("visibilitychange",()=>{if(document.hidden)receiptReturn.pause();else if(state.page==="receipt" && document.hasFocus())receiptReturn.resume();});


async function preferencesOpen(){
  const request=state.preferencesRequest=(state.preferencesRequest||0)+1;
  openDialog("preferences-dialog");$("preferences-save").disabled=true;$("preferences-feedback").textContent=text("Loading preferences…","Cargando preferencias…");
  try{
    const result=await engine("preferences");if(request!==state.preferencesRequest || !$("preferences-dialog").open)return;state.preferences=result;
    $("preference-days").value=result.retention_days;$("preference-tag").value=result.final_tag;$("preference-model").value=result.model;
    fillPlaces($("preference-location"),result,result.default_place || "");
    $("preference-models").replaceChildren();for(const name of result.models || []){const option=document.createElement("option");option.value=name;$("preference-models").append(option);}
    $("preference-model-state").textContent=result.model_ready===true?text("✓ Installed model found","✓ Se encontró el modelo instalado"):result.model_ready===false?text("This model was not found in Ollama. Exact words still work; install or choose a model before generating captions.","No se encontró este modelo en Ollama. Puedes conservar tus palabras; instala o elige un modelo antes de generar textos."):text("Ollama could not be checked. Exact words still work.","No se pudo comprobar Ollama. Puedes seguir conservando tus palabras.");
    $("preferences-feedback").textContent=result.configured?"":text("Configure or restore this installation before saving defaults.","Configura o restaura esta instalación antes de guardar los valores predeterminados.");$("preferences-save").disabled=!result.configured;
  }catch(error){if(request===state.preferencesRequest && $("preferences-dialog").open)$("preferences-feedback").textContent=friendlyError(error);}
}
bind("preferences-open",()=>fromSettings(preferencesOpen));bind("preferences-close",()=>{$("preferences-dialog").close();state.preferencesRequest=(state.preferencesRequest||0)+1;});
bind("preferences-save",async()=>{
  state.preferencesRequest=(state.preferencesRequest||0)+1;
  $("preferences-save").disabled=true;
  try{
    const place=(state.preferences?.places || []).find(item=>item.key===$("preference-location").value);
    const saved=await engine("preferences_save",{retention_days:Number($("preference-days").value),final_tag:$("preference-tag").value,model:$("preference-model").value.trim(),location_id:place?.id || "",threads_location_id:place?.threads_id || ""});state.preferences=saved;
    if(state.options){Object.assign(state.options,{final_tag:saved.final_tag,places:saved.places,default_place:saved.default_place});fillLocations(true);}
    $("preferences-feedback").textContent=text("✓ Defaults saved for new plans. Existing reviews are unchanged. No files were deleted.","✓ Se guardaron los valores para planes nuevos. Las revisiones existentes no cambiaron. No se eliminó ningún archivo.");
  }catch(error){$("preferences-feedback").textContent=friendlyError(error);}
  finally{$("preferences-save").disabled=false;}
});


async function servicesStatus(){
  $("services-recheck").disabled=true;
  try{
    const result=await engine("services_status");state.services=result;
    const pending=(result.queued||0)+(result.approved_status||0),active=state.serviceBusy || result.task?.running;
    $("services-summary").textContent=!result.configured?text("Configure this installation or restore a backup first.","Primero configura esta instalación o restaura un respaldo."):!result.engine_ready?text("Start Docker Desktop or Docker Engine, then check again.","Inicia Docker Desktop o Docker Engine y vuelve a comprobar."):active?text("A service operation is in progress.","Hay una operación de servicios en curso."):result.running?text("Publishing services are running.","Los servicios de publicación están en ejecución."):text("Publishing services are stopped.","Los servicios de publicación están detenidos.");
    // While running, the same safe start reloads .env and recreates only changed services; the tunnel is kept.
    const start=$("services-start"),label=result.running?["Apply settings changes","Aplicar cambios de ajustes"]:["Start services","Iniciar servicios"];
    if(start.dataset){start.dataset.en=label[0];start.dataset.es=label[1];}start.textContent=text(...label);
    start.disabled=!!active || !result.configured || !result.engine_ready;
    $("services-summary").classList?.toggle("ok", !!result.running && !active);
    $("services-stop").disabled=!!active || !result.running || !result.queue_known || pending>0;
    if(pending)$("services-feedback").textContent=pending+text(" scheduled items must finish or be cancelled before stopping."," elementos programados deben terminar o cancelarse antes de detener los servicios.");
    else if(!active)$("services-feedback").textContent=result.task?.error?text("Last service action: ","Última acción de servicios: ")+friendlyError(result.task.error):"";
    if(result.task?.running){$("services-progress").hidden=false;$("services-progress").value=result.task.percent||0;$("services-feedback").textContent=friendlyError(result.task.stage||"");}
  }catch(error){$("services-feedback").textContent=friendlyError(error);$("services-start").disabled=true;$("services-stop").disabled=true;}
  finally{$("services-recheck").disabled=false;}
}
async function servicesOpen(){openDialog("services-dialog");await servicesStatus();}
async function servicesAction(action){
  if(state.busy || state.serviceBusy)return;
  const applying=action==="start" && !!state.services?.running;
  const approved=await modal(applying?text("Apply settings changes?","¿Aplicar cambios de ajustes?"):action==="start"?text("Start publishing services?","¿Iniciar los servicios de publicación?"):text("Stop publishing services?","¿Detener los servicios de publicación?"),applying?text("PostForge reloads your saved settings (.env) and restarts only the services whose settings changed. The public tunnel keeps its current link and social accounts stay connected. WhatsApp intake pauses for a moment. Finish queued work first.","PostForge vuelve a cargar tus ajustes guardados (.env) y reinicia solo los servicios cuyos ajustes cambiaron. El túnel público conserva su enlace actual y tus redes siguen conectadas. El ingreso por WhatsApp se pausa un momento. Primero completa el trabajo en cola."):action==="start"?text("Missing container images may download. No Ollama model is downloaded. After startup, check the current Postiz link. Existing data and approvals are kept.","Se podrían descargar imágenes de contenedores que falten. No se descarga ningún modelo de Ollama. Después de iniciar, revisa el enlace actual de Postiz. Se conservan los datos y las aprobaciones."):text("WhatsApp intake will pause. Shared tools and other projects stay open. No data or published social content is deleted. Finish queued work first.","Se pausará el ingreso por WhatsApp. Las herramientas compartidas y otros proyectos seguirán abiertos. No se eliminan datos ni contenido publicado. Primero completa el trabajo en cola."),applying?text("Apply changes","Aplicar cambios"):text("Continue","Continuar"));
  if(!approved)return;
  state.serviceBusy=true;globalThis.updateTray?.();$("services-feedback").classList?.add("working");$("services-start").disabled=true;$("services-stop").disabled=true;$("services-progress").hidden=false;$("services-progress").value=0;
  let polling=false,failure="";
  const timer=setInterval(async()=>{if(polling || !$("services-dialog").open || document.hidden || !document.hasFocus())return;polling=true;try{const result=await engine("services_progress");if(result.running && result.action===action){$("services-progress").value=result.percent||0;$("services-feedback").textContent=friendlyError(result.stage||"");}}catch(_){}finally{polling=false;}},1500);
  try{
    await work(text("Updating publishing services","Actualizando los servicios de publicación"),async()=>{try{await engine("services_action",{action,confirmed:true});await refreshDashboard(true);if(action==="start")await loadOptions();}catch(error){failure=friendlyError(error);throw error;}});
  }finally{clearInterval(timer);state.serviceBusy=false;globalThis.updateTray?.();$("services-feedback").classList?.remove("working");$("services-progress").hidden=true;await servicesStatus();if(failure)$("services-feedback").textContent=failure;}
}
bind("services-open",()=>fromSettings(servicesOpen));bind("services-recheck",servicesStatus);
bind("services-start",()=>servicesAction("start"));bind("services-stop",()=>servicesAction("stop"));
bind("services-network",async()=>{$("services-dialog").close();await networkOpen();});bind("services-close",()=>$("services-dialog").close());

async function showAbout(){
  const installed=await invoke("app_version");
  await modal("PostForge · "+installed,text("Idea → local caption → review → drafts or scheduling\n\nCopyright © 2026 Isaac Mateo Sarzosa Valencia (isaacmateosv) and contributors.\nFree software · GPL-3.0-or-later","Idea → texto local → revisión → borradores o programación\n\nCopyright © 2026 Isaac Mateo Sarzosa Valencia (isaacmateosv) y colaboradores.\nSoftware libre · GPL-3.0-or-later"),text("Done","Listo"));
}
