# Changelog

## [2.4.0]

- Moving computers can take the linked WhatsApp along, with no new QR. Check **I'm moving to another computer** when creating the backup: this computer stops using WhatsApp and the other one connects after the restore. **Use WhatsApp here again** undoes a cancelled move. Ordinary backups still leave the session out. Install this version on both computers first; older versions can't open a backup that carries the session
- A backup can be restored on a computer that already ran PostForge. Its database keeps its own login; until now the restore was refused because the two passwords differed
- Restoring on an empty computer no longer fails with “database does not exist” when the computer is slow or busy. It waits for the finished database, for up to three minutes
- The older folder format (`scripts/migrate.sh import`) also keeps the database login of a computer already in use
- `scripts/rehearse_migration.py` can also rehearse the WhatsApp move (`--whatsapp`) and a computer already in use (`--used`)

## [2.3.1]

- A frozen database is noticed. Docker can stop reading its files, for example while macOS waits for someone to allow Docker into the Documents folder; Postiz still shows its page while nothing can publish. Questions to the database now end after a minute instead of holding the WhatsApp receiver and the alerts, and you are told what to do
- The guide recommends keeping PostForge outside Documents, Desktop and Downloads on a Mac nobody watches

## [2.3.0]

- Pick a post's location by name. **Location** is now on the Delivery step, with your saved places and **No location**, and says which networks will show it. **Places…** adds your own Facebook Pages with one click, including address and position, and any other place by its Facebook Page ID. The default for new posts is chosen the same way under **Settings → Edit preferences**. Backups carry the places
- **Which one am I near?** (macOS) sorts your places by distance from this computer. It never picks one for you, and the position stays on the computer
- Telegram plans show the location and can change it, and follow a new default without restarting the agent
- A new post suggests 10 minutes from now instead of tomorrow at 09:00, and the suggestion stays current until you pick a time. Telegram offers **In 10 minutes** first
- Telegram: send the text or files first and PostForge starts the post, keeps an album together and answers once. Write the time your way, like “tomorrow 7:15 pm”. An answer lost to a network failure is sent again without repeating the action, and a local error no longer ends the agent
- WhatsApp: a plan keeps its number until it is handled, so `approve plan 1` never means a different one. `approve` alone works, and asks which when several wait. An approval runs at most once; a failed request is retried up to three times and then says so instead of holding up later messages
- Background agents come back by themselves after the computer restarts or if one ends, while the app is open. An explicit stop stays stopped
- Moving computers: posts whose time passed before the restore become drafts so they can't publish twice, unsent WhatsApp Statuses travel and wait for a new approval, and the result says how many of each. `scripts/rehearse_migration.py` tests the whole move beside the live installation without touching it
- PostForge tells you when a delivery fails. The background agent checks every minute and writes to you on Telegram, or in your own WhatsApp chat if Telegram is off, about a failed or unconfirmed post, a Status waiting or in doubt, a disconnected phone, Postiz not answering, a login to reconnect (Facebook and Instagram: 7 and 2 days ahead) and low disk space
- Postiz's recovery job now runs (`RUN_CRON`). It publishes a scheduled post whose own timer was lost, for example after moving computers. Until now such a post never went out and nothing reported it. The Threads login also renews after a move
- An approved WhatsApp Status waits while the phone is unlinked instead of failing, and restarting the WhatsApp receiver no longer marks a Status being sent as failed, which invited sending it twice
- Requests made while a Status is on its way to your contacts wait their turn instead of being refused. A plan that was saved only in part can't be approved again, so its posts aren't duplicated
- A WhatsApp message with an unusual line separator no longer stops the receiver. A newly linked phone never replays commands from its history, and an unreadable Status queue is no longer overwritten
- Reconnect an account in one step. **Connections → Reconnect** opens that network's own sign-in for that account, built from each installation's address and app keys, and confirms by itself when it is done. Facebook and Instagram can be renewed at any time, and show the days left during the last two weeks. Postiz refuses a different account, so scheduled posts keep theirs

## [2.2.0]

- Posts can carry a location. Save a default under **Settings → Edit preferences**, or change it for one post under **Caption and cover options**; it tags Instagram posts and reels, and Facebook photo and text posts. Threads works too once its app has Meta's location permission. The review says which posts get the tag. Stories, Facebook videos, YouTube, TikTok and WhatsApp Status don't accept one ([details](docs/reconnect/location.md))
- A batch refused before anything was created, for example while the public link was down, stays reviewed: change its time or send it again. Until now the composer locked it as if it might have half-published and said “This plan has already been submitted”, so the only way out was preparing it again from the start
- A plan under review keeps working when the public link changes. Sending it uploads the media again and signs every link for the current address, keeping the reviewed caption, YouTube title and accounts; before, any link change meant preparing a fresh plan

## [2.1.2]

- A temporary (TryCloudflare) Postiz link renews itself. Cloudflare deletes a quick tunnel that stays disconnected for a while, after a network drop or while the computer sleeps, and until now publishing stopped until someone requested a new link. The background agent now checks the link every minute. When Cloudflare has deleted it, or it has not answered for 10 minutes, the agent requests a new one, moves scheduled posts' media to the new address and sends the new link on Telegram. When the tunnel restarts with a new address, the agent switches to it. It never renews while the computer is offline or Postiz is stopped, waits while a post is publishing, and backs off after failed attempts
- Scheduled posts no longer block a public link change. Postiz reads each post and its media links when it publishes, and the change moves those links to the new address, so only a post that is publishing or due within 5 minutes holds it back
- The app says when PostForge is renewing the link instead of asking you to fix it, and posting during a renewal explains that no posts were created and to try again in a few minutes

## [2.1.1]

- Long WhatsApp Status videos reach the whole audience again. Evolution 2.3.7 prepared and uploaded the video again for every group of 10 contacts, all at once, and ran out of memory after the first group; PostForge's Evolution patches now upload it once and send it to each group in turn
- `broadcast-story.sh --resume-id` finishes a Status that reached only part of its audience under the same post, so **My status** keeps one entry and one viewer list instead of showing a second post
- After an in-app update on macOS or Linux, the agent that sends scheduled WhatsApp Statuses and answers Telegram starts again by itself. Until now it stayed off until the next approval or **Start services**

## [2.1.0]

- Backups work out of the box. Encryption is now built into the app, so creating, inspecting and restoring a backup no longer needs OpenSSL, which Windows lacks. The format is unchanged: existing backups open as before, and OpenSSL can still open new ones by hand. Every release build checks this against OpenSSL on macOS, Windows and Linux.
- Backups carry the contacts behind the “all contacts” WhatsApp Status audience. The WhatsApp session itself still never moves: after a restore, link the same phone by QR and its contacts come back. Inspecting a backup shows how many it holds.
- First use: **Settings → Check requirements** adds **Download supported versions**, which downloads the newest build of every service version this release supports, so the first start is quick. It starts nothing and works on a fresh install before setup (also `python3 scripts/prepare_services.py`).
- **Settings → WhatsApp engine** keeps the tested Evolution 2.3.7 with PostForge's fixes as the default (no account) and lets you opt in to Evolution's latest stable release, which is untested and, from 2.4 on, needs a free Evolution account. Switching backs up the WhatsApp data first, puts the previous engine back if anything fails and offers a safe return to the tested build; the dashboard says when the latest engine needs activation.
- The composer's **Select all supported** becomes **Unselect all** once every supported destination is selected, so an accidental click takes one click to undo.

## [2.0.1]

- WhatsApp linking works again. WhatsApp's July 2026 `companion_reg_refresh` step made new devices fail with “Couldn't link device”; PostForge now backports the Baileys 7.2.0 fix into Evolution API 2.3.7 (`patches/evolution/baileys-pairing.js`). The QR in the WhatsApp window refreshes live, so scanning the renewed code completes the link.
- Evolution stays on 2.3: Evolution 2.4 and later require activating a free Evolution account. The Updates window and the help explain this.
- A WhatsApp Status that can't be delivered is held with its reason on the dashboard, with **Send again** and **Discard**; the section opens itself when a Status needs a decision. PostForge still never resends on its own.
- Unlinking WhatsApp no longer loses the “all contacts” Status audience when Evolution has to remove the instance: the same number gets it back when it links again, and another number never inherits it.
- Notifications: one area aligned with the page. Each notice has an icon and a dismiss button; a condition (Postiz unavailable, public access) updates in place, clears when it resolves and offers its fix as a button; success notes fade; screen readers hear them politely.
- The “Postiz is unavailable” notice clears by itself once services finish starting.
- Posts that failed to publish show **Not published** instead of “Needs review”; upcoming workflow steps are readable (4.5:1); the WhatsApp window is titled by its link state.
- The interactive-replies patch recognises Evolution versions that support native buttons.

## [2.0.0]

First stable release of the cross-platform desktop app. Includes everything from 2.0.0-rc.1 to rc.51, plus:

- WhatsApp window shows the linked profile and number, with **Unlink this phone** for clean re-enrolment and a built-in guide to posting from your own chat.
- Telegram window adds **Disconnect bot**: forgets the token and owner, stops the receiver and removes the bot's commands.
- Scheduling animation with progress steps; activity pill and spinners for all background work.
- Accessibility: filled buttons meet WCAG AA contrast, stronger form borders, one footer layout in every window, healthy status shown in green.
- Network switches keep only the newest private recovery copy of `.env`.
- Security, workflow and UX audit: `docs/audits/2026-11-19-security-ux-audit.md`.

## [2.0.0-rc.51]

- Facebook feed video is uploaded in a single attempt. Postiz's shared retry resent the non-idempotent `POST /videos` when Meta answered slowly, publishing the same reel three times (and three automatic reel-to-Story cards). A failure is now reported once instead.
- Phone video above 5 Mbps is re-encoded before upload and extra timecode/metadata tracks are dropped, so Meta, Threads and others download it quickly (a 111 MB clip becomes about 26 MB with no visible change). This addresses Instagram "Video download failed" and Threads "could not process the media".
- On temporary Cloudflare links, separate Facebook video Story drafts are skipped with an explanation: Cloudflare's managed robots.txt blocks Meta's Story fetcher. Facebook still shares each published reel to the Page Story automatically; Instagram Stories are unaffected.
- Desktop UI: one type scale everywhere; a header activity pill, busy-notice spinner and pressed-button spinner whenever work runs; colour-coded actions (violet Postiz, blue drafts, green publish now, red for disruptive actions).

## [2.0.0-rc.50]

- Publishing services: while services run, the start control becomes **Apply settings changes** with its own confirmation. It reloads `.env`, recreates only services whose settings changed and keeps the public tunnel link. The tray item is renamed to match.
- Tunnel endpoint verification resolves public hostnames over DNS-over-HTTPS, so quick-tunnel rotations no longer roll back when the local resolver (for example Tailscale MagicDNS) lags on a new hostname.

## [2.0.0-rc.49]

- Refresh configured Windows services through the bundled Python controller without requiring Bash on the host. Preserve stopped installations, restart active receivers against updated code, recreate non-tunnel containers and retain the running connector under the installer maintenance lease.
- Includes all rc.46–48 workflow, backup, UI, documentation and native-version audit corrections.

## [2.0.0-rc.48]

- About reports the running native client version independently of the configured backend and remains available when Postiz is offline. This closes the final installed-versus-source version discrepancy found during native acceptance.
- Includes the complete rc.46 audit and rc.47 cross-platform validation correction.

## [2.0.0-rc.47]

- Complete the rc.46 audit release with a Windows-compatible permission assertion: Unix mode bits are checked on Unix; Windows uses its native file-access semantics. All preference content, validation and secret-preservation tests still run on every platform.
- rc.46 was not published because its Windows validation rejected Unix-only permission expectations. The full workflow, backup, service-control and documentation improvements below are included.

## [2.0.0-rc.46]

- Audit the active Rust workflow, backup recovery, update safety, non-secret defaults and cross-platform requirements; see the feature audit ledger for validation and remaining acceptance checks.
- Serialize backup, runtime/service changes and publishing work through a shared maintenance lease. Recover detached backup progress without starting a duplicate task.
- Restore history-retention and advanced caption defaults in the window and tray; preserve existing reviews and queued audience choices.
- Distinguish TikTok Inbox handoff from publishing, keep its completion screen visible and provide caption copy. Correct stale cover/time/media and network-response behavior.
- Restore guarded service start/stop in Settings and the tray without downloading models or quitting shared tools; clean both WhatsApp staging folders under the maintenance lease.
- Block submission of unapplied caption edits; render offline help tables/formatting safely and consolidate current EN/es-EC setup/workflow instructions.
- Improve business-neutral emoji handling and local generated-caption review, and repair current Rust macOS uninstall targets without deleting source checkouts.

## [2.0.0-rc.45]

- Separate everyday Postiz access, changed-link recovery and social-account reconnection, with a state-specific next action in English and Ecuadorian Spanish.
- Move disruptive random URL rotation and provider changes into Advanced. Verify the current public link before opening Postiz from the app or tray.
- Add account-specific reconnect guidance, distinguish Instagram login connector callbacks, and avoid prompting reconnection for ordinary automatic token renewal.
- Add direct tray access to social connection health and update the quick, technical and public-address guides.

## [2.0.0-rc.44]

- Recognize explicit Schedule directly approval in the WhatsApp Status delivery worker. Process due items once, while leaving unapproved, unknown-source and future items untouched.

## [2.0.0-rc.43]

- Include the required release notes for the tunnel recovery fix and pass the full release validation.

## [2.0.0-rc.42]

- Preserve the running temporary connector during URL synchronization and rollback, avoiding accidental hostname churn.
- Check public gateway availability before uploading social media batches and provide actionable bilingual failure messages.
- Preserve caption history across network changes, block stale reviews, and report successful verification only after a successful follow-up check.
- Update English and Ecuadorian Spanish troubleshooting guides.

## [2.0.0-rc.41]

- Disable Python bytecode writes inside bundled runtime resources, preserving the app signature across bootstrap, updates and relaunches.

## [2.0.0-rc.40]

- Retry transient service-startup health failures after an update and log each health condition. Keep rejecting persistent failures and retaining the installed app on failure.

## [2.0.0-rc.39]

- Make the incompatible-platform updater fixture independent of the CI host platform.

## [2.0.0-rc.38]

- Preserve the running temporary tunnel while refreshing service containers during updates, avoiding an unintended hostname change.
- Allow exact-caption publishing without installing Ollama; keep model setup specific to generated captions.
- Correct native-path and architecture assumptions in cross-platform update/runtime test fixtures.

## [2.0.0-rc.37]

- Bundle the public Python/service runtime with every desktop build and bootstrap a private installation on fresh computers, allowing backup inspection without a checkout or .env. Read Help directly from bundled resources.
- Publish a macOS Rust `.pkg` with English/Spanish requirements instructions, missing-tool warnings and official download links. Add an in-app requirements check that distinguishes missing tools from stopped Docker.
- Keep manual Updates visible during concurrent startup checks, with loading, retry and installation feedback. Compare releases against the running desktop version.
- Carry matching runtime code through macOS updates, retain changed-code recovery copies, preserve private data and refresh configured services. Block active Status delivery and refuse workspace downgrades.
- Verify real backup inspection through a detached worker in an empty destination installation, including gateway and Telegram settings, in addition to disposable-database restore rehearsal.

## [2.0.0-rc.36]

- Open Help directly with the quick guide, accessible Quick/Technical buttons, visible loading and inline retryable errors. Ignore stale responses when switching guides or closing Help.

## [2.0.0-rc.35]

- Expose Create backup and Restore backup directly in Settings and the assistant; clearly distinguish backup files from advanced installation-folder recovery.
- Reset old completion output on mode/file changes, label the restore picker correctly and focus the passphrase after selection. Enter now inspects a backup; export moves to passphrase confirmation first.
- Display picker/inspection failures in the assistant and reset progress for each request. Keep inspection separate from confirmed data replacement.
- Document retained-media backup size and the complete English/Ecuadorian Spanish restore workflow; add regression coverage for the interactive backup flow.

## [2.0.0-rc.34]

- Use the shared cross-platform process lock for WhatsApp intake so Windows can load and run the worker; preserve exclusive ownership and release the lock on exit.

## [2.0.0-rc.33]

- Add WhatsApp self-chat reply buttons for reviewed-plan approval, caption alternatives, cancellation and explicit ping settings, with existing text commands kept as the fallback.
- Bind action IDs to the owner and exact plan revision; expire menus, consume sibling actions atomically and require a final confirmation before approving a plan or discarding its preview. Button taps never consume attached media waiting for a posting request.
- Backport the upstream native reply-button envelope and relay metadata fix to the pinned Evolution 2.3.7 provider; reapply it at every service boot, leaving normal messages, media and Status delivery paths intact.
- Keep private button capabilities out of release artifacts and migration data; bound their storage and protect it with owner-only file permissions.

## [2.0.0-rc.32]

- Keep the primary next-step buttons in a persistent action bar; use more of the monitor height with a restrained desktop width.
- Confirm cover previews with persistent success/error states and a short accessible notification; reuse unchanged previews and reject stale results.
- Show a scheduling success state and return to Dashboard after eight active seconds, with a stay option; interaction, hidden windows and dialogs prevent surprise navigation.
- Group tray actions into Publishing, Connections, and App & Support; keep About directly before Quit.
- Explain normal on-demand token renewal without an alarm color. New gateway configurations default to a 30-minute inactivity timeout, keeping MFA and a two-hour session maximum. Existing migration backups preserve their configured session preferences.
- Add owner-only Telegram ping settings via buttons or /settings, and explicit standalone WhatsApp settings commands. Change only the interval, preserve posting plans and migration holds, and apply the next interval without restarting the worker or sending an immediate ping.
- Improve Telegram preflight summaries, back navigation, cover confirmation and input recovery; clarify WhatsApp approval consequences and retain loop protection for legacy bot replies.

## [2.0.0-rc.31]

- Align Telegram direct-scheduling confirmation with approval of the configured WhatsApp audience; require a fresh review for confirmations saved under the older policy. Hide duplicate approval actions for already scheduled Status items.
- Update both YouTube reconnection guides for selected Shorts covers.

## [2.0.0-rc.30]

- Generate a new YouTube title independently from the reviewed caption; preserve titles across caption edits and append the optional business hashtag within 100 UTF-16 units.
- Apply selected image/frame covers to Shorts through the YouTube thumbnail API.
- Edit the reviewed date/time without regenerating captions; direct scheduling explicitly approves the selected WhatsApp Status, including WhatsApp-only plans.
- Serve a crawler policy allowing only signed media paths, with explicit Meta fetcher rules; keep gateway authentication and media-signature checks. Refresh generated gateway policy during update/provider preparation.
- Confirm failed gateway probes and explain TikTok inbox caption limitations in both languages.

## [2.0.0-rc.29]

- Explain on-demand access-token renewal and add a manual Check & renew action that uses read-only channel analytics to renew expired tokens, then rereads saved status.
- Include channel profile pictures when rebasing Postiz media origins so avatars keep working after tunnel or domain changes. Preserve external profile-image URLs and channel credentials.


## [2.0.0-rc.28]

- Refresh the displayed public URL and OAuth callbacks together after external URL changes, on window focus and while the network panel is visible.
- Recheck the current configuration before copying; preserve callback paths while using the latest origin and reject outdated status responses.
- Disable stale links when a temporary connector needs synchronization and show the detected URL with a clear synchronization action.


## [2.0.0-rc.27]

- Copy the public URL by clicking its field or using Copy link; show a brief green confirmation and accessible status message.
- Make OAuth callback URLs copyable with the same feedback and keyboard support in English and Ecuadorian Spanish.
- Use native clipboard writes on macOS, Windows and Linux without clipboard-read access.


## [2.0.0-rc.26]

- Add selectable TryCloudflare, named Cloudflare/custom-domain and saved ngrok profiles with URL synchronization and deliberate temporary URL rotation in the app and native tray.
- Preserve gateway authentication, enrollment and media-link protection; verify a cutover and restore private configuration on failure.
- Rebase saved media origins without reposting and block switches while social posts are queued. A changed public origin invalidates unfinished composer plans.
- Show a separate public-access warning; store provider/domain/token preferences in encrypted migration credentials and regenerate the connector on restore.
- Document temporary-hostname, OAuth callback and migration workflows in English and Ecuadorian Spanish.


## [2.0.0-rc.25]

- Show per-channel connection status from Postiz, token validity and renewal/reconnection states; a fresh login supersedes previous authentication failures.
- Preserve file-scoped signed media URLs during Postiz normalization without weakening the gateway login.
- Preview selected media and covers locally with access restricted to files explicitly selected in the window.
- Route portrait/square YouTube videos to Shorts and landscape videos to regular uploads in Automatic mode; keep titles separate from descriptions and end descriptions with the business hashtag, or #shorts when unset.
- Configure WhatsApp Status audiences in the window, preserve queued audiences and show segment delivery progress. Add collapsible, filtered, paginated receipt history.
- Expand English and Ecuadorian Spanish help and Google OAuth setup instructions.


## [2.0.0-rc.24]

- Keep only the open dialog modal to assistive technology; explicitly hide closed dialogs and preserve access when moving from Settings to Backup & Move or cleanup.
- Protect consecutive and nested confirmation dialogs with frontend regression tests.
- Restrict legacy Swift installer publication to v1 tags; v2 releases publish Rust desktop packages only.

## [2.0.0-rc.23]

- Publish macOS, Windows and Linux desktop packages with SHA-256 checksums through the release workflow.
- Keep stable and test update channels separate; offer the newest compatible release for the installed channel.
- Carry forward the simplified desktop layout, grouped settings, accessible dialog labels, native reopening shortcut and compact baking animation.

## [2.0.0-rc.22]

- Simplify desktop surfaces and typography, give radio labels clear spacing, group maintenance under Settings, and replace the baking graphic with a compact animated vector whisk. Remove trailing ellipses from action labels in both languages.

- Rust desktop opens tall and centered at a comfortable width, bounded by the monitor work area, with scrolling content, persistent controls and compact short-screen spacing. Native Cmd/Ctrl+N reopens the hidden composer; macOS Dock reopening also restores the window.
- Native tray, active-task badges, six-hour release checks and a private encrypted Backup & Move assistant now share the main window workflows. Restore requires inspection and confirmation, preserves a rollback backup when replacing data, and leaves publishing services paused.


- Restore a colorful, status-aware dashboard as the opening view, with saved drafts, upcoming posts and focused refreshes.
- Hide installation paths in advanced recovery, remove duplicate Telegram setup actions, add in-window WhatsApp QR linking and a compact animated mixer.
- Clarify Story segment counts, caption adaptations and version history; add separate YouTube title editing, a +10-minute shortcut and text Status background colors.
- Prepare an independent 2:59 YouTube Shorts copy for longer portrait/square videos while retaining other destinations' full media; offer explicit full-video mode.
- Keep the optional business hashtag empty for fresh installations and retain explicitly configured tags.

## [2.0.0-rc.21]

- Add per-installation Telegram configuration in the Rust UI: private token entry, bot validation, private owner discovery, language, heartbeat and enable/disable.
- Store portable settings in the private .env; carry legacy and new bot secrets in encrypted credential exports. Restores pause Telegram until explicit activation, preserving preferences without two pollers.
- Keep saved tokens out of UI responses and logs, validate private chat access, and roll back settings and conversation state if restarting the worker fails.

## [2.0.0-rc.20]

- Reorder the Mac composer around request, optional media, grouped options and review-side completion.
- Add a Rust/Tauri composer with structured delivery fields and native build artifacts.
- Share reviewed snapshots and replay-safe submission guards between desktop and Telegram.
- Add private Telegram workflow buttons, caption versions and explicit confirmations.
- Add a local Status agent, portable locks and conversion, native CI, and bilingual setup guides.

## [2.0.0-rc.19]

- Use a wide two-column composer and prominent bake and draft actions.
- Revise only the copy section and browse caption versions with arrows.
- Preserve quoted captions, validate dates and times, and confirm text-only announcement destinations.
- Add scoped cleanup with a preview, confirmation, state rechecks, and scheduler cancellation.
- Hide model identifiers in the composer, add a third baking sparkle, and update bilingual workflows and technical guides.

## [2.0.0-rc.18]

- Restore media delivery through the protected gateway with expiring, file-scoped signed links.
- Split long single-video Meta Stories into individual clips and space scheduled parts.
- Verify public byte-range downloads before creating social posts, including cover images.
- Preserve the media signing key in encrypted gateway backups and restore older backups.
- Explain media delivery failures and link expiry in English and Ecuadorian Spanish.

## [2.0.0-rc.17]

- Revise or edit captions without rebuilding the plan, and request revisions in WhatsApp.
- Add the Mac bake shortcut, undo support, and an expanding request field.
- Offer explicit direct scheduling for eligible social posts.
- Improve local caption model support and contextual emojis.

## [2.0.0-rc.16]

- Put each channel name above its countdown and prevent text selection in the connection popover.

## [2.0.0-rc.15]

- Add padding and centered connection details with bold network names.
- Label Postiz’s estimated Meta expiry dates and refresh the snapshot when opening Connections.

## [2.0.0-rc.14]

- Move channel reconnection countdowns into a Connections popover beside the service status.

## [2.0.0-rc.13]

- Preview a concise YouTube title with AI help when the first line is too long, and keep the full description.
- Keep generated hashtags together with the final business tag.
- Warn about new-audience recommendations for Instagram Reels over three minutes.
- Center the composer steps and add sparks to the mixing animation.

## [2.0.0-rc.12]

- Add an editable final hashtag and a WhatsApp review step for changing it per plan.

## [2.0.0-rc.11]

- Place the composer steps near the top and add a brief, interruptible opening highlight.

## [2.0.0-rc.10]

- Preview the YouTube title and enforce its 100-character limit separately from the caption.

## [2.0.0-rc.9]

- Confirm missing video covers before review and require an explicit edit to change a reviewed cover.
- Show a small mixing animation while preparing the plan.

## [2.0.0-rc.8]

- Clarify generated versus exact captions and improve Ecuadorian Spanish caption prompts.
- Generate alternate captions and restore earlier versions from the Mac composer.

## [2.0.0-rc.7]

- Add private Telegram setup with owner detection and keep the worker in the normal Mac lifecycle.
- Preserve reviewed caption text when creating drafts and show any shortened Threads version before approval.

## [2.0.0-rc.6]

- Move WhatsApp Plans & Receipts to the top-level menu bar menu.
- Hold WhatsApp Status sends for review after uncertain delivery, and prepare smaller clips for Evolution.

## [2.0.0-rc.5]

- Improve generated caption tone, hashtag layout, and contextual emoji filtering.
- Surface separate WhatsApp Status approval in the plan and menu bar.

## [2.0.0-rc.4]

- Give the plan more vertical space and organize it into review sections.
- Highlight Bake Idea and show the steps before creating drafts.
- Accept topic-first requests and colloquial Spanish for posting everywhere.

## [2.0.0-rc.3]

- Add menu bar shortcuts for draft formats, cover images, and cover timestamps.

## [2.0.0-rc.2]

- Choose posts, stories, or both in the Mac composer and WhatsApp plans.
- Set a video cover from an image or a timestamp on supported channels.
- Render the menu bar glyph at 18 points without automatic enlargement.
- Document first-time channel setup and API options in English and Ecuadorian Spanish.

## [2.0.0-rc.1]

- Add an optional Docker-based browser dashboard for local service status and access to Postiz.
- Add an optional Telegram bot with private status, a refresh button, and a configurable heartbeat.
- Add separate password and authenticator sign-in in front of Postiz for remote deployments.
- Preserve gateway users and authenticator enrollment in encrypted migration backups.
- Verify the gateway separately from the Postiz scheduler when changing a protected tunnel URL, with rollback on failure.

## [1.0.8]

- Add illustrated flow diagrams and bilingual quick-start and technical guides to the repository and offline app Help.
- Ship freshly signed PostForge-branded English and Ecuadorian Spanish Siri shortcuts.

## [1.0.7]

- Offer an optional WhatsApp self-chat notice before idle shutdown, and a Turn On button in the composer opened by Siri.
- Show Facebook length advisories, YouTube Shorts limits, and WhatsApp Status segment counts in the plan.
- Automatically clean expired WhatsApp staging and abandoned download files while preserving pending work and referenced Postiz media.
- Rename the preview button to **👨‍🍳 Bake idea**.

## [1.0.6]

- Require a continuous idle period and recheck the live queue before automatically stopping services.
- Show idle status in the window and tray and expose an idle-stop toggle for operators who need continuous WhatsApp intake.
- Reduce polling while stopped and avoid repeat macOS wake requests for the same post.
- Keep shared Docker and Ollama resources available during an automatic stop.

## [1.0.5]

- Refresh running PostForge services and reload WhatsApp intake after package updates while preserving runtime data.
- Check for updates hourly and surface available releases in the window, menu bar, and macOS notifications.
- Check the upstream stable release for Evolution API and its bundled Manager.
- Show active work on the Dock icon and beside the tray artwork.
- Make built-in captions, prompts, UI copy, and setup guides business-agnostic.

## [1.0.4]

- Stream WhatsApp videos up to 256 MiB to disk and verify their size and SHA-256.
- Check the requested schedule before downloading media.
- Flag ineligible videos when the request explicitly says YouTube Shorts.

After updating, restart PostForge services to reload an already-running WhatsApp listener.

## [1.0.3]

- Verify the public Postiz endpoint and scheduler when changing the tunnel URL, and automatically restore the previous settings if verification fails.
- Apply the tunnel change without restarting the database, WhatsApp, or the rest of the stack.
- Reject malformed or ambiguous tunnel settings before applying changes.

## [1.0.2]

- Put **About PostForge** directly above **Quit PostForge** in the menu bar menu.
- Move **Check for Updates…** to the top-level menu and show an install shortcut when a new app version is available.
- Group posting activity and channel connections separately so reconnection timers are easier to scan.

## [1.0.1]

- Backup export verifies the Postiz archive in a temporary database and can run without a Swift compiler.
- Restore rehearses the archive before replacing Postiz data, replaces the media directory, and restores the previous credentials and media if the database restore fails.
- Standard uninstall preserves project data. Purge stops on Docker cleanup errors and removes package-managed system files and the installer receipt with administrator approval.
- Backup and restore progress is available in English and Ecuadorian Spanish.

## [1.0.0]

First stable public release of PostForge, licensed GPL-3.0-or-later.

- Native macOS publishing window and menu bar with English and Ecuadorian Spanish.
- Colorful app artwork and a monochrome menu bar glyph.
- About panel with icon, version/build, full copyright, GPL notice and independent-project statement.
- Publishing-flow diagram and offline license/notices viewer accessible from About.
- Human-approved Postiz drafts, local captions and WhatsApp self-chat intake.
- Facebook/Instagram reconnection countdowns and automatic-renewal health alerts.
- Clear update-check results with Done/Retry/update actions and bounded parallel checks.
- Configurable 30-day history retention with pending/referenced media protection.
- Encrypted credential exports, backup/restore rehearsal and guarded maintenance/rollback.
- Universal Intel/Apple silicon installer with checksum and artifact validation.

Telegram integration is planned for release 2 (v2.0.0) and is excluded from release 1.
