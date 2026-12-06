"""Comprobar canales sin publicar ni consumir cuota de escritura."""
import sys,os,json
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))  # NUEVO: para reutilizar la validacion del servidor
from servidor.logica import validar_lectura  # NUEVO: mismas reglas que aplica el dashboard
ruta_config=ROOT/'config.local.json'  # NUEVO: antes se llamaba 'p' y luego se reutilizaba para otra cosa
if not ruta_config.exists():sys.exit('Copia config.example.json a config.local.json y configura los dos canales')
c=json.loads(ruta_config.read_text(encoding='utf-8-sig'))  # NUEVO: utf-8-sig acepta el BOM de Windows
for source in ('arduino','wokwi'):
    x=c['thingspeak'][source]
    cid=int(x.get('channel_id',0))
    if not cid:
        print('[PENDIENTE]',source,'canal sin ID');continue
    query={'results':1}
    if x.get('read_api_key'):query['api_key']=x['read_api_key']
    url='https://api.thingspeak.com/channels/{}/feeds.json?{}'.format(cid,urlencode(query))
    try:
        with urlopen(url,timeout=10) as r:
            respuesta=json.loads(r.read(15000).decode())  # NUEVO: nombre propio (antes reutilizaba 'p')
        if not isinstance(respuesta,dict):  # NUEVO: ThingSpeak devuelve -1 si el canal o la clave no valen
            print('[ERROR]',source,'respuesta inesperada: revisa channel_id y read_api_key');continue  # NUEVO
        feeds=respuesta.get('feeds',[])
        print('[OK]',source,'ID',cid,'entradas visibles',len(feeds))
        if feeds:
            print(' Ultima:',feeds[-1].get('created_at'),'entry',feeds[-1].get('entry_id'))
            try:  # NUEVO: ¿la aceptaria el dashboard?
                d=validar_lectura(feeds[-1],source)  # NUEVO
                print(' Formato valido: glucosa={} ({}) bacterias={} ({}) alerta={} estado={}'.format(  # 5-dic: field1-field5
                    d['glucosa'],d['estado_glucosa'],d['bacterias'],d['estado_bacterias'],
                    'SI' if d['alerta'] else 'NO',d['estado']))
            except ValueError as err:  # NUEVO
                print(' [AVISO] El dashboard RECHAZARIA esta entrada:',err)  # NUEVO
    except (HTTPError,URLError,OSError,ValueError) as err:
        print('[ERROR]',source,err)
