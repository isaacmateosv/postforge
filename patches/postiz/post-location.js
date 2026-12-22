// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// Location tags (docs/reconnect/location.md). Meta's publishing APIs accept one, but this Postiz build
// never sends it. PostForge stores settings.location_id on the post; these edits pass it on:
//   Instagram (connected through Facebook): location_id on the photo, reel or carousel container.
//   Facebook: place on /feed (text, link and photo posts).
//   Threads: location_id on the text, media or carousel container.
// Deliberately not sent where Meta doesn't document it: stories, carousel items, Facebook's /videos
// endpoint and graph.instagram.com. Without a location every request stays exactly as it was.
// A provider whose code changed is left whole and logged: Postiz still boots, without location tags.
const fs = require('node:fs');

function pmLocationId(settings) {
  const id = String(settings?.location_id ?? '').trim();
  return settings?.post_type !== 'story' && /^[0-9]{5,25}$/.test(id) ? id : '';
}

const EDITS = {
  instagram: [
    ['const isTrialReel = this.assetBoolean(firstPost.settings.is_trial_reel);',
     "$&\n        const pmLocation = type === 'graph.facebook.com' ? pmLocationId(firstPost.settings) : '';"],
    ['${trialParams}${audioConfiguration}',
     "$&${pmLocation && firstPost.media.length === 1 ? `&location_id=${pmLocation}` : ''}"],
    ["message: firstPost?.message || '',", '$&\n                    ...(pmLocation ? { pmLocation } : {}),'],
    [': ``}&access_token=${accessToken}`, {',
     ": ``}${pendingData.pmLocation ? `&location_id=${pendingData.pmLocation}` : ''}&access_token=${accessToken}`, {"],
  ],
  facebook: [
    [/message: firstPost\.message,(?=\s*published: true,)/g,
     '$&\n                    ...(pmLocationId(firstPost.settings) ? { place: pmLocationId(firstPost.settings) } : {}),'],
  ],
  threads: [
    ['async createSingleMediaContent(userId, accessToken, media, message, isCarouselItem = false, replyToId) {',
     "async createSingleMediaContent(userId, accessToken, media, message, isCarouselItem = false, replyToId, pmLocation = '') {"],
    ["...(isCarouselItem ? { is_carousel_item: 'true' } : {}),", '$&\n            ...(pmLocation ? { location_id: pmLocation } : {}),'],
    ['async createTextContent(userId, accessToken, message, replyToId, quoteId) {',
     "async createTextContent(userId, accessToken, message, replyToId, quoteId, pmLocation = '') {"],
    ["form.append('text', message);", "$&\n        if (pmLocation) {\n            form.append('location_id', pmLocation);\n        }"],
    ['this.createTextContent(userId, accessToken, firstPost.message)',
     'this.createTextContent(userId, accessToken, firstPost.message, undefined, undefined, pmLocationId(firstPost.settings))'],
    ['this.createSingleMediaContent(userId, accessToken, firstPost.media[0], firstPost.message, false)',
     'this.createSingleMediaContent(userId, accessToken, firstPost.media[0], firstPost.message, false, undefined, pmLocationId(firstPost.settings))'],
    ['message: firstPost.message,', '$&\n                        pmLocation: pmLocationId(firstPost.settings),'],
    ["children: (pendingData.childIds || []).join(','),", '$&\n                ...(pendingData.pmLocation ? { location_id: pendingData.pmLocation } : {}),'],
    // Meta refuses a login that asks for a permission the app lacks, so this one is opt-in.
    ["'threads_manage_insights',", "$&\n            ...(process.env.PM_THREADS_LOCATION === 'true' ? ['threads_location_tagging'] : []),"],
  ],
};

function patch(provider, source) {
  if (source.includes('function pmLocationId(')) return source;
  for (const [anchor, replacement] of EDITS[provider]) {
    const found = typeof anchor === 'string' ? source.split(anchor).length - 1 : (source.match(anchor) || []).length;
    if (found !== 1) throw new Error(`expected 1 match, found ${found}: ${String(anchor).slice(0, 60)}`);
    source = source.replace(anchor, typeof anchor === 'string'
      ? () => (replacement.startsWith('$&') ? anchor + replacement.slice(2) : replacement)
      : match => match + replacement.slice(2));
  }
  return source + '\n' + pmLocationId.toString() + '\n';
}

if (require.main === module) {
  for (const provider of Object.keys(EDITS)) {
    try {
      const outputs = ['backend', 'orchestrator'].map(app => {
        const file = `/app/apps/${app}/dist/libraries/nestjs-libraries/src/integrations/social/${provider}.provider.js`;
        return [file, patch(provider, fs.readFileSync(file, 'utf8'))];
      });
      for (const [file, text] of outputs) fs.writeFileSync(file, text);
      console.log(`[pm-patch] ${provider} location: applied`);
    } catch (error) {
      console.log(`[pm-patch] ${provider} location: NOT applied (image changed?): ${error.message}`);
    }
  }
}
module.exports = { patch, pmLocationId };
