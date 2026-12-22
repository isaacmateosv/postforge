# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Owner-only guided composer with versioned buttons and durable submission guards."""
import json
from pathlib import Path
import re
import secrets
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram_worker import TelegramError

TTL = 24 * 3600
RESENDS = 5  # attempts to deliver one answer before moving on to the next message
IDLE = (None, "done", "status_approved")
GREETING = re.compile(r"\W*(?:hi|hello|hey|hola|buen[oa]s?(?: (?:d[ií]as|tardes|noches))?|menu|menú|help|ayuda)\W*", re.IGNORECASE)

TIME_PROMPT = ("When? Write it your way, like “tomorrow 7:15 pm”, “Friday at 18:00” or 2026-12-15 19:30.",
               "¿Cuándo? Escríbelo a tu manera: «mañana a las 19:15», «viernes a las 18:00» o 2026-12-15 19:30.")


class Conversation:
    def __init__(self, path, owner, es, actions, send, save):
        self.path = Path(path)
        self.owner = owner
        self.es = es
        self.actions = actions
        self.send = send
        self.write = save
        self.state = {}
        self.quiet = False
        if self.path.exists():
            try:
                self.state = json.loads(self.path.read_text())
            except ValueError:
                self.state = {}  # a damaged conversation starts over; it must not stop the agent
        if not isinstance(self.state, dict):
            self.state = {}
        if self.state.get("owner") != owner:
            self.state = {}
        if self.state.get("stage") == "submitting":
            self.state["stage"] = "needs_review"
            self.persist()

    def t(self, english, spanish):
        return spanish if self.es else english

    def persist(self):
        self.state["owner"] = self.owner
        self.write(self.path, self.state)

    def emit(self, message, rows):
        if self.quiet:
            return self.persist()
        self.state["version"] = self.state.get("version", 0) + 1
        self.persist()
        prefix = self.state.get("id", "home") + ":" + str(self.state["version"]) + ":"
        markup = {"inline_keyboard": [
            [{"text": label, "callback_data": prefix + action} for label, action in row] for row in rows]}
        chunks = [message[i:i + 3900] for i in range(0, len(message), 3900)] or [""]
        for index, chunk in enumerate(chunks):
            extra = {"reply_markup": markup} if index == len(chunks) - 1 else {}
            self.send("sendMessage", chat_id=self.owner, text=chunk, **extra)

    def home(self):
        rows = [[(self.t("New post / announcement", "Nueva publicación / anuncio"), "new")],
                [(self.t("Service status", "Estado de los servicios"), "status")],
                [(self.t("Settings · activity ping", "Ajustes · aviso de actividad"), "settings")]]
        if self.state.get("stage") in ("ready", "review", "assets", "destinations", "time", "formats"):
            rows.insert(0, [(self.t("Resume current plan", "Retomar el plan actual"), "resume")])
        note = self.t("PostForge · What would you like to do?", "PostForge · ¿Qué quieres hacer?")
        if self.state.get("stage") == "needs_review":
            note += self.t("\nA submission was interrupted. Review Postiz before starting another batch.",
                           "\nSe interrumpió un envío. Revisa Postiz antes de preparar otro lote.")
        self.emit(note, rows)

    def settings_menu(self, saved=False):
        prefs = self.actions.heartbeat_preferences()
        minutes = prefs["minutes"]
        cadence = self.t("Off", "Apagado") if not minutes else self.t(f"Every {minutes} minutes", f"Cada {minutes} minutos")
        note = (self.t("✓ Saved.\n", "✓ Guardado.\n") if saved else "") + self.t("Telegram activity ping · ", "Aviso de actividad de Telegram · ") + cadence
        note += self.t("\nA short service-status message, only while PostForge is running. Changing this never publishes posts or starts services. Your current plan is kept.",
                       "\nUn mensaje breve del estado del servicio, solo mientras PostForge está activo. Cambiar esto no publica contenido ni enciende servicios. Se conserva tu plan actual.")
        rows = []
        if prefs["configured"]:
            for value, en, es in ((0,"Off","Apagado"),(30,"Every 30 minutes","Cada 30 minutos"),(60,"Every hour","Cada hora"),(360,"Every 6 hours","Cada 6 horas"),(1440,"Once a day","Una vez al día")):
                rows.append([(("✓ " if value == minutes else "") + self.t(en,es), "heartbeat_"+str(value))])
            if not prefs["active"]:
                note += self.t("\nTelegram is paused. This preference takes effect when you enable it in the app.", "\nTelegram está en pausa. Este ajuste se aplicará cuando lo actives en la app.")
        else:
            note += self.t("\nSet up Telegram in the desktop app first.", "\nPrimero configura Telegram en la app de escritorio.")
        rows.append([(self.t("Back to my plan", "Volver a mi plan") if self.state.get("data") else self.t("Main menu", "Menú principal"), "settings_back")])
        self.emit(note, rows)

    def resume(self):
        renderers = {"done":self.receipt,"place":self.choose_place,"ready":self.ready,"review":self.review,"confirm":self.review,"assets":self.assets,"destinations":self.destinations,"time":self.times,"formats":self.formats}
        stage=self.state.get("stage")
        if stage in renderers:
            return renderers[stage]()
        prompts={"content":("Send your idea or finished caption.","Envía tu idea o el texto terminado."),
                 "wait_media":("Send a photo or video up to 20 MB.","Envía una foto o un video de hasta 20 MB."),
                 "wait_cover":("Send one cover image.","Envía una imagen de portada."),
                 "wait_frame":("Send the cover second, for example 12.5.","Envía el segundo de portada, por ejemplo 12,5."),
                 "wait_tag":("Send a hashtag, or - to omit it.","Envía una etiqueta o - para omitirla."),
                 "wait_time":TIME_PROMPT,
                 "edit":("Send the complete replacement caption.","Envía el texto completo corregido.")}
        if stage in prompts:
            return self.emit(self.t(*prompts[stage]),[[(self.t("Cancel","Cancelar"),"cancel")]])
        if stage == "mode":
            return self.choose_mode()
        self.home()

    def begin(self):
        self.actions.discard(self.state.get("data") or {})
        last_update, unsent = self.state.get("last_update", -1), self.state.get("unsent")
        self.state = {"owner": self.owner, "id": secrets.token_hex(4), "version": 0,
                      "created_at": time.time(), "stage": "mode", "last_update": last_update,
                      "data": {"media": [], "language": "es" if self.es else "en", "placement": "both"},
                      "history": [], "selected": -1}
        if unsent:
            self.state["unsent"] = unsent

    def start(self):
        self.begin()
        self.choose_mode()

    def choose_mode(self):
        self.state["stage"] = "mode"
        self.emit(self.t("1 · How should we prepare the caption?", "1 · ¿Cómo preparamos el texto?"), [
            [(self.t("Write from my idea", "Redactar a partir de mi idea"), "mode_idea")],
            [(self.t("Use my exact words", "Usar mis palabras exactas"), "mode_exact")],
            [(self.t("Cancel", "Cancelar"), "cancel")]])

    def assets(self):
        self.state["stage"] = "assets"
        count = len(self.state["data"]["media"])
        self.emit(self.t(f"2 · Media attached: {count}. You can add media or make a text-only announcement.",
                         f"2 · Archivos adjuntos: {count}. Puedes añadir archivos o crear un anuncio solo de texto."), [
            [(self.t("Add photo / video", "Añadir foto / video"), "add_media")],
            [(self.t("Continue with these files", "Continuar con estos archivos"), "assets_next")] if count else
            [(self.t("Text-only announcement", "Anuncio solo de texto"), "text_only")],
            [(self.t("Cancel", "Cancelar"), "cancel")]])

    def destinations(self):
        self.state["stage"] = "destinations"
        data = self.state["data"]
        options = self.state.get("options") or self.actions.options()
        self.state["options"] = options
        available = [item for item in options["networks"] if data["media"] or item["text"]]
        self.state["available"] = available
        selected = set(data.get("networks", []))
        rows = [[(("✓ " if item["id"] in selected else "") + item["name"], "dest_" + item["id"])]
                for item in available]
        rows += [[(self.t("Select all supported", "Elegir todos los compatibles"), "dest_all")],
                 [(self.t("Continue", "Continuar"), "dest_next")],
                 [(self.t("Cancel", "Cancelar"), "cancel")]]
        note = self.t("3 · Choose destinations.", "3 · Elige los destinos.")
        if not data["media"]:
            note += self.t("\nText uses Facebook posts, Threads posts or WhatsApp Status. Other placements require media.",
                           "\nEl texto usa publicaciones de Facebook, Threads o un Estado de WhatsApp. Los otros formatos requieren archivos.")
        self.emit(note, rows)

    def formats(self):
        self.state["stage"] = "formats"
        self.emit(self.t("Choose post formats where supported.", "Elige los formatos compatibles."), [
            [(self.t("Posts and stories", "Publicaciones e historias"), "format_both")],
            [(self.t("Posts only", "Solo publicaciones"), "format_feed"),
             (self.t("Stories only", "Solo historias"), "format_story")],
            [(self.t("Back to destinations", "Volver a destinos"), "back_destinations"),
             (self.t("Cancel", "Cancelar"), "cancel")]])

    def evening_ahead(self):
        try:
            now = datetime.now(ZoneInfo(self.state["options"]["timezone"]))
        except (KeyError, TypeError, ValueError, OSError):
            return True
        return (now.hour, now.minute) < (18, 50)

    def times(self):
        self.state["stage"] = "time"
        self.emit(self.t("4 · When? Tap an option or write it, like “tomorrow 7:15 pm”.",
                         "4 · ¿Cuándo? Toca una opción o escríbelo, por ejemplo «mañana a las 19:15»."), [
            [(self.t("In 10 minutes", "En 10 minutos"), "time_soon")],
            ([(self.t("Today 19:00", "Hoy 19:00"), "time_today")] if self.evening_ahead() else [])
            + [(self.t("Tomorrow 09:00", "Mañana 09:00"), "time_tomorrow")],
            [(self.t("Enter date and time", "Ingresar fecha y hora"), "time_custom")],
            [(self.t("Back to destinations", "Volver a destinos"), "back_destinations")],
            [(self.t("Cancel", "Cancelar"), "cancel")]])

    def ready(self):
        self.state["stage"] = "ready"
        data = self.state["data"]
        options=self.state.get("options") or {}
        names={item["id"]:item["name"] for item in options.get("networks",[])}
        when=datetime.fromisoformat(data["post_at"]).strftime("%Y-%m-%d %H:%M")
        if data.get("cover_image"):
            cover=self.t("✓ Cover image selected","✓ Imagen de portada seleccionada")
        elif data.get("cover_second") is not None:
            cover=self.t("✓ Frame at ","✓ Fotograma en ")+str(data["cover_second"])+" s"
        else:
            cover=self.t("Platform default","Predeterminada de la plataforma")
        self.emit(self.t("Ready to bake your plan.", "Todo listo para hornear el plan.") +
                  "\n📍 " + ", ".join(names.get(n,n) for n in data["networks"]) +
                  "\n🗓 " + when + " · " + options.get("timezone",self.t("local time","hora local")) +
                  "\n✍ " + (self.t("Your exact words","Tus palabras exactas") if data["mode"]=="exact" else self.t("Write from your idea","Redactar a partir de tu idea")) +
                  "\n" + cover + "\n# " + self.t("Business hashtag: ","Etiqueta del negocio: ") + (data.get("final_tag") or self.t("Not set","Sin configurar")) +
                  ("\n🗺 " + self.t("Location: ","Ubicación: ") + self.place_name() if self.places() else "") +
                  "\n\n" + self.t("Nothing is published yet. Bake, review, then confirm.","Aún no se publica nada. Hornea, revisa y luego confirma."), [
            [(self.t("👨‍🍳 Bake and review", "👨‍🍳 Hornea y revisa"), "bake")],
            [(self.t("Cover frame…", "Fotograma de portada…"), "cover_frame"),
             (self.t("Cover image…", "Imagen de portada…"), "cover_image")],
            [(self.t("Business hashtag…", "Etiqueta del negocio…"), "tag")]
            + ([(self.t("Location…", "Ubicación…"), "place")] if self.places() else []),
            [(self.t("Change delivery", "Cambiar destinos"), "delivery"),
             (self.t("Cancel", "Cancelar"), "cancel")]])

    def places(self):
        return (self.state.get("options") or {}).get("places") or []

    def place_name(self):
        data = self.state["data"]
        chosen = data.get("place", (self.state.get("options") or {}).get("default_place", ""))
        place = next((item for item in self.places() if item["key"] == chosen), None)
        return self.place_label(place) if place else self.t("No location", "Sin ubicación")

    def place_label(self, place):
        return place["name"] or self.t("Facebook Page ", "Página de Facebook ") + (place["id"] or place["threads_id"])

    def choose_place(self):
        self.state["stage"] = "place"
        self.emit(self.t("Which location should this post carry?\nOnly Instagram posts and reels, and Facebook photo or text posts, can show it.",
                         "¿Qué ubicación lleva esta publicación?\nSolo se muestra en publicaciones y reels de Instagram, y en publicaciones de Facebook con fotos o texto."),
                  [[(self.place_label(item)[:60], "place_" + str(index))] for index, item in enumerate(self.places())]
                  + [[(self.t("No location", "Sin ubicación"), "place_none")], [(self.t("Back", "Volver"), "place_back")]])

    def receipt(self):
        receipt = self.state.get("receipt") or {}
        when = ""
        if self.state.get("history"):
            when = self.current()["plan"].get("when_local", "")
        rows = [[(self.t("New post", "Nueva publicación"), "new")]]
        if receipt.get("whatsapp_pending_id") and not receipt.get("whatsapp_scheduled"):
            rows.insert(0, [(self.t("Review WhatsApp approval…", "Revisar aprobación de WhatsApp…"), "status_approval")])
        if self.state.get("submit_mode") == "schedule":
            note = self.t("✓ Scheduled for ", "✓ Programado para ") + when + self.t(". You can follow it in the Postiz calendar.", ". Puedes seguirlo en el calendario de Postiz.")
        else:
            note = self.t("✓ Drafts saved. Approve them in the Postiz calendar; nothing is published until you do.",
                          "✓ Borradores guardados. Apruébalos en el calendario de Postiz; nada se publica hasta entonces.")
        self.emit(note, rows)

    def current(self):
        return self.state["history"][self.state["selected"]]

    def remember(self, result):
        history = self.state["history"]
        history.append(result)
        if len(history) > 8:
            history.pop(0)
        self.state["selected"] = len(history) - 1

    def review(self):
        self.state["stage"] = "review"
        current = self.current()
        plan = current["plan"]
        targets = [item["network"] + " · " + item["placement"] for item in plan["targets"]]
        body = (self.t("Plan ready to review", "Plan listo para revisar") + "\n" + plan["when_local"] +
                "\n" + "\n".join(targets) + "\n\n" + plan["caption"])
        if plan.get("youtube_title"):
            body += "\n\nYouTube: " + plan["youtube_title"]
        if plan.get("threads_caption"):
            body += "\n\nThreads: " + plan["threads_caption"]
        warnings = plan.get("warnings", []) + plan.get("notes", [])
        if warnings:
            body += "\n\n⚠ " + "\n".join(warnings)
        body += "\n\n" + self.t("Caption ", "Texto ") + str(self.state["selected"] + 1) + "/" + str(len(self.state["history"]))
        rows = [[(self.t("Try another caption", "Probar otro texto"), "another"),
                 (self.t("Edit caption", "Editar texto"), "edit")]]
        navigation = []
        if self.state["selected"] > 0:
            navigation.append(("‹", "previous"))
        if self.state["selected"] + 1 < len(self.state["history"]):
            navigation.append(("›", "next"))
        if navigation:
            rows.append(navigation)
        rows.append([(self.t("Create Drafts", "Crear borradores"), "create")])
        if plan.get("direct_schedule_available"):
            rows.append([(self.t("Schedule directly…", "Programar directamente…"), "schedule")])
        rows.append([(self.t("Change delivery", "Cambiar destinos"), "delivery"),
                     (self.t("Cancel", "Cancelar"), "cancel")])
        self.emit(body, rows)

    def handle(self, update, more=False):
        self.quiet = more
        message = update.get("message")
        callback = update.get("callback_query")
        container = message or (callback or {}).get("message") or {}
        actor = (message or callback or {}).get("from") or {}
        chat = container.get("chat") or {}
        if chat.get("type") != "private" or chat.get("id") != self.owner or actor.get("id") != self.owner:
            return False
        update_id = update.get("update_id", -1)
        unsent = self.state.get("unsent") or {}
        if update_id >= 0 and update_id <= self.state.get("last_update", -1):
            if unsent.get("id") == update_id:
                # It was acted on, but Telegram never took the answer: show the current step again.
                self.state["unsent"] = {"id": update_id, "tries": unsent.get("tries", 0) + 1}
                self.persist()
                if self.state["unsent"]["tries"] <= RESENDS:
                    self.resume()
                self.delivered()
            return True
        if update_id >= 0:
            self.state.update(last_update=update_id, unsent={"id": update_id, "tries": 0})
            self.persist()
        self.answer(message, callback)
        self.delivered()
        return True

    def delivered(self):
        if self.state.pop("unsent", None):
            self.persist()

    def answer(self, message, callback):
        if message:
            value = message.get("text", "").strip()
            if value in ("/start", "/help"):
                self.home()
            elif value in ("/settings", "/ajustes"):
                self.settings_menu()
            elif value == "/new":
                self.start()
            elif value == "/cancel":
                self.cancel()
            elif value == "/status":
                self.actions.status()
            else:
                self.accept_message(message)
            return True
        try:
            self.send("answerCallbackQuery", callback_query_id=callback["id"])
        except TelegramError:
            pass  # only stops the button's spinner; Telegram refuses it for taps made while offline
        expected = self.state.get("id", "home") + ":" + str(self.state.get("version", 0)) + ":"
        value = callback.get("data", "")
        action = value[len(expected):] if value.startswith(expected) else ""
        settings_action = action in ("settings", "settings_back", "heartbeat_0", "heartbeat_30", "heartbeat_60", "heartbeat_360", "heartbeat_1440")
        if not value.startswith(expected) or (not settings_action and self.state.get("created_at") and time.time() > self.state["created_at"] + TTL):
            self.send("sendMessage", chat_id=self.owner, text=self.t(
                "This button is outdated. Use /new for a fresh plan.",
                "Este botón ya no está vigente. Usa /new para preparar otro plan."))
            return True
        try:
            self.accept_button(value[len(expected):])
        except TelegramError:
            raise
        except Exception:
            self.send("sendMessage", chat_id=self.owner, text=self.t(
                "The action could not finish. Check local services and the calendar before submitting again.",
                "No se pudo completar la acción. Revisa los servicios locales y el calendario antes de volver a enviar."))
            self.persist()
        return True

    def cancel(self):
        if self.state.get("stage") == "submitting":
            return
        self.actions.discard(self.state.get("data") or {})
        self.state = {key: self.state[key] for key in ("last_update", "unsent") if key in self.state}
        self.home()

    def accept_message(self, message):
        stage = self.state.get("stage")
        value = message.get("text", "").strip()
        has_file = any(key in message for key in ("photo", "video", "document"))
        fresh = stage in IDLE
        if fresh:
            if not has_file and (not value or value.startswith("/") or GREETING.fullmatch(value)):
                self.home()
                return
            # Sending the content is enough to start a post; only its caption mode is missing.
            self.begin()
            stage = "mode"
        data = self.state["data"]
        try:
            if stage == "mode" and (has_file or value):
                if has_file:
                    self.attach(message)
                data["body"] = message.get("caption", "").strip() or value or data.get("body", "")
                self.choose_mode()
                return
            if has_file and stage == "assets":
                self.attach(message)
                self.assets()
                return
            if has_file and stage in ("content", "wait_media", "wait_cover"):
                path = self.actions.download(message)
                if stage == "wait_cover":
                    if not self.actions.is_image(path):
                        self.actions.discard({"media": [path]})
                        raise ValueError("Image required")
                    data["cover_image"], data["cover_second"] = path, None
                    self.ready()
                    return
                self.keep(path)
                if stage == "content" and not message.get("caption"):
                    self.emit(self.t("Now send your idea or exact caption as text.",
                                     "Ahora envía tu idea o el texto exacto."), [[(self.t("Cancel", "Cancelar"), "cancel")]])
                    return
                if stage == "content":
                    data["body"] = message["caption"]
                self.assets()
                return
            if stage == "content" and value:
                data["body"] = value
                self.assets()
            elif stage in ("time", "wait_time") and value:
                data["post_at"] = self.actions.time_value(value)
                self.ready()
            elif stage == "wait_frame" and value:
                seconds = float(value.replace(",", "."))
                if not 0 <= seconds < 86400:
                    raise ValueError("Invalid frame")
                data["cover_second"], data["cover_image"] = seconds, None
                self.ready()
            elif stage == "wait_tag":
                data["final_tag"] = self.actions.tag("" if value == "-" else value)
                self.ready()
            elif stage == "edit" and value:
                self.remember(self.actions.revise(self.current()["review_id"], value))
                self.review()
            else:
                self.emit(self.t("Use the current buttons or /new.", "Usa los botones actuales o /new."),
                          [[(self.t("New post", "Nueva publicación"), "new")]])
        except TelegramError:
            raise
        except Exception:
            time_help = ("I need a date and time at least five minutes ahead, like “tomorrow 7:15 pm” or 2026-12-15 19:30. Your plan is kept.", "Necesito una fecha y hora al menos cinco minutos después de ahora, como «mañana a las 19:15» o 2026-12-15 19:30. Se conserva tu plan.")
            prompts = {
                "time": time_help, "wait_time": time_help,
                "wait_frame": ("Use a video second such as 12.5. Your plan is kept.", "Escribe un segundo del video, como 12,5. Se conserva tu plan."),
                "wait_cover": ("Send an image as the cover. Your selected video is kept.", "Envía una imagen para la portada. Se conserva el video elegido."),
                "wait_tag": ("Use one hashtag without spaces, or - to omit it. Your plan is kept.", "Usa una etiqueta sin espacios o - para omitirla. Se conserva tu plan.")}
            note = self.t(*prompts[stage]) if stage in prompts else self.t(
                "That step could not finish. Your current plan is kept. Photos/videos must be at most 20 MB; use the desktop app for larger files. Check local services and try again.",
                "No se pudo completar ese paso. Se conserva tu plan actual. Las fotos y videos deben pesar como máximo 20 MB; usa la app de escritorio para archivos más grandes. Revisa los servicios locales e intenta de nuevo.")
            self.send("sendMessage", chat_id=self.owner, text=note)
            if fresh and not data["media"] and not data.get("body"):
                self.state.pop("stage", None)  # nothing was received, so there is no plan to resume
                self.persist()

    def attach(self, message):
        self.keep(self.actions.download(message))

    def keep(self, path):
        media = self.state["data"]["media"]
        if len(media) >= 10:
            self.actions.discard({"media": [path]})
            raise ValueError("Ten files maximum")
        media.append(path)

    def accept_button(self, action):
        stage = self.state.get("stage")
        data = self.state.get("data", {})
        if action in ("resume", "settings_back"):
            if action == "settings_back" and self.state.get("created_at") and time.time() > self.state["created_at"] + TTL:
                self.home()
            else:
                self.resume()
        elif action == "settings":
            self.settings_menu()
        elif action.startswith("heartbeat_"):
            value=action.removeprefix("heartbeat_")
            if value not in ("0","30","60","360","1440"):
                return
            self.actions.set_heartbeat(int(value))
            self.settings_menu(saved=True)
        elif action == "new":
            self.start()
        elif action == "back_destinations" and stage in ("formats", "time", "wait_time"):
            self.destinations()
        elif action == "status":
            self.actions.status()
        elif action == "cancel":
            self.cancel()
        elif action in ("mode_idea", "mode_exact") and stage == "mode":
            data["mode"] = action.removeprefix("mode_")
            if data.get("body"):
                return self.assets()
            self.state["stage"] = "content"
            self.emit(self.t("Send your idea or finished caption. You can attach a photo/video with it.",
                             "Envía tu idea o el texto terminado. Puedes adjuntar una foto o un video."),
                      [[(self.t("Cancel", "Cancelar"), "cancel")]])
        elif action == "add_media" and stage == "assets":
            self.state["stage"] = "wait_media"
            self.emit(self.t("Send a photo or video, up to 20 MB per file.",
                             "Envía una foto o un video de hasta 20 MB por archivo."),
                      [[(self.t("Cancel", "Cancelar"), "cancel")]])
        elif action in ("assets_next", "text_only") and stage == "assets":
            data["text_confirmed"] = not data["media"]
            self.state["options"] = self.actions.options()
            data["final_tag"] = self.state["options"]["final_tag"]
            self.destinations()
        elif action.startswith("dest_") and stage == "destinations":
            if action == "dest_all":
                data["networks"] = [item["id"] for item in self.state["available"]]
            elif action == "dest_next":
                if not data.get("networks"):
                    return self.destinations()
                if data["media"]:
                    self.formats()
                else:
                    data["placement"] = "both"
                    self.times()
                return
            else:
                network = action.removeprefix("dest_")
                if network not in {item["id"] for item in self.state["available"]}:
                    return
                chosen = data.setdefault("networks", [])
                if network in chosen:
                    chosen.remove(network)
                else:
                    chosen.append(network)
            self.destinations()
        elif action.startswith("format_") and stage == "formats":
            placement = action.removeprefix("format_")
            if placement not in ("both", "feed", "story"):
                return
            data["placement"] = placement
            self.times()
        elif action.startswith("time_") and stage == "time":
            if action == "time_custom":
                self.state["stage"] = "wait_time"
                self.emit(self.t(*TIME_PROMPT),
                          [[(self.t("Cancel", "Cancelar"), "cancel")]])
            else:
                data["post_at"] = self.actions.time_value(action.removeprefix("time_"))
                self.ready()
        elif action in ("cover_frame", "cover_image", "tag") and stage == "ready":
            if action.startswith("cover_") and not self.actions.has_video(data["media"]):
                self.ready()
                return
            self.state["stage"] = {"cover_frame": "wait_frame", "cover_image": "wait_cover", "tag": "wait_tag"}[action]
            prompts = {
                "cover_frame": self.t("Send the cover second, for example 12.5.", "Envía el segundo de portada, por ejemplo 12,5."),
                "cover_image": self.t("Send one cover image.", "Envía una imagen de portada."),
                "tag": self.t("Send a hashtag, or - to omit it.", "Envía una etiqueta o - para omitirla.")
            }
            self.emit(prompts[action], [[(self.t("Cancel", "Cancelar"), "cancel")]])
        elif action == "place" and stage == "ready" and self.places():
            self.choose_place()
        elif action.startswith("place_") and stage == "place":
            value = action.removeprefix("place_")
            if value == "none":
                data.update(place="", location_id="", threads_location_id="")
            elif value.isdecimal() and int(value) < len(self.places()):
                place = self.places()[int(value)]
                data.update(place=place["key"], location_id=place["id"],
                            threads_location_id=place["threads_id"] if self.state["options"].get("threads_location_enabled") else "")
            self.ready()
        elif action == "delivery" and stage in ("ready", "review"):
            self.destinations()
        elif action == "bake" and stage == "ready":
            self.send("sendMessage", chat_id=self.owner, text=self.t("👨‍🍳 Baking your plan…", "👨‍🍳 Horneando tu plan…"))
            result = self.actions.preview(data)
            self.state["history"] = []
            self.remember(result)
            self.review()
        elif action in ("previous", "next") and stage == "review":
            index = self.state["selected"] + (-1 if action == "previous" else 1)
            if 0 <= index < len(self.state["history"]):
                self.state["selected"] = index
            self.review()
        elif action == "another" and stage == "review":
            self.remember(self.actions.revise(self.current()["review_id"]))
            self.review()
        elif action == "edit" and stage == "review":
            self.state["stage"] = "edit"
            self.emit(self.t("Send the complete replacement caption.", "Envía el texto completo corregido."),
                      [[(self.t("Back to review", "Volver a la revisión"), "review_back")]])
        elif action == "review_back" and stage == "edit":
            self.review()
        elif action in ("create", "schedule") and stage == "review":
            if action == "schedule" and not self.current()["plan"].get("direct_schedule_available"):
                return
            self.state["stage"], self.state["submit_mode"] = "confirm", "draft" if action == "create" else "schedule"
            self.state["confirmation_scope"] = "all-selected-including-status"
            self.emit(self.t("Confirm the reviewed plan. Direct scheduling approves all selected destinations, including WhatsApp Status for the configured audience at the reviewed time. Draft creation keeps separate WhatsApp approval.",
                             "Confirma el plan revisado. Programar directamente aprueba todos los destinos seleccionados, incluido el Estado de WhatsApp para el público configurado a la hora revisada. Crear borradores conserva la aprobación separada de WhatsApp."), [
                [(self.t("Confirm", "Confirmar"), "confirm_submit"), (self.t("Back", "Volver"), "confirm_back")]])
        elif action == "confirm_back" and stage == "confirm":
            self.review()
        elif action == "confirm_submit" and stage == "confirm":
            if self.state.get("submit_mode") == "schedule" and self.state.get("confirmation_scope") != "all-selected-including-status":
                self.review()
                return
            self.state["stage"] = "submitting"
            self.persist()
            try:
                receipt = self.actions.submit(self.current()["review_id"], self.state["submit_mode"])
            except Exception:
                self.state["stage"] = "needs_review"
                self.persist()
                raise
            self.state["receipt"] = receipt
            self.state["stage"] = "done"
            self.actions.discard(data)
            self.receipt()
        elif action == "status_approval" and stage == "done":
            self.state["stage"] = "confirm_status"
            self.emit(self.t("Send this WhatsApp Status to the configured audience at its scheduled time?",
                             "¿Enviar este Estado de WhatsApp al público configurado a la hora programada?"),
                      [[(self.t("Approve Status", "Aprobar Estado"), "confirm_status")],
                       [(self.t("Cancel approval", "Cancelar aprobación"), "cancel")]])
        elif action == "confirm_status" and stage == "confirm_status":
            self.actions.approve_status(self.state["receipt"]["whatsapp_pending_id"])
            self.state["stage"] = "status_approved"
            self.emit(self.t("Status approved. The local agent will dispatch it when due.",
                             "Estado aprobado. El agente local lo enviará cuando corresponda."),
                      [[(self.t("New post", "Nueva publicación"), "new")]])
