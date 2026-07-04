# Transmisión de una imagen PC ↔ ESP32 por puerto serie

Proyecto de la materia Protocolos. Una imagen se lee **bit a bit** desde la PC,
se transmite por el puerto serie a un ESP32 (MicroPython) que la guarda en su
memoria flash, y luego un segundo programa la lee de vuelta desde el
microcontrolador y **la muestra en pantalla**.

```
 PC (Python + pyserial)                    ESP32 (MicroPython)
┌─────────────────────┐    USB / serie    ┌────────────────────┐
│ enviar_imagen.py    │ ────────────────► │ main.py            │
│                     │   115200 baudios  │  guarda imagen.bin │
│ leer_imagen.py      │ ◄──────────────── │  en la flash       │
│  (muestra en        │                   │                    │
│   pantalla, Pillow) │                   │                    │
└─────────────────────┘                   └────────────────────┘
```

## Estructura

| Archivo | Qué hace |
|---|---|
| `esp32/main.py` | Corre en el ESP32. Recibe la imagen, la guarda en flash, y la reenvía cuando se la piden. |
| `pc/enviar_imagen.py` | Programa 1: lee la imagen de la PC y la transmite al ESP32. |
| `pc/leer_imagen.py` | Programa 2: pide la imagen al ESP32, la recibe y la muestra en pantalla. |
| `pc/protocolo.py` | Implementación del protocolo (tramas, checksum, ACK/NAK) compartida por los dos programas. |
| `pc/ProfilePicSM.jpg` | Imagen usada en la demo. |
| `simulador/esp32_sim.py` | **Simulador del ESP32** para probar todo sin la placa. |
| `simulador/probar_main_esp32.py` | Prueba automática del `esp32/main.py` real, sin la placa. |

## El protocolo (material para la defensa)

Es un protocolo de **parada y espera (stop-and-wait ARQ)** con detección de
errores por **checksum XOR** y retransmisión por **ACK/NAK**:

1. **Sincronización:** la PC manda `PING` y espera `PONG`. Así descarta
   cualquier byte basura y confirma que el otro extremo está vivo.
2. **Comandos** (líneas ASCII terminadas en `\n`):
   - `PUT <n>` — "te voy a mandar una imagen de n bytes" → responde `OK`
   - `GET` — "mandame la imagen guardada" → responde `SIZE <n>`
3. **Datos:** la imagen viaja en tramas de hasta 512 bytes:

   ```
   ┌──────────────┬─────────────────┬───────────────┐
   │ LEN (2 bytes │ DATOS           │ XOR (1 byte)  │
   │ big-endian)  │ (≤ 512 bytes)   │ checksum      │
   └──────────────┴─────────────────┴───────────────┘
   ```

   El receptor recalcula el XOR de los datos: si coincide responde `ACK` y
   el emisor manda la siguiente trama; si no, responde `NAK` y el emisor
   **retransmite la misma trama** (hasta 5 intentos).
4. **Fin:** cuando se transfirieron todos los bytes, se envía `DONE`.

### ¿Dónde está el "bit a bit"?

La transmisión física por UART **es literalmente bit a bit**: cada byte viaja
como 10 bits en serie por un solo cable — 1 bit de arranque (start), 8 bits de
datos y 1 bit de parada (stop) — a 115200 bits por segundo. El programa
`enviar_imagen.py --ver-bits` muestra los primeros bytes de la imagen en
binario para ilustrarlo en la demo.

### ¿Y el "RS232"?

RS-232 es la norma eléctrica clásica de los puertos serie. El ESP32 usa la
misma señalización UART (mismo formato de bits) pero con niveles TTL de 3.3 V,
y la placa incluye un conversor USB-serie (CP2102 o CH340), así que basta el
cable USB. En la PC la "librería RS232" es **pyserial**, y en el ESP32 el
puerto serie se maneja con `sys.stdin/stdout` (puerto del REPL) o con la clase
`machine.UART` (opción B, más abajo).

## Probar SIN el ESP32 (simulador)

En una terminal, dejar corriendo el simulador:

```
cd simulador
python esp32_sim.py
```

En **otra** terminal:

```
cd pc
pip install -r requirements.txt
python enviar_imagen.py ProfilePicSM.jpg --puerto sim
python leer_imagen.py --puerto sim
```

La imagen se abre en pantalla y queda guardada como `imagen_recibida.jpg`.
El simulador habla exactamente el mismo protocolo que `esp32/main.py`, solo
cambia el medio físico (socket TCP local en vez de puerto serie).

### Probar el código real del ESP32 (sin la placa)

El simulador prueba el protocolo, pero no el código de la placa. Para eso:

```
python simulador/probar_main_esp32.py
```

Ejecuta el `esp32/main.py` **real** con el Python de la PC, conectado por
tuberías stdin/stdout — el mismo mecanismo (`sys.stdin.buffer` /
`sys.stdout.buffer`) que usa en el ESP32; solo se simula el módulo
`micropython`. Hace el ciclo completo (PING → PUT → GET → REPL) y verifica
con SHA-256 que la imagen recuperada es idéntica.

## El día de la defensa (con el ESP32 real)

### 1. Instalar MicroPython en la placa (una sola vez)

Descargar el firmware `ESP32_GENERIC` (.bin) desde
<https://micropython.org/download/ESP32_GENERIC/> y con la placa conectada
(anotar el COM que aparece en el Administrador de dispositivos):

```
esptool --port COM5 erase_flash
esptool --port COM5 --baud 460800 write_flash 0x1000 ESP32_GENERIC-xxxx.bin
```

Si Windows no detecta la placa, instalar el driver CP210x o CH340 según el
chip USB que tenga.

### 2. Cargar el programa

```
mpremote connect COM5 cp esp32/main.py :main.py
mpremote connect COM5 reset
```

`main.py` arranca solo al encender la placa y se queda esperando comandos.

### 3. Ejecutar la demo

```
cd pc
python enviar_imagen.py ProfilePicSM.jpg --puerto COM5 --ver-bits
python leer_imagen.py --puerto COM5
```

Si hay un solo puerto serie conectado, se puede omitir `--puerto` (se
autodetecta). La imagen queda guardada en la flash del ESP32: se puede
**resetear o desenchufar la placa entre los dos programas** y la imagen sigue
ahí — buen punto para demostrar en la defensa.

## Opción B: UART2 con adaptador RS-232/TTL externo

Si el profesor pide usar un puerto serie separado del REPL, en `esp32/main.py`
poner `USAR_UART2 = True`. El código pasa a usar `machine.UART(2)`:

- TX del ESP32 = GPIO17 → RX del adaptador
- RX del ESP32 = GPIO16 → TX del adaptador
- GND con GND (¡adaptador de 3.3 V, no RS-232 de ±12 V directo!)

En la PC se usa el COM del adaptador en vez del COM de la placa.

## Problemas frecuentes

- **"el ESP32 no responde"** — verificar que `main.py` esté cargado y que
  ningún otro programa (Thonny, monitor serie) tenga el puerto abierto.
- **"Acceso denegado" al abrir el COM** — otro programa tiene el puerto
  abierto. Cerrar Thonny/Arduino IDE.
- **Recuperar el REPL** — `main.py` desactiva Ctrl-C para poder recibir
  bytes binarios. Para volver al REPL, mandar la línea `REPL` por el puerto
  (por ejemplo desde un monitor serie) o borrar el archivo:
  `mpremote connect COM5 rm :main.py` y resetear.
- **Transferencia lenta** — a 115200 baudios son ~11 KB/s: una imagen de
  50 KB tarda ~5 segundos. Usar imágenes chicas (la de la demo pesa ~20 KB,
  unos 2 segundos).
