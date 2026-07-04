"""Prueba el codigo REAL del ESP32 (esp32/main.py) sin tener la placa.

Ejecuta esp32/main.py con el Python de la PC, conectado por tuberias
stdin/stdout: el mismo mecanismo (sys.stdin.buffer / sys.stdout.buffer)
que usa en la placa. Solo se simula el modulo 'micropython' (una linea).

Hace el ciclo completo: PING -> PUT (envia la imagen) -> GET (la recupera)
-> compara byte a byte -> REPL (salida limpia del programa).

Uso:  python probar_main_esp32.py
"""

import hashlib
import os
import subprocess
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'pc'))
import protocolo

MAIN = os.path.join(BASE, 'esp32', 'main.py')
IMAGEN = os.path.join(BASE, 'pc', 'ProfilePicSM.jpg')


class TransporteTuberia:
    """El 'puerto serie' son las tuberias stdin/stdout del subproceso."""

    def __init__(self, proc):
        self.proc = proc

    def leer(self, n):
        return self.proc.stdout.read(n)

    def escribir(self, datos):
        self.proc.stdin.write(datos)
        self.proc.stdin.flush()

    def vaciar_entrada(self):
        pass  # las tuberias arrancan vacias

    def cerrar(self):
        self.proc.stdin.close()


def main():
    with open(IMAGEN, 'rb') as f:
        datos = f.read()
    print('Imagen de prueba: %s (%d bytes)' % (os.path.basename(IMAGEN), len(datos)))

    tmp = tempfile.mkdtemp(prefix='esp32_')
    # Stub del unico modulo que no existe en la PC.
    with open(os.path.join(tmp, 'micropython.py'), 'w') as f:
        f.write('def kbd_intr(c):\n    pass\n')

    entorno = dict(os.environ, PYTHONPATH=tmp)
    proc = subprocess.Popen([sys.executable, '-u', MAIN],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, bufsize=0,
                            cwd=tmp, env=entorno)
    print('Corriendo esp32/main.py como subproceso (cwd=%s)' % tmp)

    try:
        canal = protocolo.Canal(TransporteTuberia(proc))
        canal.sincronizar()
        print('[1/4] PING/PONG: OK')

        canal.enviar_linea('PUT %d' % len(datos))
        assert canal.leer_linea() == 'OK', 'no respondio OK al PUT'
        enviados = 0
        while enviados < len(datos):
            canal.enviar_trama(datos[enviados:enviados + protocolo.TAM_TRAMA])
            enviados += protocolo.TAM_TRAMA
        assert canal.leer_linea() == 'DONE', 'no confirmo el final del PUT'
        assert os.path.exists(os.path.join(tmp, 'imagen.bin')), 'no guardo imagen.bin'
        print('[2/4] PUT (%d bytes, guardado en imagen.bin): OK' % len(datos))

        canal.enviar_linea('GET')
        resp = canal.leer_linea()
        assert resp == 'SIZE %d' % len(datos), 'SIZE incorrecto: %r' % resp
        recibidos = b''
        while len(recibidos) < len(datos):
            recibidos += canal.recibir_trama()
        assert canal.leer_linea() == 'DONE', 'no confirmo el final del GET'
        assert hashlib.sha256(recibidos).digest() == hashlib.sha256(datos).digest(), \
            'la imagen recibida NO es identica a la enviada'
        print('[3/4] GET (imagen recuperada identica, SHA-256 igual): OK')

        canal.enviar_linea('REPL')
        assert canal.leer_linea() == 'BYE', 'no respondio BYE al REPL'
        proc.wait(timeout=5)
        assert proc.returncode == 0, 'main.py termino con error %d' % proc.returncode
        print('[4/4] Salida limpia con el comando REPL: OK')

        print()
        print('TODO OK: el codigo que va a correr en el ESP32 funciona de punta a punta.')
    except BaseException:
        proc.kill()
        err = proc.stderr.read().decode(errors='replace')
        if err.strip():
            print('\n--- stderr de main.py ---\n' + err, file=sys.stderr)
        raise


if __name__ == '__main__':
    main()
