# Location on posts

PostForge can tag a place on the posts whose publishing API accepts one.

| Where | Location tag | Why |
|---|---|---|
| Instagram photos, reels and carousels | Yes | `location_id`, for Instagram connected through Facebook |
| Facebook text, link and photo posts | Yes | `place` on the Page feed |
| Threads | Yes, after a one-time permission | `location_id` with `threads_location_tagging` |
| Facebook videos | No | Postiz publishes through `/videos`, which documents no place. Meta accepts one only on its separate Reels upload |
| Instagram and Facebook stories | No | Meta's API does not publish location stickers |
| Instagram connected with Instagram Login | No | Meta does not document the parameter for that connection |
| YouTube | No | Google retired video locations in 2017: the API clears them on upload |
| TikTok | No | The Content Posting API has no location field. Only TikTok's separate Business API does |
| WhatsApp Status | No | Neither Evolution nor WhatsApp documents a location for a Status |

Checked against the official documentation on 2026-12-21.

## Instagram and Facebook

1. On the **Delivery** step, open **Places…** beside **Location**. Your own Facebook Pages are listed there:
   press **Add** and PostForge saves the name, address and position Facebook has for it.
2. For any other place, press **Add another place** and enter a name and the numeric ID of the place's
   **Facebook Page** (on the Page: **About → Page transparency → Page ID**; the number in its link can be a
   different one). The Page must show an address: Instagram refuses a Page without one
   (`INSTAGRAM_PLATFORM_API__INVALID_LOCATION_ID`), and that post fails.
3. Choose what new posts start with under **Settings → Edit preferences → Default location**. Each post can
   use another place or **No location**.

There is no search by name because Meta refuses it for this kind of connection, along with reading Pages you
don't manage. PostForge therefore can't check an ID from someone else's Page.

**Which one am I near?** (macOS) sorts your places by distance from this computer. It never picks one, and
the position stays on the computer. A place needs a saved position: Pages you add from the list bring one,
and for the rest press **I'm there now** while editing it. macOS asks for permission the first time, and may
ask again after an update; change it under System Settings → Privacy & Security → Location Services.

In Telegram, **Location…** on the plan offers the same saved places. The default is `POST_LOCATION_ID` in
`.env` and the saved places are `POST_PLACES`, so backups carry both. From the terminal, `create-draft.sh`
and `plan-post.sh` take `--location ID`, or `--location none` to leave it off.

Try a new place on one post first: only publishing shows whether Meta accepts it.

## Threads

Threads has its own location IDs, so a Facebook Page ID does not work.

1. In the Threads app at Meta, add the `threads_location_tagging` permission. Do this first: a login that
   asks for a permission the app lacks is refused.
2. Set `PM_THREADS_LOCATION=true` in `.env`, run `docker compose up -d postiz`, and reconnect Threads.
3. Find the ID with Meta's `GET /location_search` endpoint. Until Meta grants the app *advanced* access to
   the permission, that search only returns results for “Menlo Park”.
4. Save it on the place itself: **Places… → Edit** (the field appears once step 2 is done).

## If tags do not appear

`docker logs pm-postiz 2>&1 | grep location` must say `applied` for each network. `NOT applied` means the
Postiz image changed; posts still publish, without a location.
