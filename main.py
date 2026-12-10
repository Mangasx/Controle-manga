"""Controle universal para Smart TV via Wi-Fi.

Instalar:  pip install websocket-client
Android TV / Google TV (opcional):  pip install androidtvremote2
Rodar:     python controle_universal.py
Abrir no navegador do celular:  http://127.0.0.1:8000
"""
import asyncio, base64, json, os, ssl, threading, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG = "controle.json"
cfg = {"marca": "roku", "ip": ""}
if os.path.exists(CONFIG):
    with open(CONFIG) as f:
        cfg.update(json.load(f))


def salvar():
    with open(CONFIG, "w") as f:
        json.dump(cfg, f)


# Ordem das teclas usada nas tabelas abaixo
TECLAS = "power home back up down left right ok volup voldown mute chup chdown".split()
ROKU = dict(zip(TECLAS, "Power Home Back Up Down Left Right Select VolumeUp VolumeDown VolumeMute ChannelUp ChannelDown".split()))
SAMSUNG = dict(zip(TECLAS, "POWER HOME RETURN UP DOWN LEFT RIGHT ENTER VOLUP VOLDOWN MUTE CHUP CHDOWN".split()))
LG = dict(zip(TECLAS, "- HOME BACK UP DOWN LEFT RIGHT ENTER VOLUMEUP VOLUMEDOWN MUTE CHANNELUP CHANNELDOWN".split()))
ANDROID = dict(zip(TECLAS, "POWER HOME BACK DPAD_UP DPAD_DOWN DPAD_LEFT DPAD_RIGHT DPAD_CENTER VOLUME_UP VOLUME_DOWN VOLUME_MUTE CHANNEL_UP CHANNEL_DOWN".split()))


def abrir_ws(url):
    import websocket
    return websocket.create_connection(url, timeout=30, sslopt={"cert_reqs": ssl.CERT_NONE})


def roku(tecla, texto=None):
    if texto:
        nomes = ["Lit_" + urllib.parse.quote(c, safe="") for c in texto]
    else:
        nomes = [{"apagar": "Backspace", "desligar": "PowerOff"}.get(tecla) or ROKU[tecla]]
    for nome in nomes:
        url = f"http://{cfg['ip']}:8060/keypress/{nome}"
        urllib.request.urlopen(urllib.request.Request(url, data=b""), timeout=5).close()


def samsung(tecla, texto=None):
    if tecla == "apagar":
        raise RuntimeError("Na Samsung, apague pelo teclado da tela da TV.")
    nome = base64.b64encode(b"Controle Universal").decode()
    chave = "samsung_" + cfg["ip"]
    url = f"wss://{cfg['ip']}:8002/api/v2/channels/samsung.remote.control?name={nome}"
    if cfg.get(chave):
        url += "&token=" + cfg[chave]
    ws = abrir_ws(url)
    try:
        ola = json.loads(ws.recv())
        if ola.get("event") != "ms.channel.connect":
            raise RuntimeError("Aceite a conexão na tela da TV e tente de novo.")
        token = ola.get("data", {}).get("token")
        if token:
            cfg[chave] = token
            salvar()
        if texto:
            params = {"Cmd": base64.b64encode(texto.encode()).decode(),
                      "DataOfCmd": "base64", "TypeOfRemote": "SendInputString"}
        else:
            params = {"Cmd": "Click", "DataOfCmd": "KEY_" + ("POWER" if tecla == "desligar" else SAMSUNG[tecla]),
                      "Option": "false", "TypeOfRemote": "SendRemoteKey"}
        ws.send(json.dumps({"method": "ms.remote.control", "params": params}))
        time.sleep(0.3)
    finally:
        ws.close()


def lg(tecla, texto=None):
    chave = "lg_" + cfg["ip"]
    ws = abrir_ws(f"wss://{cfg['ip']}:3001")
    try:
        dados = {"pairingType": "PROMPT", "manifest": {"manifestVersion": 1, "permissions": [
            "CONTROL_POWER", "CONTROL_AUDIO", "CONTROL_INPUT_TV", "CONTROL_MOUSE_AND_KEYBOARD",
            "CONTROL_INPUT_TEXT", "READ_INPUT_DEVICE_LIST"]}}
        if cfg.get(chave):
            dados["client-key"] = cfg[chave]
        ws.send(json.dumps({"type": "register", "id": "reg", "payload": dados}))
        while True:  # espera a pessoa aceitar na TV
            r = json.loads(ws.recv())
            if r.get("type") == "registered":
                cfg[chave] = r["payload"]["client-key"]
                salvar()
                break
            if r.get("type") == "error":
                raise RuntimeError("A TV recusou o pareamento.")
        dados_cmd = {}
        if texto:
            uri, dados_cmd = "ssap://com.webos.service.ime/insertText", {"text": texto, "replace": 0}
        elif tecla == "apagar":
            uri, dados_cmd = "ssap://com.webos.service.ime/deleteCharacters", {"count": 1}
        elif tecla in ("power", "desligar"):
            uri = "ssap://system/turnOff"
        else:
            uri = "ssap://com.webos.service.networkinput/getPointerInputSocket"
        ws.send(json.dumps({"type": "request", "id": "cmd", "uri": uri, "payload": dados_cmd}))
        r = json.loads(ws.recv())
        if r.get("type") == "error":
            raise RuntimeError(r.get("error", "A TV recusou o comando."))
        if "socketPath" in r.get("payload", {}):
            botoes = abrir_ws(r["payload"]["socketPath"])
            botoes.send(f"type:button\nname:{LG[tecla]}\n\n")
            time.sleep(0.2)
            botoes.close()
    finally:
        ws.close()


# Android TV usa uma biblioteca assíncrona, que roda em uma thread própria
loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()
atv = {}


def rodar(coro):
    return asyncio.run_coroutine_threadsafe(coro, loop).result(30)


async def criar_atv():
    from androidtvremote2 import AndroidTVRemote
    tv = AndroidTVRemote("Controle Universal", "atv_cert.pem", "atv_key.pem", cfg["ip"])
    await tv.async_generate_cert_if_missing()
    return tv


async def enviar_atv(tecla, texto):
    if texto:
        atv["tv"].send_text(texto)
    else:
        atv["tv"].send_key_command({"apagar": "DEL", "desligar": "SLEEP"}.get(tecla) or ANDROID[tecla])


def android(tecla, texto=None):
    if atv.get("ip") != cfg["ip"]:
        tv = rodar(criar_atv())
        rodar(tv.async_connect())
        atv.update(tv=tv, ip=cfg["ip"])
    try:
        rodar(enviar_atv(tecla, texto))
    except Exception:
        atv.clear()
        raise


def parear_android(codigo):
    if not codigo:
        atv["par"] = rodar(criar_atv())
        rodar(atv["par"].async_start_pairing())
        return "Digite o código que apareceu na TV e toque em Parear."
    rodar(atv["par"].async_finish_pairing(codigo))
    return "TV pareada."


DRIVERS = {"roku": roku, "samsung": samsung, "lg": lg, "android": android}

PAGINA = """<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Manga Controle Universal 1.0</title>
<style>
:root{color-scheme:light dark}
body{font-family:system-ui,sans-serif;background:linear-gradient(160deg,#38bdf8,#2563eb 22%,#4f46e5 52%,#7c3aed 75%,#4c1d95);min-height:100vh;box-sizing:border-box;color:#262033;margin:0;padding:14px}
main{max-width:310px;margin:auto;background:#fff;padding:18px;border-radius:36px}
header{text-align:center}
h1 small{display:block;font-size:15px;letter-spacing:0;color:#7c6ee6}
h1{font-size:25px;margin:8px 0 14px;letter-spacing:-.5px}
.g{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}
button,select,input{font:inherit;font-weight:600;min-height:52px;border-radius:26px;border:0;background:#ecebff;color:#262033;width:100%;box-sizing:border-box;padding:0 14px}
button:active{transform:scale(.94);background:#d4d0ff}
#ok,#power,.acao{background:linear-gradient(45deg,#2563eb,#4f46e5,#7c3aed);color:#fff}
#ok{border-radius:50%}
p{min-height:3em;text-align:center;font-size:14px}
@media(prefers-color-scheme:dark){main{background:#17131f;color:#fff}button,select,input{background:#2b2437;color:#fff}}
</style>
<main>
<header><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="170" height="170" role="img" aria-label="Logo: gato de óculos com sinal Wi-Fi">
<defs><linearGradient id="g" x1="0" y1="1" x2="1" y2="0"><stop stop-color="#2563eb"/><stop offset="1" stop-color="#7c3aed"/></linearGradient></defs>
<rect width="200" height="200" rx="48" fill="url(#g)"/>
<g fill="none" stroke="#38e1ff" stroke-width="8" stroke-linecap="round"><path d="M70 44q30-28 60 0M84 60q16-14 32 0"/></g>
<path d="M44 124L40 52L78 78Q100 70 122 78L160 52L156 124Q154 176 100 176T44 124Z" fill="#fff"/>
<path d="M50 70l4 28 16-14ZM150 70l-4 28-16-14Z" fill="#c4b5fd"/>
<path d="M54 106H146L141 128Q137 140 122 138Q108 136 105 118H95Q92 136 78 138Q63 140 59 128Z" fill="#1e1b4b"/>
<path d="M66 113l14 0-9 13M116 113l14 0-9 13" stroke="#38e1ff" stroke-width="4" fill="none"/>
<path d="M93 144h14l-7 8Z" fill="#7c3aed"/>
<path d="M84 156q8 9 16 0q8 9 16 0" stroke="#1e1b4b" stroke-width="4" fill="none" stroke-linecap="round"/>
</svg><h1>Manga<small>Controle Universal 1.0</small></h1></header>
<select id="marca"><option value="roku">Roku</option><option value="samsung">Samsung</option>
<option value="lg">LG (webOS)</option><option value="android">Android / Google TV</option></select>
<div class="g"><input id="ip" placeholder="IP da TV" style="grid-column:span 2"><button class="acao" onclick="salvar()">Salvar</button></div>
<div class="g" id="teclas"></div>
<div class="g"><input id="texto" placeholder="Digitar na TV" aria-label="Digitar na TV" enterkeyhint="send" style="grid-column:1/-1">
<button onclick="enviar('/tecla',{tecla:'apagar'})">⌫ Apagar</button><button class="acao" style="grid-column:span 2" onclick="digitar()">Enviar texto</button></div>
<div class="g"><select id="min" aria-label="Desligar a TV em" style="grid-column:1/-1">
<option value="30">Desligar em 30 minutos</option><option value="60">Desligar em 1 hora</option><option value="120">Desligar em 2 horas</option><option value="180">Desligar em 3 horas</option><option value="240">Desligar em 4 horas</option><option value="300">Desligar em 5 horas</option><option value="360">Desligar em 6 horas</option></select>
<button onclick="enviar('/timer',{minutos:0})">Cancelar</button><button class="acao" style="grid-column:span 2" onclick="enviar('/timer',{minutos:$('min').value})">Ligar timer</button></div>
<p id="timer"></p>
<div class="g"><input id="codigo" placeholder="Código" style="grid-column:span 2"><button class="acao" onclick="parear()">Parear</button></div>
<p id="msg" role="status">Para Android TV, toque em Parear antes do primeiro uso.</p>
</main>
<script>
const $=id=>document.getElementById(id);
const T=[["power","⏻"],["up","▲"],["home","Início"],["left","◀"],["ok","OK"],["right","▶"],["back","Voltar"],["down","▼"],["mute","Mudo"],["volup","Vol +"],[],["chup","CH +"],["voldown","Vol −"],[],["chdown","CH −"]];
for(const [k,n] of T){const b=document.createElement(k?"button":"span");if(k){b.id=k;b.textContent=n;b.onclick=()=>enviar("/tecla",{tecla:k})}$("teclas").append(b)}
async function enviar(url,d){
 try{const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)});
 const m=(await r.json()).msg;$(url==="/timer"?"timer":"msg").textContent=m;if(url==="/config")enviar("/timer",{minutos:-1})}catch(e){$("msg").textContent="O app Python parou. Rode de novo."}}
const salvar=()=>enviar("/config",{marca:$("marca").value,ip:$("ip").value.trim()});
async function parear(){await salvar();enviar("/parear",{codigo:$("codigo").value.trim()})}
async function digitar(){const t=$("texto").value;if(!t)return;await enviar("/tecla",{texto:t});if($("msg").textContent==="Enviado.")$("texto").value=""}
$("texto").onkeydown=e=>{if(e.key==="Enter")digitar()};
enviar("/timer",{minutos:-1});
$("marca").value=CFG.marca;$("ip").value=CFG.ip;
</script></html>"""


timer = {"t": None, "msg": "Nenhum timer ligado."}


def desligar_agora():
    timer["t"] = None
    try:
        DRIVERS[cfg["marca"]]("desligar")
        timer["msg"] = "O timer enviou o comando de desligar."
    except Exception as e:
        timer["msg"] = f"O timer não conseguiu desligar a TV: {e}"


def programar(minutos):
    if minutos < 0:  # só consulta
        return timer["msg"]
    if timer["t"]:
        timer["t"].cancel()
        timer["t"] = None
    if minutos == 0:
        timer["msg"] = "Timer cancelado."
    elif not cfg["ip"]:
        return "Digite o IP da TV e toque em Salvar."
    else:
        timer["t"] = threading.Timer(minutos * 60, desligar_agora)
        timer["t"].daemon = True
        timer["t"].start()
        hora = time.strftime("%H:%M", time.localtime(time.time() + minutos * 60))
        timer["msg"] = f"A TV vai desligar às {hora}."
    return timer["msg"]


class App(BaseHTTPRequestHandler):
    def responder(self, corpo, tipo="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(corpo.encode())

    def do_GET(self):
        dados = json.dumps({"marca": cfg["marca"], "ip": cfg["ip"]}).replace("<", "\\u003c")
        self.responder(PAGINA.replace("CFG.marca", dados + ".marca").replace("CFG.ip", dados + ".ip"), "text/html")

    def do_POST(self):
        # exige JSON, para outros sites abertos no navegador não comandarem a TV
        if self.headers.get("Content-Type") != "application/json":
            return self.send_error(403)
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            msg = "Enviado."
            if self.path == "/timer":
                msg = programar(int(d["minutos"]))
            elif self.path == "/config":
                if (cfg["marca"], cfg["ip"]) != (d["marca"], d["ip"]) and timer["t"]:
                    programar(0)
                cfg.update(marca=d["marca"], ip=d["ip"])
                salvar()
                msg = "TV salva."
            elif not cfg["ip"]:
                msg = "Digite o IP da TV e toque em Salvar."
            elif self.path == "/parear":
                msg = parear_android(d["codigo"]) if cfg["marca"] == "android" else "Só Android TV usa código."
            else:
                DRIVERS[cfg["marca"]](d.get("tecla"), d.get("texto"))
        except ImportError as e:
            msg = f"Falta instalar: {e.name}"
        except Exception as e:
            msg = f"Não funcionou: {e or type(e).__name__}"
        self.responder(json.dumps({"msg": msg}))

    def log_message(self, *args):
        pass


print("Abra http://127.0.0.1:8000 no navegador")
ThreadingHTTPServer(("127.0.0.1", 8000), App).serve_forever()
