# ROADMAP

Documento de plan completo (viabilidad, herramientas, costes, legal, backlog):
https://claude.ai/artifact/GWGfXHwibxjToEmXd679nr

## Estado (2026-12-09)

| Fase | Estado |
| --- | --- |
| 1. Investigación de mercado, herramientas, costes y legal | Hecho (ver documento) |
| 2. MVP de producción local | En curso: pipeline completo funcionando con fotos sintéticas |
| 3. Landing, portfolio y solicitudes | Pendiente |
| 4. CRM, discovery y scoring | Pendiente (de momento, hoja de cálculo) |
| 5. Pagos, entregas y seguimiento | Pendiente |
| 6. Automatización avanzada | Pendiente |

## Hecho en la Fase 2

- [x] Esqueleto, SQLite, `.env.example`, tests
- [x] Import con autorización obligatoria, originales en solo lectura y deduplicados por hash
- [x] Análisis de defectos con puntuación 0–100
- [x] Corrección local determinista (balance de blancos, exposición, contraste, enderezado, nitidez)
- [x] QC estructural original/editada con mapa de zonas sospechosas
- [x] Vídeo 16:9 y 9:16 con movimiento de cámara (FFmpeg)
- [x] Galería local de revisión con antes/después y aprobar/rechazar
- [x] Exportación ZIP por formatos con originales y manifiesto
- [x] Registro de tiempos, coste de API y minutos de revisión
- [x] Interfaz de proveedores con el proveedor de pago desactivado

Medido en el entorno de desarrollo (4 CPU, sin GPU) con 10 fotos de 2000×1333:
procesado + QC 4 s; cada vídeo de 35 s unos 40 s; coste de API 0 €.

## Siguientes acciones

1. Probar con 10–20 fotos reales autorizadas y ajustar los parámetros (las sintéticas no sirven para juzgar calidad).
2. Corrección de perspectiva (keystone) además del enderezado por rotación.
3. Música libre de derechos y tarjeta final con datos de la agencia en el vídeo.
4. Prueba comparativa con Nano Banana Pro y Kling (~5 €), solo con autorización.
5. Landing de una página con 3 antes/después reales (Fase 3).

## Decisiones

- **MVP 100 % local y gratuito**; APIs de pago solo cuando un cliente pague por un resultado que lo exija.
- **Vídeo estándar = movimiento de cámara sobre fotos reales**; el vídeo generado por IA será un extra etiquetado.
- **El QC automático no sustituye la revisión humana**: cada foto se aprueba a mano.
- **Sin email en frío** (LSSI art. 21); captación por teléfono, visita, LinkedIn manual o formulario.
- **Etiquetado visible** de virtual staging y vídeo IA (Reglamento de IA, art. 50.4, desde el 2-ago-2026).

## Limitaciones conocidas

- El QC detecta cambios grandes (una ventana o un mueble); no detecta objetos pequeños.
- El balance de blancos neutraliza la dominante media; en interiores con luz cálida intencionada puede enfriar demasiado.
- El enderezado corrige la rotación, no la convergencia de verticales por perspectiva.
