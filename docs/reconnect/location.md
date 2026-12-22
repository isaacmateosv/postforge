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

1. Find the numeric ID of the place's **Facebook Page**. Your own business Page works: open it, then
   **About → Page transparency**. The Page must show an address; Instagram refuses a Page without one
   (`INSTAGRAM_PLATFORM_API__INVALID_LOCATION_ID`), and that post fails.
2. In PostForge, open **Settings → Edit preferences → Default location** and save it. It fills new plans.
   For one post, change or clear it under **Caption and cover options**.

The same default is `POST_LOCATION_ID` in `.env`. From the terminal, `create-draft.sh` and `plan-post.sh`
take `--location ID`, or `--location none` to leave it off.

Try it first on one post: the ID's format is checked here, but only Meta can tell whether it accepts the Page.

## Threads

Threads has its own location IDs, so a Facebook Page ID does not work.

1. In the Threads app at Meta, add the `threads_location_tagging` permission. Do this first: a login that
   asks for a permission the app lacks is refused.
2. Set `PM_THREADS_LOCATION=true` in `.env`, run `docker compose up -d postiz`, and reconnect Threads.
3. Find the ID with Meta's `GET /location_search` endpoint. Until Meta grants the app *advanced* access to
   the permission, that search only returns results for “Menlo Park”.
4. Save it in **Edit preferences** (the field appears once step 2 is done) or as `THREADS_LOCATION_ID`.

## If tags do not appear

`docker logs pm-postiz 2>&1 | grep location` must say `applied` for each network. `NOT applied` means the
Postiz image changed; posts still publish, without a location.
