"""Simulador del ESP32 para probar todo el proyecto SIN la placa.

Implementa exactamente el mismo protocolo que esp32/main.py, pero sobre
un socket TCP local en vez del puerto serie.

Uso: correr este script en una terminal y dejarlo abierto. En otra
terminal, usar los programas de la PC con  --puerto sim
"""

import os
import socket
import struct

HOST, PUERTO = '127.0.0.1', 8266
ARCHIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'imagen.bin')
TAM_TRAMA = 512
MAX_INTENTOS = 5


def xor(datos):
    chk = 0
    for b in datos:
        chk ^= b
    return chk


class Cliente:
    def __init__(self, conn):
        self.conn = conn

    def leer_exacto(self, n):
        datos = b''
        while len(datos) < n:
            parte = self.conn.recv(n - len(datos))
            if not parte:
                raise ConnectionError('cliente desconectado')
            datos += parte
        return datos

    def leer_linea(self):
        linea = b''
        while True:
            c = self.leer_exacto(1)
            if c == b'\n':
                return linea.decode().strip()
            linea += c

    def responder(self, texto):
        self.conn.sendall(texto.encode() + b'\n')

    def recibir_imagen(self, total):
        self.responder('OK')
        recibidos = 0
        with open(ARCHIVO, 'wb') as f:
            while recibidos < total:
                n = struct.unpack('>H', self.leer_exacto(2))[0]
                datos = self.leer_exacto(n)
                chk = self.leer_exacto(1)[0]
                if xor(datos) == chk:
                    f.write(datos)
                    recibidos += n
                    self.responder('ACK')
                else:
                    self.responder('NAK')
        self.responder('DONE')
        print('[sim] Imagen recibida: %d bytes -> %s' % (total, ARCHIVO))

    def enviar_imagen(self):
        if not os.path.exists(ARCHIVO):
            self.responder('ERROR no hay imagen guardada')
            return
        total = os.path.getsize(ARCHIVO)
        self.responder('SIZE %d' % total)
        with open(ARCHIVO, 'rb') as f:
            enviados = 0
            while enviados < total:
                datos = f.read(TAM_TRAMA)
                trama = struct.pack('>H', len(datos)) + datos + bytes([xor(datos)])
                for _ in range(MAX_INTENTOS):
                    self.conn.sendall(trama)
                    if self.leer_linea() == 'ACK':
                        break
                else:
                    return
                enviados += len(datos)
        self.responder('DONE')
        print('[sim] Imagen enviada: %d bytes' % total)

    def atender(self):
        while True:
            linea = self.leer_linea()
            if linea.startswith('PUT '):
                self.recibir_imagen(int(linea[4:]))
            elif linea == 'GET':
                self.enviar_imagen()
            elif linea == 'PING':
                self.responder('PONG')
            elif linea == 'REPL':
                self.responder('BYE')
                return


def main():
    with socket.socket() as servidor:
        servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        servidor.bind((HOST, PUERTO))
        servidor.listen(1)
        print('[sim] ESP32 simulado escuchando en %s:%d (Ctrl+C para salir)' % (HOST, PUERTO))
        while True:
            conn, _ = servidor.accept()
            print('[sim] PC conectada')
            try:
                with conn:
                    Cliente(conn).atender()
            except (ConnectionError, OSError):
                print('[sim] PC desconectada')


if __name__ == '__main__':
    main()
