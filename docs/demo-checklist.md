# Lista de verificación de la demo

Guion de la sección 7 del diseño. Correrla dos veces: la primera **sin herramienta**, con
`air-test.nc`; la segunda con `air-test-spindle.nc`. Anotar el resultado en cada renglón.

La red no es un paro de emergencia: la tapa y los controles de la fresadora son la protección.

## Antes de empezar

| # | Paso | Esperado | 1ª | 2ª |
|---|---|---|---|---|
| 0.1 | Fresadora encendida, conectada por USB a la Pi, cama vacía, tapa cerrada | Termina su inicio (~8 s) | | |
| 0.2 | `/etc/fresadora/control.env` con `FRESADORA_ARGS=` vacío; `sudo systemctl restart fresadora-control` | `journalctl -u fresadora-control` muestra `mill opened` y `mill ready` | | |
| 0.3 | Panel ESP32 encendido | LED verde; en el tablero "Panel en línea" | | |
| 0.35 | En la Pi: `sudo python3 /opt/fresadora/tools/doctor.py` | "Todo listo"; sin la línea de modo SIMULADOR | | |
| 0.4 | Teléfono en la red `IoT-08`, abrir `http://192.168.100.113:1880/dashboard/fresadora-trabajo` e iniciar sesión | Página Trabajo en LISTO; Máquina sin la marca SIMULADOR | | |

## Guion

| # | Paso | Esperado | 1ª | 2ª |
|---|---|---|---|---|
| 1 | Biblioteca: subir `air-test.nc` | Aparece con vista previa y ~32 s | | |
| 2 | Subir un archivo con una línea `S7000` | Rechazado: `código no permitido: S7000` | | |
| 3 | Máquina: jog X +1 mm | Pide confirmación; la fresadora se mueve 1 mm | | |
| 4 | Llevar la herramienta al punto de inicio, "Fijar origen XY" y "Fijar origen Z" | El origen mostrado cambia; evento `origen_fijado` | | |
| 5 | Biblioteca: "Armar" el trabajo | Trabajo: ARMADO con cuenta regresiva; panel ámbar + bip | | |
| 6 | Esperar 60 s sin tocar el botón | Vuelve a LISTO (`armado_expirado`); panel verde | | |
| 7 | Armar de nuevo y presionar el botón del panel | CORTANDO; panel rojo; la fresadora empieza | | |
| 8 | Ver progreso y vibración | Barra avanza (aprox.); gráfica con lecturas cada segundo | | |
| 9 | Abrir la tapa | La fresadora se pausa sola; PAUSADO motivo tapa; aviso; bip de pausa | | |
| 10 | Con la tapa abierta, "Reanudar" | Rechazado: tapa abierta | | |
| 11 | Cerrar la tapa, "Reanudar", presionar el botón | ARMADO → CORTANDO; continúa donde iba | | |
| 12 | Desconectar el ESP32 | PAUSADO motivo panel en menos de 3 s | | |
| 13 | Reconectar el ESP32, "Reanudar", botón | Continúa | | |
| 14 | "Pausar" desde el tablero, luego "Cancelar" | Z sube, husillo se detiene; LISTO; evento `cancelado` | | |
| 15 | Historial | El trabajo con todos sus eventos en orden | | |
| 16 | Armar, botón y dejar terminar | `terminado`; panel verde + bip doble | | |

## Pruebas de robustez

| # | Paso | Esperado | 1ª | 2ª |
|---|---|---|---|---|
| R1 | Durante un corte: `sudo systemctl stop nodered`; esperar a que termine; `start` | El corte sigue; al volver, el historial se completa solo (`reenviar_diario`) | | |
| R2 | Durante un corte: `sudo systemctl restart fresadora-control` | Trabajo `interrumpido`; la fresadora queda en pausa; el tablero ofrece "Liberar máquina" | | |
| R3 | "Liberar máquina" | La fresadora cancela y vuelve a lista | | |
| R4 | Durante un corte: apagar la fresadora | FALLA; panel rojo intermitente; al encender y terminar su inicio vuelve a LISTO y **no** reanuda | | |
| R5 | Presionar el botón sin armar | No pasa nada (evento `boton_ignorado`) | | |
| R6 | Fijar el origen cerca de X máximo y armar | Rechazado: no cabe desde el origen | | |
| R7 | Otra persona entra al tablero sin contraseña | Pide usuario y contraseña | | |

## Estirados

| # | Paso | Esperado | Resultado |
|---|---|---|---|
| S1 | Multímetro: continuidad boquilla/fresa ↔ chasis ↔ GND de la Pi | Decidir dónde va la pinza de GND | |
| S2 | Sonda en banco: 10 mm sobre la cama, "Sondear Z0" y tocar las pinzas a mano | Se detiene al primer contacto; evento `z0_medido` | |
| S3 | Sonda sobre cobre con la fresa en V; comparar con el método del papel | Ajustar `PROBE_OFFSET_MM` | |
| S4 | Fresar la PCB del panel desde el tablero | | |

## Si algo falla

Cada corrección empieza con una prueba que falle en el módulo dueño (`control/test_*.py`,
`esp32/test_*.py`), luego el arreglo, luego repetir el paso.
