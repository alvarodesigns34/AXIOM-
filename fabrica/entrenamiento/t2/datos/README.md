# T2-X · Preparación de datos

El recuento usa los metadatos oficiales de Open Images V7. Las clases activas se resuelven con la correspondencia A4. Para los desconocidos se aplica la exclusión jerárquica de T1d y se excluyen subárboles sensibles y vetados. Las cajas deben ser humanas `xclick`, con confianza 1, sin grupos ni dibujos, con lado mínimo 0,08 y área mínima 0,01. El filtro A5 estudia las cajas sensibles oficiales de la misma imagen antes de admitir el recorte. Una caja sensible inválida descarta la imagen. Se comprueba la licencia CC BY 2.0 y se exige autor, perfil, página original y rotación cero.

## Reparto

Se conservan la normalización de autor, el hash y la cubeta de `particiones_f1.py` v2.0. La extensión de T2-X usa una sola asignación por autor para ambas fuentes oficiales, que difieren de los roles del experimento:

| Cubeta | Rol de T2-X | Campo `particion` de `fila-f1` | Fuente oficial |
| --- | --- | --- | --- |
| 0–549 | Entrenamiento | `entrenamiento` | `train` |
| 550–679 | Calibración | `calibracion` | `train`, `validation` |
| 680–809 | Búsqueda | `piloto_maestros` | `train`, `validation` |
| 810–999 | Desarrollo final | `desarrollo` | `train`, `validation` |

El nombre en el archivo identifica el rol T2-X. El campo `particiones_version` identifica la versión del hash. La auditoría usa la extensión de roles y los topes de T2-X. Claude revisa estas reglas con los manifiestos antes de certificar. El desarrollo final excluye los ImageID y las huellas exactas de los originales de los manifiestos históricos públicos enumerados en el código. Se usa el filtro público de exclusión de autores distribuido con F1.

El reparto preliminar con cubetas de evaluación de 150 y exclusión de todos los autores históricos en el rol final daba 23 clases elegibles. La extensión final asigna 190 cubetas al desarrollo final y conserva la exclusión histórica por imagen y huella. Los cuatro roles de T2-X permanecen separados por autor. El cambio se decidió sobre recuentos de metadatos, antes de fabricar el lote o ajustar un modelo.

El recuento de disponibilidad aplica el tope por autor y clase (3 en entrenamiento, 1 por rol de evaluación) y una caja por imagen y clase. El vocabulario exige 150, 25, 25 y 25 en los cuatro roles. El lote limita el entrenamiento a 1000 por clase y las evaluaciones a 60 por clase, con prioridad para las nueve clases débiles. Las clases mapeadas que no alcanzan el mínimo aportan negativos conocidos, con hasta 150 por clase en entrenamiento. Los desconocidos se asignan por MID a una de tres familias (ajuste, búsqueda y desarrollo final). El tope es 50 por MID en entrenamiento y 25 en cada rol de evaluación. Un hash exacto de PNG repetido o un dHash de original compartido con otro rol se descarta al ensamblar.

## Ejecución reproducible

Desde la raíz, en Python 3.12 y con la ampliación T2-X integrada:

```bash
base=fabrica/entrenamiento
python3 -m venv "$base/local/venv"
py="$base/local/venv/bin/python"
"$py" -m pip install -r "$base/t2/datos/requirements.txt"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
"$py" "$base/t2/datos/humo.py"
"$py" -u "$base/t2/datos/obtener_metadatos.py"
"$py" -u "$base/t2/datos/preparar_t2x.py"
"$py" -u "$base/t2/datos/recuperar_core50.py"
"$py" -u "$base/t2/datos/fabricar_t2x.py"
```

La recuperación de CORe50 se limita a los fotogramas de entrenamiento de la recepción T1d, con rangos exactos y SHA-256 verificado. La fábrica incluye los de clases en el vocabulario provisional si la recuperación está completa. Los recortes Open Images se codifican en memoria con la misma función que T1d. La prueba de humo los reproduce con el regenerador del laboratorio y verifica la identidad de bytes. `fabricar_t2x.py` conserva su progreso en SQLite, ligado a la cola y al paquete opcional de CORe50.

Las salidas están en `fabrica/entrenamiento/local/t2x/`. Los manifiestos JSONL y atribuciones se comprimen en gzip con cabecera determinista. `entrega.json` informa del vocabulario resultante, totales y SHA-256 de los archivos. `auditorias.json` contiene la auditoría pública por rol y combinada con `con_huellas=False`. Tras fabricar el lote, Claude hace K2/K3 y certifica. La búsqueda real se inicia con esa recepción.
