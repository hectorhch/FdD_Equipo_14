# Proyecto VIDTAL

Repositorio técnico del proyecto **VIDTAL: Sistema de detección y notificación de *Spodoptera frugiperda* en cultivos de uva de mesa**.

## Organización

Los archivos técnicos se organizan por módulo y por versión para mantener trazabilidad entre avances, revisiones y entregables validados.

| Módulo | Contenido |
|---|---|
| [Módulo Mecánico](Módulo%20Mecánico/README.md) | Bocetos, diseño CAD, planos, piezas y documentación de fabricación. |
| [Módulo Electrónico](Módulo%20Electrónico/README.md) | Diagramas de bloques, esquemáticos, PCB y documentación electrónica. |
| [Módulo Software](Módulo%20Software/README.md) | Arquitectura, código fuente, interfaz y documentación del software. |
| [Material por verificar](Material%20por%20verificar/README.md) | Archivos cuya relación con VIDTAL todavía debe confirmarse. |

## Criterio de versionado

Cada módulo puede contener:

- `V1.0/`: primera versión documentada.
- `V2.0/`: evolución y correcciones.
- `V3.0/`: siguiente iteración.
- `VFINAL/`: versión validada para la entrega final.

No se debe etiquetar como final un diseño o código que todavía no haya sido validado.

## Trazabilidad

- Mantener los archivos originales y registrar cambios mediante commits.
- Identificar documentos conceptuales, diseños en revisión y elementos validados.
- Los archivos cuya pertenencia al proyecto no esté confirmada deben permanecer en **Material por verificar**.
- El código debe corresponder al sistema VIDTAL; no mezclar programas de otros prototipos.
