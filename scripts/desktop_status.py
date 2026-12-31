# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only desktop overview and explicit, in-window WhatsApp pairing."""
import base64
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

import pmlib


def activation_required(code, body):
    """Evolution 2.4+ answers its API with LICENSE_REQUIRED until its free account is activated."""
    return code in (402, 403, 503) and 'LICENSE_REQUIRED' in (body if isinstance(body, str) else json.dumps(body))


def whatsapp(env, connect=False):
    instance = quote(env.get('WA_INSTANCE', 'status-engine'), safe='')
    headers = {'apikey': env.get('AUTHENTICATION_API_KEY', '')}
    code, body = pmlib.http('GET', 'http://localhost:8080/instance/connectionState/' + instance, headers, timeout=4)
    if activation_required(code, body):
        return {'connected': False, 'state': 'activation_required'}
    state = (body.get('instance') or {}).get('state') if isinstance(body, dict) else None
    if state == 'open':
        return dict({'connected': True, 'state': 'open'}, **whatsapp_identity(env, instance, headers))
    if code in (200, 404) and not state:  # Evolution knows a parked instance by name but gives it no state
        import whatsapp_move
        moved = whatsapp_move.parked(env)
        if moved is not None:
            if connect:
                raise pmlib.PMError('This WhatsApp was moved to another computer. Use it here again before linking a phone. / Este WhatsApp se trasladó a otro computador. Vuelve a usarlo aquí antes de vincular un teléfono.')
            return {'connected': False, 'state': 'moved', 'moved_at': moved}
    if not connect:
        return {'connected': False, 'state': state or 'unavailable'}
    if code == 404:
        code, body = pmlib.http('POST', 'http://localhost:8080/instance/create', headers,
                              body={'instanceName': env.get('WA_INSTANCE', 'status-engine'), 'integration': 'WHATSAPP-BAILEYS', 'qrcode': True}, timeout=15)
    else:
        code, body = pmlib.http('GET', 'http://localhost:8080/instance/connect/' + instance, headers, timeout=15)
    qr = (body.get('qrcode') or body) if isinstance(body, dict) else {}
    value = qr.get('base64', '')
    try:
        raw = base64.b64decode(value.split(',')[-1], validate=True)
        if not raw.startswith(b'\x89PNG\r\n\x1a\n') or len(raw) > 300000:
            raise ValueError
    except (ValueError, TypeError):
        raise pmlib.PMError('A QR code is not ready. Check Evolution and try again. / El QR aún no está listo. Revisa Evolution y vuelve a intentar.') from None
    return {'connected': False, 'state': 'pairing', 'qr': 'data:image/png;base64,' + base64.b64encode(raw).decode()}


def whatsapp_identity(env, instance, headers):
    """The linked phone number and profile name, so the operator can see which account is in use."""
    code, body = pmlib.http('GET', 'http://localhost:8080/instance/fetchInstances?instanceName=' + instance, headers, timeout=4)
    item = (body[0] if isinstance(body, list) and body else body) if code == 200 else None
    if not isinstance(item, dict):
        return {}
    digits = str(item.get('ownerJid') or '').split('@')[0].split(':')[0]
    name = str(item.get('profileName') or '').strip()[:80]
    return {'number': '+' + digits if digits.isdigit() and 6 <= len(digits) <= 15 else None, 'profile_name': name or None}


def whatsapp_use_here(env, payload):
    """Undo a move that was never completed: this computer uses its WhatsApp session again."""
    if payload.get('confirmed') is not True:
        raise ValueError('Confirm that no other computer uses this WhatsApp. / Confirma que ningún otro computador usa este WhatsApp.')
    import operation_guard
    import whatsapp_move
    with operation_guard.maintenance(pmlib.ROOT):
        whatsapp_move.unpark(env)
    return {'restored': True}


def whatsapp_logout(env, payload):
    """Unlink the phone from Evolution so another number can be enrolled with a fresh QR."""
    if payload.get('confirmed') is not True:
        raise ValueError('Review and confirm unlinking WhatsApp. / Revisa y confirma la desvinculación de WhatsApp.')
    import operation_guard
    try:
        operation_guard.assert_idle(pmlib.ROOT)
    except ValueError as error:
        raise pmlib.PMError(str(error)) from None
    instance = quote(env.get('WA_INSTANCE', 'status-engine'), safe='')
    headers = {'apikey': env.get('AUTHENTICATION_API_KEY', '')}
    code, _ = pmlib.http('DELETE', 'http://localhost:8080/instance/logout/' + instance, headers, timeout=15)
    if code not in (200, 201, 404):
        # A half-closed session cannot log out; removing the instance also clears it.
        try:
            keep_audience(env)
        except (pmlib.PMError, OSError, ValueError) as error:
            print('WhatsApp audience could not be kept before unlinking (%s).' % type(error).__name__, file=sys.stderr)
        code, _ = pmlib.http('DELETE', 'http://localhost:8080/instance/delete/' + instance, headers, timeout=15)
        if code not in (200, 201, 404):
            raise pmlib.PMError('Evolution could not unlink WhatsApp. Check that services are running. / Evolution no pudo desvincular WhatsApp. Revisa que los servicios estén en ejecución.')
    return whatsapp(env)


# Removing the Evolution instance cascades to its contacts, which are the "all contacts" Status
# audience. They are kept privately for the same number to get back when it links again; another
# number never inherits them, and the file is removed either way.
AUDIENCE_CARRYOVER = 'whatsapp-audience-carryover.json'


def _digits(value):
    return re.sub(r'\D', '', str(value or '').split('@')[0].split(':')[0])


def _instance_name(env):
    return "'" + env.get('WA_INSTANCE', 'status-engine').replace("'", "''") + "'"


def audience_snapshot(env):
    """The linked number and its WhatsApp contacts (the "all contacts" Status audience), or {}."""
    rows = pmlib.psql(
        "SELECT json_build_object('owner', i.\"ownerJid\", 'contacts', coalesce((SELECT json_agg(json_build_object("
        "'jid', c.\"remoteJid\", 'name', c.\"pushName\")) FROM evolution.\"Contact\" c WHERE c.\"instanceId\"=i.id "
        "AND c.\"remoteJid\" LIKE '%@s.whatsapp.net'), '[]'::json))::text "
        "FROM evolution.\"Instance\" i WHERE i.name=" + _instance_name(env), env)
    kept = json.loads(rows[0][0]) if rows and rows[0] else {}
    if not _digits(kept.get('owner')) or not kept.get('contacts'):
        return {}
    return {'owner': _digits(kept['owner']), 'contacts': kept['contacts']}


def valid_audience(kept):
    """A carried audience as stored in a backup, reduced to a number and contact JIDs; None if unusable."""
    if not isinstance(kept, dict) or not re.fullmatch(r'[0-9]{6,15}', str(kept.get('owner') or '')):
        return None
    contacts = kept.get('contacts')
    if not isinstance(contacts, list) or len(contacts) > 200000:
        return None
    clean = [{'jid': item['jid'], 'name': item['name'][:200] if isinstance(item.get('name'), str) else None}
             for item in contacts if isinstance(item, dict) and isinstance(item.get('jid'), str)
             and re.fullmatch(r'[0-9]{5,20}@s\.whatsapp\.net', item['jid'])]
    return {'owner': kept['owner'], 'contacts': clean} if clean else None


def save_carryover(kept):
    path = Path(pmlib.RUN_DIR) / AUDIENCE_CARRYOVER
    path.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as handle:
        json.dump(kept, handle)
    return len(kept['contacts'])


def keep_audience(env):
    kept = audience_snapshot(env)
    return save_carryover(kept) if kept else 0


def restore_audience(env, number):
    """After linking: give a returning number its kept audience back. Returns how many were added."""
    path = Path(pmlib.RUN_DIR) / AUDIENCE_CARRYOVER
    if not path.exists():
        return 0
    try:
        kept = json.loads(path.read_text())
    except (OSError, ValueError):
        kept = {}
    if not kept.get('owner') or kept.get('owner') != _digits(number):
        path.unlink(missing_ok=True)
        return 0
    contacts = json.dumps(kept.get('contacts') or []).replace("'", "''")
    rows = pmlib.psql(
        "WITH added AS (INSERT INTO evolution.\"Contact\" (id, \"remoteJid\", \"pushName\", \"createdAt\", \"updatedAt\", \"instanceId\") "
        "SELECT gen_random_uuid()::text, x.jid, x.name, now(), now(), i.id "
        "FROM evolution.\"Instance\" i, json_to_recordset('" + contacts + "'::json) AS x(jid text, name text) "
        "WHERE i.name=" + _instance_name(env) + " AND x.jid LIKE '%@s.whatsapp.net' ON CONFLICT DO NOTHING RETURNING 1) "
        "SELECT count(*) FROM added", env)
    path.unlink(missing_ok=True)
    return int(rows[0][0]) if rows and rows[0] else 0


def restore_audience_now(env):
    """After a backup restore where the kept number is already linked: add its contacts right away."""
    path = Path(pmlib.RUN_DIR) / AUDIENCE_CARRYOVER
    try:
        kept = json.loads(path.read_text())
    except (OSError, ValueError):
        return 0
    rows = pmlib.psql('SELECT "ownerJid" FROM evolution."Instance" WHERE name=' + _instance_name(env), env)
    owner = _digits(rows[0][0]) if rows and rows[0] else ''
    return restore_audience(env, owner) if owner and owner == kept.get('owner') else 0


def dashboard(env):
    import telegram_settings
    result = {'timezone': env.get('PM_TIMEZONE', 'America/Guayaquil'), 'available': False, 'postiz_online': False, 'drafts': 0, 'queue': 0, 'next': None, 'posts': [], 'telegram': telegram_settings.status()}
    try:
        client = pmlib.Postiz(env)
        org = "'" + client.org_id.replace("'", "''") + "'"
        rows = pmlib.psql('''SELECT json_build_object(
            'drafts', (SELECT count(*) FROM "Post" WHERE "organizationId"=''' + org + ''' AND state='DRAFT' AND "deletedAt" IS NULL AND "parentPostId" IS NULL),
            'queue', (SELECT count(*) FROM "Post" WHERE "organizationId"=''' + org + ''' AND state='QUEUE' AND "deletedAt" IS NULL AND "parentPostId" IS NULL),
            'next', (SELECT min("publishDate") FROM "Post" WHERE "organizationId"=''' + org + ''' AND state='QUEUE' AND "deletedAt" IS NULL),
            'posts', coalesce((SELECT json_agg(x) FROM (
              SELECT p.id, p.state, p."publishDate" AS at, i."providerIdentifier" AS network,
                     coalesce(i."customName",i.name) AS channel,
                     left(regexp_replace(p.content, '<[^>]*>', ' ', 'g'),160) AS text
              FROM "Post" p JOIN "Integration" i ON i.id=p."integrationId"
              WHERE p."organizationId"=''' + org + ''' AND p."deletedAt" IS NULL AND p."parentPostId" IS NULL
              AND p.state IN ('DRAFT','QUEUE','ERROR') ORDER BY p."createdAt" DESC,p.id DESC LIMIT 40) x), '[]'::json))::jsonb::text''', env)
        result.update(json.loads(rows[0][0]), available=True)
        for post in result["posts"]:
            post["text"] = html.unescape(post.get("text") or "")
    except (pmlib.PMError, OSError, ValueError, IndexError):
        pass
    try:
        code, _ = pmlib.http('GET', env.get('POSTIZ_LOCAL_URL', 'http://localhost:4200').rstrip('/') + '/api/', timeout=2)
        result['postiz_online'] = 200 <= code < 300 or code in (401, 403)
    except (pmlib.PMError, OSError):
        pass
    try:
        result['whatsapp'] = whatsapp(env)
    except (pmlib.PMError, OSError):
        result['whatsapp'] = {'connected': False, 'state': 'unavailable'}
    import whatsapp_pending
    with whatsapp_pending._queue_lock():
        result['status_items'] = [{'id': item['id'], 'caption': item.get('caption',''), 'when': item.get('when'),
                                   'status': item.get('status'), 'approved': bool(item.get('approved')),
                                   'media': [Path(file).name for file in item.get('media',[])],
                                   'background': item.get('background','#128C7E'),
                                   'audience':item.get('audience',env.get('WA_STATUS_AUDIENCE','all')),
                                   'recipient_count':len([p for p in item.get('recipients',env.get('WA_TEST_RECIPIENTS','')).split(',') if p]),
                                   'delivery_part':item.get('delivery_part'),'delivery_parts':item.get('delivery_parts'),'completed_parts':item.get('completed_parts',0),
                                   'review_reason':item.get('review_reason'),'review_detail':item.get('review_detail','')}
                                  for item in whatsapp_pending._read() if item.get('status') in ('pending','needs_review','sending')]
    return result


def receipts(env, payload=None):
    """Five rows per page; date/type filters; no recipient identities returned."""
    import broadcast_story
    payload=payload or {}
    page=payload.get('page',0);period=payload.get('period','30');kind=payload.get('kind','all')
    if type(page) is not int or not 0<=page<=10000 or period not in ('7','30','all') or kind not in ('all','video','image','text'):
        raise pmlib.PMError('Choose valid history filters. / Elige filtros válidos para el historial.')
    instance="'"+env.get('WA_INSTANCE','status-engine').replace("'","''")+"'"
    count='(SELECT count(DISTINCT u.participant) FROM evolution."MessageUpdate" u WHERE u."messageId"=m.id AND u.participant IS DISTINCT FROM i."ownerJid"%s)'
    where='i.name='+instance+" AND m.key->>'remoteJid'='status@broadcast' AND (m.key->>'fromMe')::boolean"
    if period!='all':where+=' AND m."messageTimestamp">=extract(epoch FROM now()-interval \''+period+' days\')'
    if kind!='all':where+=' AND m."messageType" '+({'video':"='videoMessage'",'image':"='imageMessage'",'text':"IN ('conversation','extendedTextMessage')"}[kind])
    sql='SELECT jsonb_build_object(\'at\',m."messageTimestamp",\'kind\',m."messageType",\'received\','+count%''+',\'viewed\','+count%" AND u.status='READ'"+',\'text\',left('+broadcast_story.STATUS_TEXT_SQL+',160))::text FROM evolution."Message" m JOIN evolution."Instance" i ON i.id=m."instanceId" WHERE '+where+' ORDER BY m."messageTimestamp" DESC,m.id DESC LIMIT 6 OFFSET '+str(page*5)
    rows=[json.loads(row[0]) for row in pmlib.psql(sql,env)]
    for item in rows:
        if int(item['at'])<broadcast_story.RECEIPTS_SINCE:item.update(received=None,viewed=None)
    return {'items':rows[:5],'page':page,'has_more':len(rows)>5}


# Where each network's own sign-in lives. A link from anywhere else is never opened.
LOGIN_HOSTS={'facebook':('www.facebook.com',),'instagram':('www.facebook.com',),'instagram-standalone':('www.instagram.com',),
             'threads':('www.threads.net','www.threads.com','threads.net'),'youtube':('accounts.google.com',),'tiktok':('www.tiktok.com',)}
EXPIRY_NOTICE_DAYS=14


def reconnect_link(env,payload):
    """The network's sign-in page for one connected account, made by this installation's own Postiz.

    Postiz builds it from this installation's public address and app keys, keeps it valid for an hour, and only
    accepts the account the channel already uses. Nothing changes until the person finishes signing in."""
    import network_settings
    from urllib.parse import urlsplit
    identifier=str(payload.get('id') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',identifier):raise pmlib.PMError('Choose a connected account. / Elige una cuenta conectada.')
    client=pmlib.Postiz(env);quoted=lambda value:"'"+value.replace("'","''")+"'"
    rows=pmlib.psql('SELECT jsonb_build_object(\'network\',"providerIdentifier",\'account\',"internalId")::text FROM "Integration" WHERE id='
                    +quoted(identifier)+' AND "organizationId"='+quoted(client.org_id)+' AND "deletedAt" IS NULL',env)
    if not rows:raise pmlib.PMError('That account is no longer in Postiz. Check connections again. / Esa cuenta ya no está en Postiz. Revisa las conexiones otra vez.')
    channel=json.loads(rows[0][0]);network=channel['network']
    if network not in LOGIN_HOSTS:raise pmlib.PMError('Reconnect this network from Postiz. / Reconecta esta red desde Postiz.')
    access=network_settings.status(check=True,force=True)
    if not access.get('reachable') or access.get('needs_sync'):
        raise pmlib.PMError("Postiz's public link is not ready, and the sign-in returns through it. Check Postiz Link & Access, then try again. / El enlace público de Postiz no está listo y el inicio de sesión vuelve por ahí. Revisa Enlace y acceso de Postiz y vuelve a intentar.")
    code,body=pmlib.http('GET',client.base+'/social/'+quote(network,safe='')+'?refresh='+quote(str(channel['account']),safe=''),{'Authorization':client._key},timeout=30)
    url=body.get('url') if code==200 and isinstance(body,dict) else None
    try:parts=urlsplit(url or '')
    except ValueError:parts=urlsplit('')
    if parts.scheme!='https' or parts.netloc not in LOGIN_HOSTS[network]:
        raise pmlib.PMError('Postiz could not prepare the sign-in. Check that this network\'s app keys are configured. / Postiz no pudo preparar el inicio de sesión. Revisa que las claves de la app de esta red estén configuradas.')
    return {'url':url,'network':network}


def connections(env, renew=False):
    from datetime import datetime,timezone
    client=pmlib.Postiz(env);org="'"+client.org_id.replace("'","''")+"'"
    sql='''SELECT jsonb_build_object('id',i.id,'name',coalesce(i."customName",i.name),'network',i."providerIdentifier",
      'disabled',i.disabled,'refresh_needed',i."refreshNeeded",'has_token',length(coalesce(i.token,''))>0,
      'can_renew',length(coalesce(i."refreshToken",''))>0,'expires',i."tokenExpiration",'updated',i."updatedAt",
      'auth_error',(SELECT max(p."updatedAt") FROM "Post" p WHERE p."integrationId"=i.id AND p.state='ERROR' AND p.error LIKE '%refresh_token%'))::text
      FROM "Integration" i WHERE i."organizationId"='''+org+''' AND i."deletedAt" IS NULL ORDER BY i."providerIdentifier"'''
    result=[];expired=[];now=datetime.now(timezone.utc)
    def date(value):
        if not value:return None
        value=re.sub(r'\.(\d{1,5})(?=[+-]|$)',lambda m:'.'+m.group(1).ljust(6,'0'),value.replace('Z','+00:00'))
        parsed=datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    for row in pmlib.psql(sql,env):
        item=json.loads(row[0]);item['can_renew']=bool(item['can_renew'] and item['network'] in ('youtube','tiktok','threads'));expiry=date(item.get('expires'));updated=date(item.get('updated'));error=date(item.get('auth_error'))
        state='connected'
        if item['refresh_needed'] or not item['has_token'] or (error and (not updated or error>=updated)):state='reconnect'
        elif item['disabled']:state='paused'
        elif expiry and expiry<=now:state='renewal' if item['can_renew'] else 'reconnect'
        if state=='renewal' and item.get('id'):expired.append(item['id'])
        days=(expiry-now).days if expiry and not item['can_renew'] and state=='connected' else None
        result.append({key:item.get(key) for key in ('id','name','network','expires','updated')}|{'state':state,'can_renew':item['can_renew'],
            'days_left':days if days is not None and days<=EXPIRY_NOTICE_DAYS else None,'direct_login':item['network'] in LOGIN_HOSTS})
    if renew and expired:
        from concurrent.futures import ThreadPoolExecutor
        def check(identifier):
            try:
                code,_=pmlib.http('GET',client.base+'/analytics/'+quote(identifier,safe='')+'?date=1',{'Authorization':client._key},timeout=30)
                return code
            except (pmlib.PMError,OSError):return None
        with ThreadPoolExecutor(max_workers=2) as pool:codes=list(pool.map(check,expired))
        # Read persisted state after the provider refresh. HTTP 200 alone does
        # not prove renewal succeeded; Postiz can return an empty result.
        refreshed=connections(env)
        refreshed["checks_incomplete"]=any(code!=200 for code in codes)
        return refreshed
    return {'items':result,'checked_at':now.isoformat()}
