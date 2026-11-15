"""Coletor de vibração: lê o sensor (ESP32-C3 + LSM6DS3) pela porta COM e mostra a interface numa janela própria.

Fluxo: porta serial -> este programa -> WebSocket local -> página (ui/), que mostra, grava e gera .npy + .json.
O programa só decodifica os quadros, repassa à página e salva em disco o que a página mandar.

Quadro do sensor: A5 5A | seq u16 | count u8 | crc8 | count × (int16 x,y,z), little-endian.
Texto do sensor: linhas '#...' ('#HELLO {json}' com fs/escala, '#ERRO ...').
"""
import argparse
import base64
import hashlib
import json
import math
import os
import queue
import re
import struct
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import serial
from serial.tools import list_ports

VERSAO = "1.0"
BAUD = 921600                      # ignorado pela USB nativa do C3; vale se a placa usar ponte USB-UART
PORTA_HTTP = 8765                  # fixa: o navegador guarda dados (Drive, fila) POR ENDEREÇO, incluindo a porta
VID_ESPRESSIF = 0x303A
DESCARTAR_INICIO = 10              # quadros velhos que a USB entrega logo ao abrir a porta
SEM_DADOS_S = 1.5

FROZEN = getattr(sys, "frozen", False)
RECURSOS = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
BASE = Path(sys.executable).parent if FROZEN else Path(__file__).parent
ESTADO_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ColetorVibracao"
DADOS = Path(os.environ.get("COLLECTOR_DATA") or BASE / "data") / "recordings"

NOME_OK = re.compile(r"^[A-Za-z0-9._-]{1,120}\.(npy|json)$")
GUID_WS = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TIPOS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml", ".ico": "image/x-icon", ".json": "application/json"}


def aviso_na_tela(texto):
    """Mensagem para quem abriu o .exe (sem console). Fora do Windows, cai no stderr."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, texto, "Coletor de Vibração", 0x40)
    except Exception:
        print(texto, file=sys.stderr)


# ----------------------------------------------------------------------------- protocolo do sensor
def _tabela_crc():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
        t.append(c)
    return t


_CRC = _tabela_crc()


def crc8(dados, c=0):
    for b in dados:
        c = _CRC[c ^ b]
    return c


def consumir(buf):
    """Tira de `buf` (bytearray) os quadros e linhas de texto completos. Devolve [('q', bytes) | ('t', str)].
    Lixo no meio (boot da placa, byte perdido) é descartado até achar o próximo A5 5A válido ou linha '#'."""
    saida = []
    while buf:
        if buf[0] == 0xA5:
            if len(buf) < 2:
                break
            if buf[1] == 0x5A:
                if len(buf) < 6:
                    break
                n = buf[4]
                fim = 6 + n * 6
                if n and len(buf) < fim:
                    break
                if n and crc8(buf[6:fim], crc8(buf[2:5])) == buf[5]:
                    saida.append(("q", bytes(buf[:fim])))
                    del buf[:fim]
                    continue
            del buf[0]
        elif buf[0] == 0x23:                                   # '#'
            fim = buf.find(b"\n", 0, 400)
            if fim < 0:
                if len(buf) < 400:
                    break
                del buf[0]
                continue
            saida.append(("t", bytes(buf[:fim]).decode("latin1").strip()))
            del buf[:fim + 1]
        else:
            prox = [i for i in (buf.find(b"\xa5"), buf.find(b"#")) if i > 0]
            del buf[:min(prox) if prox else len(buf)]
    return saida


def montar_quadro(seq, amostras):
    """amostras: bytes de n × (int16 x,y,z). Usado pelo modo demonstração."""
    n = len(amostras) // 6
    cab = struct.pack("<HB", seq & 0xFFFF, n)
    return b"\xa5\x5a" + cab + bytes([crc8(amostras, crc8(cab))]) + amostras


# ----------------------------------------------------------------------------- WebSocket mínimo (servidor -> página)
def quadro_ws(opcode, payload):
    n = len(payload)
    if n < 126:
        cab = struct.pack("!BB", 0x80 | opcode, n)
    elif n < 65536:
        cab = struct.pack("!BBH", 0x80 | opcode, 126, n)
    else:
        cab = struct.pack("!BBQ", 0x80 | opcode, 127, n)
    return cab + payload


def ler_exato(sock, n):
    b = bytearray()
    while len(b) < n:
        parte = sock.recv(n - len(b))
        if not parte:
            raise ConnectionError("fechado")
        b += parte
    return bytes(b)


class ClienteWs:
    """Uma aba/janela conectada. Envio por thread própria: página lenta não trava a leitura da serial."""

    def __init__(self, sock):
        self.sock = sock
        self.fila = queue.Queue(maxsize=300)
        self.vivo = True
        threading.Thread(target=self._enviar, daemon=True).start()

    def _enviar(self):
        try:
            while True:
                item = self.fila.get()
                if item is None:
                    return
                self.sock.sendall(item)
        except OSError:
            pass
        finally:
            self.vivo = False

    def enviar(self, bruto):
        if not self.vivo:
            return False
        try:
            self.fila.put_nowait(bruto)
            return True
        except queue.Full:                                      # página parada: derruba, ela reconecta
            self.fechar()
            return False

    def fechar(self):
        self.vivo = False
        try:
            self.fila.put_nowait(None)
        except queue.Full:
            pass
        try:
            self.sock.shutdown(2)
        except OSError:
            pass

    def ler_ate_fechar(self):
        """Bloqueia lendo quadros da página (ping/close); a página não manda dados."""
        try:
            while self.vivo:
                b0, b1 = ler_exato(self.sock, 2)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack("!H", ler_exato(self.sock, 2))[0]
                elif n == 127:
                    n = struct.unpack("!Q", ler_exato(self.sock, 8))[0]
                mascara = ler_exato(self.sock, 4) if b1 & 0x80 else b""
                dados = ler_exato(self.sock, n) if n else b""
                if mascara:
                    dados = bytes(d ^ mascara[i % 4] for i, d in enumerate(dados))
                op = b0 & 0x0F
                if op == 0x8:
                    self.enviar(quadro_ws(0x8, dados[:2]))
                    break
                if op == 0x9:
                    self.enviar(quadro_ws(0xA, dados))
        except (OSError, ConnectionError):
            pass
        finally:
            self.fechar()


class Hub:
    def __init__(self):
        self.clientes = set()
        self.trava = threading.Lock()
        self.status = {"type": "status", "porta": None, "estado": "sem_porta", "aviso": ""}
        self.hello = None                                       # JSON (str) do sensor, enquanto estado == ok

    def entrar(self, cli):
        with self.trava:
            self.clientes.add(cli)
            if self.hello and self.status["estado"] == "ok":
                cli.enviar(quadro_ws(0x1, self.hello.encode()))
            cli.enviar(quadro_ws(0x1, json.dumps(self.status).encode()))

    def sair(self, cli):
        with self.trava:
            self.clientes.discard(cli)

    def difundir(self, bruto):
        with self.trava:
            mortos = [c for c in self.clientes if not c.enviar(bruto)]
            for c in mortos:
                self.clientes.discard(c)

    def texto(self, obj):
        self.difundir(quadro_ws(0x1, json.dumps(obj).encode()))

    def mudar(self, **campos):
        novo = {**self.status, **campos}
        if novo != self.status:
            self.status = novo
            self.texto(novo)


# ----------------------------------------------------------------------------- leitor da porta serial
def listar_portas():
    return [{"device": p.device, "descricao": p.description or p.device, "esp": p.vid == VID_ESPRESSIF,
             "usb": p.vid is not None} for p in sorted(list_ports.comports(), key=lambda p: p.device)]


class Leitor(threading.Thread):
    def __init__(self, hub, pref="auto", demo=False):
        super().__init__(daemon=True)
        self.hub, self.pref, self.demo = hub, pref, demo
        self.parar = threading.Event()
        self.reabrir = threading.Event()
        self.usando = None
        self.hello = None
        self.abriu = False                                      # a porta chegou a abrir nesta tentativa
        self.seq_demo = 0

    def escolher(self):
        portas = listar_portas()
        if self.pref != "auto":
            return self.pref if any(p["device"] == self.pref for p in portas) else None
        for filtro in (lambda p: p["esp"], lambda p: p["usb"]):
            for p in portas:
                if filtro(p):
                    return p["device"]
        return None

    def trocar(self, pref):
        self.pref = pref
        self.reabrir.set()

    # -- laço principal: abre, lê, e recomeça quando a porta some
    def run(self):
        while not self.parar.is_set():
            self.reabrir.clear()
            try:
                if self.demo:
                    self._demo()
                else:
                    porta = self.escolher()
                    self.usando, self.abriu = porta, False
                    if porta:
                        self._sessao(porta)
                    else:
                        msg = f"{self.pref} não encontrada" if self.pref != "auto" else "Conecte o sensor na USB"
                        self._fora("sem_porta", None, msg)
            except (serial.SerialException, OSError) as e:
                msg = str(e)
                if self.abriu:
                    msg = "Sensor desconectado da USB"
                elif "PermissionError" in msg or "Acesso negado" in msg or "denied" in msg:
                    msg = f"{self.usando} está em uso por outro programa (monitor serial?)"
                self._fora("erro", self.usando, msg)
            self.parar.wait(1.0)

    def _fora(self, estado, porta, aviso=""):
        self.hub.hello = None
        self.hub.mudar(estado=estado, porta=porta, aviso=aviso)

    def _frame(self, bruto):
        self.hub.difundir(quadro_ws(0x2, bruto))

    def _texto(self, linha):
        if linha.startswith("#HELLO "):
            try:
                self.hello = json.loads(linha[7:])
            except ValueError:
                return
            return True
        if linha.startswith("#ERRO "):
            self.hub.mudar(aviso=linha[6:])

    def _sessao(self, porta):
        s = serial.Serial()
        s.port, s.baudrate, s.timeout, s.write_timeout = porta, BAUD, 0.1, 1
        s.dtr = s.rts = False                                   # abrir com DTR/RTS ligados reinicia o ESP32-C3
        s.open()
        self.abriu = True
        try:
            self._fora("aguardando", porta, "")
            buf = bytearray()
            self.hello = None
            descartar, ultimo, pedido, ok = DESCARTAR_INICIO, 0.0, 0.0, False
            while not self.parar.is_set() and not self.reabrir.is_set():
                agora = time.monotonic()
                if (not ok or agora - ultimo > SEM_DADOS_S) and agora - pedido > 2:
                    s.write(b"?\n")                             # pede o #HELLO de novo (a placa pode ter acabado de abrir)
                    pedido = agora
                dados = s.read(4096)
                if dados:
                    buf += dados
                    for tipo, v in consumir(buf):
                        if tipo == "t":
                            self._texto(v)
                            continue
                        ultimo = agora
                        if descartar > 0:
                            descartar -= 1
                            continue
                        if not ok and self.hello:
                            ok = True
                            self.hub.hello = json.dumps(self.hello)
                            self.hub.difundir(quadro_ws(0x1, self.hub.hello.encode()))
                            self.hub.mudar(estado="ok", porta=porta, aviso="")
                        if ok:
                            self._frame(v)
                elif ok and agora - ultimo > SEM_DADOS_S:
                    ok, descartar = False, DESCARTAR_INICIO
                    self._fora("aguardando", porta, "sensor sem enviar dados")
        finally:
            s.close()

    # -- modo demonstração: sensor simulado (1000 rpm: 1× a 16,7 Hz, um pouco de 2× e ruído), sem hardware
    def _demo(self):
        fs, n = 1666, 64
        self.hello = {"type": "hello", "device": "demo", "fw": VERSAO, "fs": fs, "lsb_g": 0.000122, "range_g": 4}
        self.hub.hello = json.dumps(self.hello)
        self.hub.difundir(quadro_ws(0x1, self.hub.hello.encode()))
        self.hub.mudar(estado="ok", porta="demo", aviso="")
        t0, enviados, fr = time.monotonic(), 0, 1000 / 60
        import random
        while not self.parar.is_set() and not self.reabrir.is_set():
            if time.monotonic() - t0 < enviados / fs:
                time.sleep(0.005)
                continue
            amostras = bytearray()
            for i in range(n):
                t = (enviados + i) / fs
                x = 0.05 * math.sin(2 * math.pi * fr * t) + 0.01 * math.sin(4 * math.pi * fr * t) + random.gauss(0, 0.004)
                y = 0.02 * math.sin(2 * math.pi * fr * t + 1) + random.gauss(0, 0.004)
                z = 1 + 0.06 * math.cos(2 * math.pi * fr * t) + random.gauss(0, 0.004)
                amostras += struct.pack("<hhh", *(int(v / 0.000122) for v in (x, y, z)))
            self._frame(montar_quadro(self.seq_demo, bytes(amostras)))
            self.seq_demo += 1
            enviados += n


# ----------------------------------------------------------------------------- servidor HTTP + WebSocket
class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, porta, hub, leitor):
        super().__init__(("127.0.0.1", porta), Handler)
        self.hub, self.leitor, self.porta = hub, leitor, porta
        self.hosts = {f"127.0.0.1:{porta}", f"localhost:{porta}"}

    def handle_error(self, request, client_address):             # aba fechada no meio do pedido não é erro
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # -- utilidades
    def _json(self, obj, codigo=200):
        corpo = json.dumps(obj).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _origem_ok(self):
        """Só aceita pedidos da própria página (barra DNS rebinding e sites que mirem em localhost)."""
        if self.headers.get("Host", "") not in self.server.hosts:
            return False
        origem = self.headers.get("Origin")
        return origem is None or origem.removeprefix("http://") in self.server.hosts

    def _corpo(self, limite=200 * 1024 * 1024):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limite:
            raise ValueError("arquivo grande demais")
        return self.rfile.read(n) if n else b""

    # -- GET
    def do_GET(self):
        if not self._origem_ok():
            return self._json({"detail": "origem recusada"}, 403)
        url = urlparse(self.path)
        if url.path == "/ws":
            return self._ws()
        if url.path == "/api/info":
            return self._json({"app": "coletor-vibracao", "versao": VERSAO, "desktop": True, "dados": str(DADOS),
                               "demo": self.server.leitor.demo})
        if url.path == "/api/portas":
            L = self.server.leitor
            return self._json({"portas": listar_portas(), "escolhida": L.pref, "usando": L.usando,
                               "status": self.server.hub.status})
        nome = "index.html" if url.path == "/" else url.path.lstrip("/")
        arq = (RECURSOS / "ui" / nome).resolve()
        if not arq.is_file() or (RECURSOS / "ui").resolve() not in arq.parents:
            return self._json({"detail": "não encontrado"}, 404)
        corpo = arq.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TIPOS.get(arq.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(corpo)

    # -- POST (exige o cabeçalho X-Coletor: navegador não o manda em pedido de outro site sem preflight)
    def do_POST(self):
        try:
            corpo = self._corpo()                                # sempre lê o corpo: senão sobra na conexão e quebra o próximo pedido
        except ValueError as e:
            self.close_connection = True
            return self._json({"detail": str(e)}, 413)
        if not self._origem_ok() or self.headers.get("X-Coletor") != "1":
            return self._json({"detail": "origem recusada"}, 403)
        url = urlparse(self.path)
        try:
            if url.path == "/api/salvar":
                nome = parse_qs(url.query).get("nome", [""])[0]
                if not NOME_OK.match(nome):
                    return self._json({"detail": "nome de arquivo inválido"}, 400)
                DADOS.mkdir(parents=True, exist_ok=True)
                destino = DADOS / nome
                tmp = destino.with_name(destino.name + ".tmp")
                tmp.write_bytes(corpo)
                os.replace(tmp, destino)
                return self._json({"ok": True, "caminho": str(destino)})
            if url.path == "/api/abrir":
                DADOS.mkdir(parents=True, exist_ok=True)
                os.startfile(DADOS)                              # Windows
                return self._json({"ok": True})
            if url.path == "/api/porta":
                porta = str(json.loads(corpo or b"{}").get("porta", "auto"))
                if porta != "auto" and not re.fullmatch(r"COM\d{1,3}", porta):
                    return self._json({"detail": "porta inválida"}, 400)
                self.server.leitor.trocar(porta)
                guardar_config({"porta": porta})
                return self._json({"ok": True})
        except (ValueError, OSError) as e:
            return self._json({"detail": str(e)}, 500)
        return self._json({"detail": "não encontrado"}, 404)

    # -- WebSocket
    def _ws(self):
        chave = self.headers.get("Sec-WebSocket-Key")
        if self.headers.get("Upgrade", "").lower() != "websocket" or not chave:
            return self._json({"detail": "use WebSocket"}, 400)
        aceite = base64.b64encode(hashlib.sha1((chave + GUID_WS).encode()).digest()).decode()
        self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Accept: {aceite}\r\n\r\n").encode())
        self.wfile.flush()
        self.connection.settimeout(None)
        cli = ClienteWs(self.connection)
        self.server.hub.entrar(cli)
        try:
            cli.ler_ate_fechar()
        finally:
            self.server.hub.sair(cli)
            self.close_connection = True


# ----------------------------------------------------------------------------- configuração e partida
def ler_config():
    try:
        return json.loads((ESTADO_DIR / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar_config(novo):
    try:
        ESTADO_DIR.mkdir(parents=True, exist_ok=True)
        (ESTADO_DIR / "config.json").write_text(json.dumps({**ler_config(), **novo}), encoding="utf-8")
    except OSError:
        pass


def ja_aberto(porta):
    """Outra cópia deste programa já responde na porta?"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/info", timeout=1) as r:
            return json.load(r).get("app") == "coletor-vibracao"
    except Exception:
        return False


def main():
    global DADOS
    ap = argparse.ArgumentParser(description="Coletor de vibração (sensor pela porta COM)")
    ap.add_argument("--porta", help="porta COM do sensor (padrão: detecta o ESP32; a escolha da janela fica salva)")
    ap.add_argument("--dados", help="pasta base das gravações (padrão: data/ ao lado do programa; grava em data/recordings)")
    ap.add_argument("--demo", action="store_true", help="sensor simulado, sem hardware")
    ap.add_argument("--navegador", action="store_true", help="abre no navegador em vez da janela própria")
    ap.add_argument("--servidor", action="store_true", help="só o servidor local, sem abrir janela nem navegador (desenvolvimento)")
    ap.add_argument("--http", type=int, default=PORTA_HTTP, help=f"porta HTTP local (padrão {PORTA_HTTP})")
    a = ap.parse_args()
    if a.dados:
        DADOS = Path(a.dados) / "recordings"

    hub = Hub()
    leitor = Leitor(hub, a.porta or ler_config().get("porta", "auto"), a.demo)
    servidor, porta = None, a.http
    for p in range(a.http, a.http + 10):
        try:
            servidor, porta = Servidor(p, hub, leitor), p
            break
        except OSError:
            if ja_aberto(p):
                aviso_na_tela("O Coletor de Vibração já está aberto.")
                return
    if servidor is None:
        aviso_na_tela(f"Não consegui abrir a porta {a.http} (em uso por outro programa).")
        return
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    leitor.start()
    url = f"http://127.0.0.1:{porta}/"
    print(f"Coletor em {url}  | gravações em {DADOS}", flush=True)
    if porta != a.http:
        print(f"AVISO: a porta {a.http} estava ocupada; o navegador guarda dados por endereço, então o Drive/fila "
              f"desta janela são separados dos de {a.http}.", flush=True)

    try:
        if a.navegador or a.servidor:
            if not a.servidor:
                webbrowser.open(url)
            if FROZEN and not a.servidor:
                aviso_na_tela(f"Coletor aberto no navegador ({url}).\nClique em OK para encerrar.")
            else:
                while True:
                    time.sleep(3600)
        else:
            try:
                import webview
            except ImportError:
                webbrowser.open(url)
                aviso_na_tela(f"Janela própria indisponível (pywebview). Coletor aberto no navegador ({url}).\nClique em OK para encerrar.")
                return
            ESTADO_DIR.mkdir(parents=True, exist_ok=True)
            webview.create_window("Coletor de Vibração", url, width=1280, height=860, min_size=(760, 560))
            webview.start(private_mode=False, storage_path=str(ESTADO_DIR / "webview"))   # mantém Drive/fila entre execuções
    except KeyboardInterrupt:
        pass
    finally:
        leitor.parar.set()
        os._exit(0)                                              # encerra as threads de rede sem esperar


if __name__ == "__main__":
    main()
