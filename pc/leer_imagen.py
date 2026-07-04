"""Programa 2: lee la imagen guardada en el ESP32 y la muestra en pantalla.

Uso:
    python leer_imagen.py                     (autodetecta el puerto)
    python leer_imagen.py --puerto COM5
    python leer_imagen.py --puerto sim        (contra el simulador)
"""

import argparse
import io
import sys

import protocolo


def main():
    parser = argparse.ArgumentParser(
        description='Recibe la imagen guardada en el ESP32 y la muestra en pantalla.')
    parser.add_argument('--puerto', help='COMx, o "sim" para el simulador')
    parser.add_argument('--salida', default='imagen_recibida',
                        help='nombre base del archivo donde guardar la imagen')
    parser.add_argument('--no-mostrar', action='store_true',
                        help='solo guarda el archivo, no abre el visor')
    args = parser.parse_args()

    puerto = args.puerto or protocolo.detectar_puerto()
    canal = protocolo.abrir_canal(puerto)

    canal.enviar_linea('GET')
    resp = canal.leer_linea()
    if resp.startswith('ERROR'):
        sys.exit('El ESP32 respondio: "%s". ¿Ya enviaste una imagen con enviar_imagen.py?' % resp)
    if not resp.startswith('SIZE '):
        sys.exit('Respuesta inesperada: %r' % resp)
    total = int(resp[5:])
    print('El ESP32 tiene guardada una imagen de %d bytes (%d bits).' % (total, total * 8))

    datos = b''
    while len(datos) < total:
        datos += canal.recibir_trama()
        print('\r  Recibido: %d / %d bytes (%.0f%%)'
              % (len(datos), total, 100 * len(datos) / total), end='')
    print()

    if canal.leer_linea() != 'DONE':
        sys.exit('El ESP32 no confirmo el final de la transferencia.')
    canal.t.cerrar()

    from PIL import Image
    imagen = Image.open(io.BytesIO(datos))
    extension = {'jpeg': 'jpg'}.get((imagen.format or 'png').lower(),
                                    (imagen.format or 'png').lower())
    nombre = '%s.%s' % (args.salida, extension)
    with open(nombre, 'wb') as f:
        f.write(datos)
    print('Imagen guardada como %s (formato %s, %dx%d pixeles).'
          % (nombre, imagen.format, imagen.width, imagen.height))
    if not args.no_mostrar:
        imagen.show()  # la muestra en pantalla


if __name__ == '__main__':
    try:
        main()
    except protocolo.ErrorProtocolo as e:
        sys.exit('Error de protocolo: %s' % e)
