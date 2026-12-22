# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Portable non-secret defaults. Saving does not clean data or alter reviewed plans."""
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/'lib'))
import pmlib
import operation_guard
import places
from telegram_settings import atomic_write,read_values
ROOT=Path(__file__).resolve().parent.parent
MODEL=re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}')


def status():
    env=read_values(ROOT/'.env')
    try:days=int(env.get('PM_RETENTION_DAYS','30'))
    except ValueError:days=30
    model=env.get('LOCAL_LLM_MODEL') or 'llama3.2:3b'
    models=[];ready=None
    try:
        code,response=pmlib.http('GET',env.get('OLLAMA_HOST_URL','http://localhost:11434').rstrip('/')+'/api/tags',timeout=2)
        if code==200 and isinstance(response,dict):
            models=[item.get('name') for item in response.get('models',[]) if isinstance(item,dict) and isinstance(item.get('name'),str) and MODEL.fullmatch(item['name'])]
            ready=model in models or model+':latest' in models
    except (pmlib.PMError,OSError):pass
    return {'configured':(ROOT/'.env').is_file(),'retention_days':days if days>=1 else 30,'final_tag':env.get('CAPTION_FINAL_TAG',''),'location_id':env.get('POST_LOCATION_ID',''),'threads_location_id':env.get('THREADS_LOCATION_ID',''),**places.book(env),'model':model,'models':models,'model_ready':ready}


def save(payload):
    days=payload.get('retention_days');model=payload.get('model');tag=payload.get('final_tag','')
    if type(days) is not int or not 1<=days<=3650:
        raise ValueError('Choose 1–3650 history days. / Elige de 1 a 3650 días de historial.')
    if not isinstance(model,str) or not MODEL.fullmatch(model):
        raise ValueError('Enter an installed Ollama model name. / Ingresa el nombre de un modelo instalado en Ollama.')
    if not isinstance(tag,str):raise ValueError('Enter one optional business hashtag. / Ingresa un hashtag opcional del negocio.')
    tag=pmlib.final_tag(tag)
    values={'PM_RETENTION_DAYS':days,'CAPTION_FINAL_TAG':tag,'LOCAL_LLM_MODEL':model}
    # Absent when an older window saves: leave the stored location alone.
    for field,key in (('location_id','POST_LOCATION_ID'),('threads_location_id','THREADS_LOCATION_ID')):
        if field in payload:values[key]=pmlib.location_id(payload[field])
    write(lambda env:values)
    return status()


def write(change):
    """Store the keys change(current .env values) returns, leaving every other line as it is."""
    path=ROOT/'.env'
    with operation_guard.maintenance(ROOT):
        if not path.is_file() or path.is_symlink():raise ValueError('Configure or restore this installation first. / Primero configura o restaura esta instalación.')
        content=path.read_text()
        for key,value in change(read_values(path)).items():
            content=re.sub(r'(?m)^\s*'+key+r'\s*=.*\n?','',content)
            content=content.rstrip()+'\n'+key+'='+str(value)+'\n'
        atomic_write(path,content)


def places_status():
    return places.book(read_values(ROOT/'.env'))


def _default(place):
    return {'POST_LOCATION_ID':place['id'],'THREADS_LOCATION_ID':place['threads_id']}


def place_save(payload):
    """Add a place, or replace the one under payload['key']. The default follows an edited place."""
    env=read_values(ROOT/'.env');previous=payload.get('key') or ''
    known=next((item for item in places.book(env)['places'] if item['key']==previous),None) if previous else None
    if previous and not known:raise ValueError('That place is no longer saved. / Ese lugar ya no está guardado.')
    payload=dict(payload);identifier=pmlib.location_id(payload.get('id'));page=None
    if identifier and (not known or known['id']!=identifier):
        page=places.check(pmlib.load_env(),identifier)
        if page and not page['has_address']:
            raise ValueError('That Facebook Page shows no address, so Meta would refuse it. Add its address on Facebook first. / Esa página de Facebook no muestra una dirección y Meta la rechazaría. Primero añade la dirección en Facebook.')
        if page:
            for field in ('name','address'):payload[field]=payload.get(field) or page[field]
            if payload.get('lat') is None:payload.update(lat=page['lat'],lon=page['lon'])
    place=places.clean(payload);key=places.key(place)
    def change(env):
        saved=places.load(env)
        if key!=previous and any(places.key(item)==key for item in saved):
            raise ValueError('That place is already saved. / Ese lugar ya está guardado.')
        position=next((index for index,item in enumerate(saved) if places.key(item)==previous),len(saved))
        saved[position:position+1]=[place]
        values={'POST_PLACES':places.encode(saved)}
        if previous and places.book(env)['default_place']==previous:values.update(_default(place))
        return values
    write(change)
    return dict(places_status(),saved=key,checked=bool(page))


def place_remove(payload):
    """Forget a place. If it was the default, new posts start without a location."""
    key=payload.get('key')
    def change(env):
        values={'POST_PLACES':places.encode([item for item in places.load(env) if places.key(item)!=key])}
        if key and places.book(env)['default_place']==key:values.update(_default({'id':'','threads_id':''}))
        return values
    write(change)
    return places_status()
