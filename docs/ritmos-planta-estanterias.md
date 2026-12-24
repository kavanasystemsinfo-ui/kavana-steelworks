# Ritmos de la planta de estanterías (T-212)

De dónde salen los números de la demo: cuánto produce cada puesto, cuánto pesa una bobina y cuánto se tarda en cambiarla. Fuentes consultadas el 22-12-2026.

Cada cifra lleva su tipo:

- **Publicado**: lo dice la fuente enlazada.
- **Cálculo**: sale de datos publicados con una cuenta que se enseña.
- **Estimación**: criterio propio, sin fuente directa.

## Resumen por puesto

El ritmo nominal es el de la máquina **en marcha**, sin paradas. La producción media sale de restarle cambios de bobina, averías y esperas, y es lo que da la simulación.

| Puesto | Antes | Ahora (nominal) | Rango razonable | En la máquina | Apoyo |
|---|---|---|---|---|---|
| Perfiladora de puntales | 50/h | **200/h** | 100 a 300/h | 10 m/min con pieza de 3 m | Publicado (m/min) y cálculo |
| Perfiladora de largueros | 70/h | **180/h** | 110 a 440/h | 8,1 m/min con pieza de 2,7 m | Publicado (m/min) y cálculo |
| Perfiladora de travesaños | 200/h | **360/h** | 240 a 450/h | 10 s por pieza, 6 a 7,5 m/min | Publicado (s/pieza) y cálculo |
| Prensa de estampación | 600/h | 600/h | hasta 1.500/h | 10 piezas/min | Tope publicado, media estimada |
| Plegadora de estantes | 60/h | 60/h | 40 a 80/h | 60 s por estante | Cálculo con supuestos |
| Robot de soldadura de largueros | 70/h | **180/h** | hasta 450/h | 20 s por larguero | Tope publicado, media estimada |
| Montaje de bastidores | 12/h | 12/h | sin datos | 5 min por bastidor | **Estimación, no hay datos públicos** |
| Pintura epoxi en polvo | 150/h | **400/h** | sin dato en piezas/h | un carro cada 3 min | Cadencia publicada, piezas por carro estimadas |

## Velocidad de catálogo y producción real

La velocidad máxima de una ficha no es lo que sale al final del turno:

- La mayoría de las líneas de perfilado trabajan entre el **20 % y el 65 % de OEE**. En el ejemplo del artículo, la máquina está en marcha 153 de 420 minutos y el OEE es del 33 %. Publicado: [The Fabricator, mejora continua en perfilado, parte I](https://www.thefabricator.com/tubepipejournal/article/rollforming/continuous-improvement-for-roll-forming---part-i).
- Otro artículo habla de una línea típica al **30 %** de eficiencia, con muchos cambios de bobina por color. Publicado: [The Fabricator, Rolling to market, parte II](https://www.thefabricator.com/thefabricator/article/bending/rolling-to-market---part-ii).

Son artículos de EE. UU. de 2008 y 2009, sobre perfilado en general y no solo estanterías.

## Perfilado

### Puntales

| Fuente | Velocidad | Qué es |
|---|---|---|
| [Konix](https://konixmachinery.com/product/upright-rack-roll-forming-machine/) | 2 a 5 m/min | Línea completa, bobina de 3.000 kg |
| [Haixing](https://www.hx-machinery.com/steel-upright-pallet-rack-roll-forming-machine.html) | 6 a 8 m/min | Perfilado |
| [JSR](https://www.jsrrollformer.com/pallet-rack-upright-frames-roll-forming-machine/) | 15 m/min perfilando, **10 m/min en producción** | Separa las dos |
| [AIS](https://www.aistubemill.com/warehouse-pallet-rack-roll-forming-machine.html) | 10 a 15 m/min | Con punzonado |
| [Linbay](https://www.linbaymachinery.com/?p=96004) | 10 a 20 m/min | Nominal; recomienda punzonar en línea aparte para ir más rápido |
| [Gasparini](https://www.directindustry.com/prod/gasparini-spa/product-4606472-2849910.html) | hasta 30 m/min | Máximo de catálogo |

**Elegido: 10 m/min**, la cifra de producción de JSR y el punto donde se juntan las líneas con punzonado. Cálculo: 10 × 60 / 3 m = 200 piezas/h. Con el puntal de 2 m, las mismas 200 piezas/h son 6,7 m/min.

### Largueros

- [Linbay, viga cajón](https://m.linbaymachinery.com/box-beam-roll-forming-machine.html): 10 a 20 m/min nominales. Publicado.
- [Gasparini, largueros](https://www.directindustry.com/prod/gasparini-spa/product-4606472-2850077.html): hasta 60 m/min. Publicado, máximo de catálogo.

**Elegido: 8,1 m/min** (180 piezas/h), algo por debajo del nominal de Linbay. Estimación: la perfiladora no va más rápida que el robot que suelda detrás.

### Travesaños

- [Believe Industry](https://blog.believeindustry.company/2026/11/sizing-rack-bracing-machine-c-z-and-x.html): de 8 a 15 s por travesaño, de bobina a pieza cortada. Publicado por un fabricante; el ejemplo de la página es ilustrativo. Cálculo: 240 a 450 piezas/h.
- [Shelving Machinery](https://www.shelvingmachinery.com/machine-details/Cantilever-Racking-Roll-Forming-Machines.html): perfil C de arriostrado de 3 a 22 m/min. Publicado.

**Elegido: 10 s por pieza** (360/h).

## Prensa, plegado y soldadura

- **Prensa.** La misma ficha de Shelving Machinery da 25 golpes/min en una prensa de 80 t. A una pieza por golpe serían 1.500/h (cálculo). Se mantienen 600/h: chapa de 3 mm y más de un golpe por pieza (estimación).
- **Plegado.** Una plegadora hace unos 600 pliegues/h a tope, y el plegado es cerca del 30 % del tiempo: el resto es coger, girar y dejar. Publicado: [The Fabricator, plegadoras modernas](https://www.thefabricator.com/thefabricator/article/bending/understanding-modern-press-brakes). Con sus tiempos de 5 s por gesto, un estante de 4 pliegues sale a unos 45 s y uno de 8 a unos 85 s (cálculo). Se mantienen 60/h.
- **Robot de largueros.** Inser Robótica publicó una célula de **450 largueros/h** con disponibilidad superior al 90 %. La página ya no está en su web; se leyó la [copia de 2020 en Internet Archive](https://web.archive.org/web/2020/https://www.inser-robotica.com/fabricacion-de-largueros-para-estanterias-metalicas-de-paletizacion/). Es una célula automática completa, así que sirve de tope. **Elegido: 180/h**, 20 s por larguero con los dos conectores (estimación).

## Pintura

- [ITS Brno](https://itsbrno.cz/en/references/automatic-coating-line-with-a-powder-centre), línea para un fabricante de estanterías: un carro cada 3 minutos, con hueco de 1,0 × 2,2 × 4,5 m. Publicado.
- [Sundial](https://sundialpowdercoating.com/articles/powder-coating-industrial-shelving-racking): los puntales pasan por la línea a 2 a 4 m/min. Publicado.

**Elegido: 400/h.** Cálculo: 20 carros/h × 20 piezas por carro. Las 20 piezas por carro son una estimación.

## Montaje de bastidores

**No se han encontrado datos públicos** de bastidores montados por hora en un puesto manual. Se mantienen 12/h (5 minutos cada uno) como estimación. Es mucho menos de lo que dan las perfiladoras: la demo supone que el resto de los bastidores sale sin montar.

## Bobinas

**Peso.** Depende del ancho del fleje. thyssenkrupp publica para fleje galvanizado un diámetro exterior máximo de 1.600 mm con mandril de 508 mm, y hasta 4.500 kg en bobina múltiple ([ficha en PDF](https://www.thyssenkrupp-steel.com/media/content_1/publikationen/produktinformationen/feuerverzinkter_bandstahl/thyssenkrupp_galvanized_narrow_strip_product_information_steel_en.pdf)). Cálculo con la densidad de la aplicación: caben unos **14 kg por mm de ancho**. Las fichas de puntales montan desbobinadores de 3.000 kg.

| Fleje | Antes | Ahora | Máximo por diámetro |
|---|---|---|---|
| Puntal 80, 300 × 2,0 | 5.000 kg | 4.000 kg | 4.220 kg |
| Puntal 50, 220 × 1,5 | 4.000 kg | 3.000 kg | 3.090 kg |
| Larguero, 360 × 1,5 | 5.000 kg | 4.500 kg | 5.060 kg |
| Travesaños, 120 × 1,5 | 3.000 kg | 1.500 kg | 1.690 kg |
| Pie, 150 × 3,0 | 3.000 kg | 2.000 kg | 2.110 kg |
| Estantes, 620 × 0,8 | 5.000 kg | 5.000 kg | 8.720 kg |

Cuatro de los seis pesos de antes no cabían en ese diámetro.

**Cambio de bobina.** Con un desbobinador de un solo mandril, 15 minutos o más (Rolling to market, parte II). En un ejemplo de OEE, 7,88 minutos de media y 5 como objetivo ([parte II](https://www.thefabricator.com/tubepipejournal/article/rollforming/continuous-improvement-for-roll-forming---part-ii)). Publicado. **Elegido: de 10 a 20 minutos, 15 de media.**

**Cambio de modelo.** Un fabricante de estanterías pasó de 2,5 horas a 11 minutos con una línea nueva ([The Fabricator, 2018](https://www.thefabricator.com/tubepipejournal/article/rollforming/racking-system-manufacturer-cuts-changeover-times-waste-on-roll-forming-lines)); Gasparini da menos de 5 minutos o menos de 1 hora según el sistema. Publicado. **La demo todavía no simula este cambio en las perfiladoras**, solo el de color en pintura.

## ¿Cuadra todo?

Cálculo con la bobina entera, un 4 % de desperdicio y la máquina al 90 % de su nominal:

| Puesto | kg por pieza | kg/h | Dura una bobina |
|---|---|---|---|
| Puntal 80 (3 m) | 14,0 | 2.521 | 1 h 31 min |
| Puntal 50 (2 m) | 5,1 | 924 | 3 h 7 min |
| Larguero (2,7 m) | 11,3 | 1.838 | 2 h 21 min |
| Travesaños (1 a 1,25 m) | 1,4 a 1,75 | 454 a 567 | 2 h 32 min a 3 h 10 min |
| Pie | 0,7 | 378 | 5 h 5 min |
| Estante | 4,2 | 225 | 21 h |

**Resultado de la simulación** (tres simulaciones de cuatro días; las de antes, de dos):

| Puesto | Cambios de bobina por turno | Antes | Producción sobre el nominal |
|---|---|---|---|
| Puntales | **3,3 a 3,5** | 0,3 a 1,0 | 59 a 68 % |
| Largueros | **2,1 a 2,5** | 0,7 a 0,8 | 57 a 67 % |
| Travesaños | 2,1 a 2,2 | 0,5 | 66 a 71 % |
| Prensa | 0,9 a 1,1 | 0,5 a 0,7 | 51 a 62 % |
| Estantes | 0,2 | 0,2 a 0,3 | 67 a 77 % |

Un turno entero de puntal de 80 sin averías daría unas 4,5 bobinas. La media baja porque se alterna con el puntal de 50, que gasta menos.

**Equilibrio.** El robot sigue a la perfiladora de largueros (180/h los dos). Pintura recibe unos 180 largueros/h y, la mitad del tiempo, 200 puntales/h: 280 de media. Con sus tres cambios de color por turno le quedan unas 337 piezas/h.

## Cómo está en el código

- Ritmos y tamaño de las órdenes: `PUESTOS_PLANTA` y `PIEZAS_POR_PUESTO`, en `backend/app/services/seed_planta.py`.
- Pesos: `MATERIALES_PLANTA`, en `seed_catalogo_planta.py`. Las bobinas que ya están en la base se gastan con su peso; las siguientes llegan con el nuevo.
- Base ya sembrada: un puesto pasa al ritmo nuevo solo si conserva el de la siembra anterior (`RITMOS_ANTERIORES`). Cualquier otro valor no se toca. No hay migración.
- Cambio de bobina: parada con motivo «ajustes» y nota «Cambio de bobina: sale … y entra …», con operario, orden y duración. No se registra si otra orden sigue con la misma bobina.
- El histórico no se reescribe. Los días anteriores al cambio se miden con el ritmo que tenía entonces cada puesto (`ritmos_anteriores`, en `backend/app/services/ritmos.py`, T-216). Vale también para los ritmos que se cambien desde Admin.
