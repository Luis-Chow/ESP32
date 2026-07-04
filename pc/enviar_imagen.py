"""Programa 1: lee una imagen de la PC y la transmite al ESP32 por el puerto serie.

Uso:
    python enviar_imagen.py ProfilePicSM.jpg                  (autodetecta el puerto)
    python enviar_imagen.py ProfilePicSM.jpg --puerto COM5
    python enviar_imagen.py ProfilePicSM.jpg --puerto sim     (contra el simulador)
"""

import argparse
import sys

import protocolo


def bits(datos):
    return ' '.join(format(b, '08b') for b in datos)


def main():
    parser = argparse.ArgumentParser(
        description='Envia una imagen al ESP32 bit a bit por el puerto serie.')
    parser.add_argument('imagen', help='ruta de la imagen a enviar (png, jpg, bmp...)')
    parser.add_argument('--puerto', help='COMx, o "sim" para el simulador')
    parser.add_argument('--ver-bits', action='store_true',
                        help='muestra los primeros bytes de la imagen en binario')
    args = parser.parse_args()

    with open(args.imagen, 'rb') as f:
        datos = f.read()
    print('Imagen: %s  (%d bytes = %d bits)' % (args.imagen, len(datos), len(datos) * 8))

    if args.ver_bits:
        print('Primeros 8 bytes, bit a bit:')
        print('  ' + bits(datos[:8]))

    puerto = args.puerto or protocolo.detectar_puerto()
    canal = protocolo.abrir_canal(puerto)

    canal.enviar_linea('PUT %d' % len(datos))
    if canal.leer_linea() != 'OK':
        sys.exit('El ESP32 no acepto la transferencia.')

    enviados = 0
    while enviados < len(datos):
        trozo = datos[enviados:enviados + protocolo.TAM_TRAMA]
        canal.enviar_trama(trozo)
        enviados += len(trozo)
        print('\r  Enviado: %d / %d bytes (%.0f%%)'
              % (enviados, len(datos), 100 * enviados / len(datos)), end='')
    print()

    if canal.leer_linea() == 'DONE':
        print('Transferencia completa: el ESP32 guardo la imagen en su memoria flash.')
    else:
        sys.exit('El ESP32 no confirmo el final de la transferencia.')
    canal.t.cerrar()


if __name__ == '__main__':
    try:
        main()
    except protocolo.ErrorProtocolo as e:
        sys.exit('Error de protocolo: %s' % e)
