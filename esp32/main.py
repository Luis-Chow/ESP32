# main.py - Corre en el ESP32 con MicroPython.
# Recibe una imagen desde la PC por el puerto serie, la guarda en la
# memoria flash, y la reenvia cuando la PC se la pide.
#
# Protocolo de parada y espera (stop-and-wait ARQ):
#   PC -> ESP32:  "PUT <n>\n"  y luego n bytes en tramas [LEN(2) | DATOS | XOR(1)]
#   ESP32 -> PC:  "OK", luego "ACK"/"NAK" por cada trama, "DONE" al final
#   PC -> ESP32:  "GET\n"      responde "SIZE <n>\n" y envia las tramas
#   PC -> ESP32:  "PING\n"     responde "PONG" (sincronizacion inicial)
#   PC -> ESP32:  "REPL\n"     termina el programa y devuelve el REPL

import sys
import os
import struct
import micropython

ARCHIVO = 'imagen.bin'
TAM_TRAMA = 512
MAX_INTENTOS = 5

# --- Capa fisica --------------------------------------------------------
# Opcion A (por defecto): el mismo puerto USB-serie del REPL. Un solo cable.
# Opcion B: UART2 con un adaptador USB-serie externo (TX=GPIO17, RX=GPIO16).
USAR_UART2 = False

if USAR_UART2:
    from machine import UART
    _uart = UART(2, baudrate=115200, tx=17, rx=16, timeout=200)

    def _leer(n):
        return _uart.read(n)

    def _escribir(datos):
        _uart.write(datos)
else:
    # Desactiva Ctrl-C: un byte 0x03 dentro de la imagen no debe cortar
    # el programa. Se restaura al salir con el comando REPL.
    micropython.kbd_intr(-1)

    def _leer(n):
        return sys.stdin.buffer.read(n)

    def _escribir(datos):
        sys.stdout.buffer.write(datos)


def leer_exacto(n):
    """Lee exactamente n bytes (un read puede devolver menos, o None)."""
    datos = b''
    while len(datos) < n:
        parte = _leer(n - len(datos))
        if parte:
            datos += parte
    return datos


def leer_linea():
    linea = b''
    while True:
        c = leer_exacto(1)
        if c == b'\n':
            return linea.decode()
        if c != b'\r':
            linea += c


def responder(texto):
    _escribir(texto.encode() + b'\n')


def xor(datos):
    chk = 0
    for b in datos:
        chk ^= b
    return chk


def recibir_imagen(total):
    responder('OK')
    recibidos = 0
    with open(ARCHIVO, 'wb') as f:
        while recibidos < total:
            n = struct.unpack('>H', leer_exacto(2))[0]
            datos = leer_exacto(n)
            chk = leer_exacto(1)[0]
            if xor(datos) == chk:
                f.write(datos)
                recibidos += n
                responder('ACK')
            else:
                responder('NAK')  # la PC reenvia la misma trama
    responder('DONE')


def enviar_imagen():
    try:
        total = os.stat(ARCHIVO)[6]
    except OSError:
        responder('ERROR no hay imagen guardada')
        return
    responder('SIZE %d' % total)
    with open(ARCHIVO, 'rb') as f:
        enviados = 0
        while enviados < total:
            datos = f.read(TAM_TRAMA)
            trama = struct.pack('>H', len(datos)) + datos + bytes([xor(datos)])
            for _ in range(MAX_INTENTOS):
                _escribir(trama)
                if leer_linea().strip() == 'ACK':
                    break
            else:
                return  # la PC nunca confirmo: abortar
            enviados += len(datos)
    responder('DONE')


while True:
    try:
        linea = leer_linea().strip()
    except Exception:
        continue  # bytes basura en el arranque: ignorar
    if linea.startswith('PUT '):
        recibir_imagen(int(linea[4:]))
    elif linea == 'GET':
        enviar_imagen()
    elif linea == 'PING':
        responder('PONG')
    elif linea == 'REPL':
        responder('BYE')
        if not USAR_UART2:
            micropython.kbd_intr(3)
        break
