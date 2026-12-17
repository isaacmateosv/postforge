// Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
// SPDX-License-Identifier: GPL-3.0-or-later
// See COPYRIGHT and LICENSE for copying terms and the no-warranty notice.
// Backport of Baileys 7.2.0's companion_reg_refresh handling (WhiskeySockets/Baileys#3020) to the
// Baileys 7.0.0-rc.9 bundled in the pinned Evolution API v2.3.7 image.
//
// Since late July 2026, after a phone scans the pairing QR, WhatsApp retires the companion's
// registration material with a <notification type="companion_reg_refresh">. rc.9 ignores it, so the
// QR keeps advertising the retired adv secret and the phone reports "Couldn't link device".
// Upstream's fix, ported here: on that notification (only while unpaired), rotate the adv secret,
// publish it through creds.update (Evolution saves creds on that event) and re-render the QR on
// screen with the same ref and the new secret.
//
// Every boot patches the image's original file (kept next to it as .pm-orig). If rc.9's code is
// not exactly as expected, nothing is written and Evolution boots unchanged (exit 0).
const fs = require('fs');
const FILE = process.env.PM_BAILEYS_SOCKET_FILE || '/evolution/node_modules/baileys/lib/Socket/socket.js';
const MARK = '/*pm-baileys-pairing*/';

const edits = [
  ['    let qrTimer;\n',
   '    let qrTimer;\n    let pmRefreshPairingQR;' + MARK + '\n'],
  ['    const end = (error) => {\n',
   '    const end = (error) => {\n        pmRefreshPairingQR = undefined;\n'],
  ['        const advB64 = creds.advSecretKey;\n',
   '        let pmCurrentRef;\n' +
   '        // read per render: companion_reg_refresh rotates the adv secret while a QR is shown\n' +
   "        const pmRenderQR = (ref) => { ev.emit('connection.update', { qr: [ref, noiseKeyB64, identityKeyB64, creds.advSecretKey].join(',') }); };\n" +
   '        pmRefreshPairingQR = () => { if (pmCurrentRef && ws.isOpen) pmRenderQR(pmCurrentRef); };\n'],
  ["            const ref = refNode.content.toString('utf-8');\n" +
   "            const qr = [ref, noiseKeyB64, identityKeyB64, advB64].join(',');\n" +
   "            ev.emit('connection.update', { qr });\n",
   "            pmCurrentRef = refNode.content.toString('utf-8');\n" +
   '            pmRenderQR(pmCurrentRef);\n'],
  ['    // device paired for the first time\n',
   "    ws.on('CB:notification,type:companion_reg_refresh', (node) => {\n" +
   "        if (!getBinaryNodeChild(node, 'companion_reg_refresh') && !getBinaryNodeChild(node, 'pair-device-rotate-qr')) {\n" +
   "            console.log('[pm-patch] companion_reg_refresh without an expected child, ignored');\n" +
   '            return;\n' +
   '        }\n' +
   '        // a paired session, or a pending pairing-code link, is verified against the current secret\n' +
   '        if (creds.me) {\n' +
   "            console.log('[pm-patch] companion_reg_refresh ignored: pairing already completed or in progress');\n" +
   '            return;\n' +
   '        }\n' +
   "        creds.advSecretKey = randomBytes(32).toString('base64');\n" +
   "        ev.emit('creds.update', { advSecretKey: creds.advSecretKey });\n" +
   "        // Baileys' own logger runs at LOG_BAILEYS=error under Evolution; keep this visible.\n" +
   "        console.log('[pm-patch] companion_reg_refresh: rotated the pairing secret; scan the refreshed QR');\n" +
   '        pmRefreshPairingQR?.();\n' +
   '    });\n' +
   '    // device paired for the first time\n'],
];

function patch(source) {
  if (source.includes(MARK)) return source;
  let result = source;
  for (const [from, to] of edits) {
    const at = result.indexOf(from);
    if (at < 0 || result.indexOf(from, at + 1) >= 0) throw new Error('Unrecognized Baileys socket.js');
    result = result.slice(0, at) + to + result.slice(at + from.length);
  }
  return result;
}

if (require.main === module) {
  try {
    const orig = FILE + '.pm-orig';
    if (!fs.existsSync(orig)) fs.copyFileSync(FILE, orig);
    const source = fs.readFileSync(orig, 'utf8');
    // Baileys 7.2.0 and later (Evolution 2.4+) handle companion_reg_refresh themselves.
    if (!source.includes(MARK) && source.includes('companion_reg_refresh')) {
      console.log('[pm-patch] baileys pairing: native in this Baileys version');
    } else {
      fs.writeFileSync(FILE, patch(source));
      console.log('[pm-patch] baileys pairing (companion_reg_refresh): applied');
    }
  } catch (error) {
    console.warn('[pm-patch] baileys pairing: skipped (' + error.message + ')');
  }
}
module.exports = { patch };
