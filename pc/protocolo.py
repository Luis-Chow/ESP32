"""Capa de transporte y tramas compartida por enviar_imagen.py y leer_imagen.py.

Protocolo de parada y espera (stop-and-wait ARQ) sobre un canal serie:

  Trama de datos:   [ LEN (2 bytes, big-endian) | DATOS | XOR (1 byte) ]
  Control (ASCII):  PUT <n> / GET / PING  ->  OK / ACK / NAK / SIZE <n> / PONG / DONE / ERROR
"""

import socket
import struct
import sys

BAUDIOS = 115200
TAM_TRAMA = 512
MAX_INTENTOS = 5
TIMEOUT = 5  # segundos
SIM_HOST = ('127.0.0.1', 8266)


class ErrorProtocolo(Exception):
    pass


def xor(datos):
    chk = 0
    for b in datos:
        chk ^= b
    return chk


class TransporteSerie:
    """Puerto serie real (el ESP32 conectado por USB)."""

    def __init__(self, puerto):
        import serial
        s = serial.Serial()
        s.port = puerto
        s.baudrate = BAUDIOS
        s.timeout = TIMEOUT
        # DTR/RTS en bajo ANTES de abrir el puerto: el circuito de
        # auto-reset del ESP32 usa esas lineas y lo reiniciaria.
        s.dtr = False
        s.rts = False
        s.open()
        # Si la placa igual se reseteo al abrir el puerto (algunos clones),
        # esta pausa deja pasar el arranque antes de sincronizar.
        import time
        time.sleep(0.5)
        self.s = s

    def leer(self, n):
        return self.s.read(n)

    def escribir(self, datos):
        self.s.write(datos)

    def vaciar_entrada(self):
        self.s.reset_input_buffer()

    def cerrar(self):
        self.s.close()


class TransporteTCP:
    """Conexion al simulador (simulador/esp32_sim.py) para probar sin placa."""

    def __init__(self):
        self.sock = socket.create_connection(SIM_HOST, timeout=TIMEOUT)

    def leer(self, n):
        try:
            return self.sock.recv(n)
        except socket.timeout:
            return b''

    def escribir(self, datos):
        self.sock.sendall(datos)

    def vaciar_entrada(self):
        self.sock.setblocking(False)
        try:
            while self.sock.recv(4096):
                pass
        except (BlockingIOError, OSError):
            pass
        finally:
            self.sock.settimeout(TIMEOUT)

    def cerrar(self):
        self.sock.close()


class Canal:
    """Operaciones del protocolo sobre un transporte."""

    def __init__(self, transporte):
        self.t = transporte

    def leer_exacto(self, n):
        datos = b''
        while len(datos) < n:
            parte = self.t.leer(n - len(datos))
            if not parte:
                raise ErrorProtocolo('timeout esperando datos del ESP32')
            datos += parte
        return datos

    def leer_linea(self):
        linea = b''
        while True:
            c = self.leer_exacto(1)
            if c == b'\n':
                return linea.decode('latin-1').strip()
            linea += c

    def enviar_linea(self, texto):
        self.t.escribir(texto.encode() + b'\n')

    def sincronizar(self):
        """PING/PONG: descarta basura (mensajes de arranque, etc.) y
        verifica que el otro extremo esta corriendo el programa."""
        for _ in range(5):
            self.t.vaciar_entrada()
            self.enviar_linea('PING')
            try:
                if self.leer_linea() == 'PONG':
                    return
            except ErrorProtocolo:
                pass
        raise ErrorProtocolo(
            'el ESP32 no responde. ¿Esta cargado main.py y es el puerto correcto?')

    def enviar_trama(self, datos):
        trama = struct.pack('>H', len(datos)) + datos + bytes([xor(datos)])
        for _ in range(MAX_INTENTOS):
            self.t.escribir(trama)
            resp = self.leer_linea()
            if resp == 'ACK':
                return
            if resp != 'NAK':
                raise ErrorProtocolo('respuesta inesperada: %r' % resp)
        raise ErrorProtocolo('trama rechazada %d veces' % MAX_INTENTOS)

    def recibir_trama(self):
        for _ in range(MAX_INTENTOS):
            n = struct.unpack('>H', self.leer_exacto(2))[0]
            datos = self.leer_exacto(n)
            chk = self.leer_exacto(1)[0]
            if xor(datos) == chk:
                self.enviar_linea('ACK')
                return datos
            self.enviar_linea('NAK')  # el ESP32 reenvia la misma trama
        raise ErrorProtocolo('trama corrupta %d veces' % MAX_INTENTOS)


def abrir_canal(puerto):
    if puerto.lower() == 'sim':
        print('Conectando al simulador en %s:%d ...' % SIM_HOST)
        t = TransporteTCP()
    else:
        print('Abriendo puerto %s a %d baudios ...' % (puerto, BAUDIOS))
        t = TransporteSerie(puerto)
    canal = Canal(t)
    canal.sincronizar()
    return canal


def detectar_puerto():
    """Si no se indico --puerto, busca un ESP32 conectado por USB."""
    from serial.tools import list_ports
    puertos = list(list_ports.comports())
    candidatos = [p for p in puertos
                  if any(x in (p.description or '') for x in ('CP210', 'CH340', 'USB'))]
    if len(candidatos) == 1:
        return candidatos[0].device
    if len(puertos) == 1:
        return puertos[0].device
    print('No pude detectar el puerto automaticamente.')
    if puertos:
        print('Puertos disponibles:')
        for p in puertos:
            print('  %s  %s' % (p.device, p.description))
    else:
        print('No hay puertos serie conectados.')
    print('Usa  --puerto COMx  (ESP32 real)  o  --puerto sim  (simulador).')
    sys.exit(1)
