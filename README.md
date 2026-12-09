# APIBs: tasa oficial USD/VES del BCV

API pequeña y cliente Python reutilizable que consultan directamente la [página oficial del Banco Central de Venezuela](https://www.bcv.org.ve/). Devuelve cuántos bolívares (VES) corresponden a 1 dólar (USD), la fecha valor publicada y el momento de consulta. Python 3.11 o superior, sin paquetes Python externos para funcionar. Si Python rechaza la cadena de certificados del BCV, intenta la consulta con `curl` instalado en el sistema, que también verifica HTTPS.

## Cómo funciona

Una instancia puede atender varios proyectos. El cliente consulta exclusivamente la publicación del BCV y devuelve la tasa junto con su fecha valor.

```mermaid
flowchart LR
    A[Proyecto web] --> API[APIBs: API HTTP]
    B[Aplicación móvil mediante su backend] --> API
    C[Otro servicio] --> API
    API --> CLIENT[Cliente BCV compartido]
    D[Proyecto Python: import BCVClient] --> CLIENT
    CLIENT --> CACHE{¿Caché vigente?}
    CACHE -->|Sí| JSON[Respuesta con tasa y fecha valor]
    CACHE -->|No| BCV[Consultar página oficial BCV por HTTPS]
    BCV --> VALIDATE[Extraer y validar USD y fecha valor]
    VALIDATE --> STORE[Guardar en caché durante 5 minutos]
    STORE --> JSON
    BCV -->|Fallo de conexión| ERROR[HTTP 502 en la API]
    VALIDATE -->|Datos inválidos| ERROR
```

Cada instancia de `BCVClient` mantiene su propia caché en memoria. La API comparte una instancia entre sus solicitudes; si importas el cliente en otro proyecto, ese proceso tiene una caché independiente.

## Cuándo se actualiza

La actualización ocurre cuando llega una petición y ya venció la caché. Mientras no haya peticiones, no se consulta el BCV. El tiempo de caché se cuenta desde que termina una consulta exitosa.

```mermaid
sequenceDiagram
    participant P as Tu proyecto
    participant A as APIBs
    participant B as BCV
    P->>A: GET /api/v1/rate (primera consulta)
    A->>B: Consultar publicación por HTTPS
    B-->>A: HTML con tasa USD y fecha valor
    A->>A: Validar y guardar en caché
    A-->>P: HTTP 200, cached=false
    P->>A: Nueva consulta antes de 5 minutos
    A-->>P: HTTP 200, cached=true (misma publicación)
    Note over A,B: Vence la caché; se espera la siguiente petición
    P->>A: Nueva consulta después del vencimiento
    A->>B: Consultar publicación de nuevo
    alt Publicación válida
        B-->>A: HTML actualizado
        A-->>P: HTTP 200, cached=false
    else Error de conexión o datos inválidos
        A-->>P: HTTP 502, bcv_unavailable
    end
```

## Cómo interpretar las fechas

La fecha de consulta y la fecha valor son datos diferentes. Por ejemplo, una consulta realizada el 8 de diciembre puede obtener una publicación con fecha valor 9 de diciembre. Usa `effective_date` para decidir si corresponde a la fecha de tu operación.

```mermaid
flowchart LR
    A[Consulta: 8 de diciembre] --> B[Última publicación del BCV]
    B --> C[effective_date: 9 de diciembre]
    B --> D[fetched_at: momento de consulta en UTC]
    C --> E[Tu proyecto verifica la fecha aplicable]
```

Estos diagramas se muestran directamente al abrir el README en GitHub.

## Inicio rápido

Descarga el ZIP del repositorio con **Code → Download ZIP** y descomprímelo, o clónalo:

```sh
git clone https://github.com/rapanuti/APIBs.git
cd APIBs
```

Desde la carpeta del proyecto:

```sh
python3 -m bcv_api
```

En otra terminal:

```sh
curl http://127.0.0.1:8000/api/v1/rate
curl http://127.0.0.1:8000/health
```

También puedes abrir [la consulta de tasa](http://127.0.0.1:8000/api/v1/rate) en tu navegador. Si el puerto 8000 está ocupado, inicia con `python3 -m bcv_api --port 8001` y cambia el puerto de las URLs a 8001.

La primera consulta obtiene la publicación del BCV. Las siguientes reutilizan una caché de 5 minutos; al vencer, la próxima petición consulta de nuevo. No hay actualizaciones en segundo plano ni escritura en bases de datos de otros proyectos.

## Respuesta y endpoints

`GET /api/v1/rate` → HTTP 200, ejemplo real consultado el 8 de diciembre de 2026 (no es una tasa fija):

```json
{
  "base": "USD",
  "quote": "VES",
  "rate": "937.35390000",
  "effective_date": "2026-12-09",
  "source": "https://www.bcv.org.ve/",
  "fetched_at": "2026-12-09T00:30:00+00:00",
  "cached": false
}
```

`fetched_at` es ilustrativo y se genera en UTC en cada consulta efectiva al BCV. `cached` indica reutilización de esa consulta, no vigencia financiera. `rate` es texto decimal para conservar precisión. Para convertir USD a VES, multiplica; para VES a USD, divide.

**Revisa siempre `effective_date`:** el BCV puede publicar anticipadamente la tasa del próximo día hábil. Este servicio devuelve la última publicación, no garantiza que sea la tasa aplicable hoy y no mantiene historial para recuperar una publicación anterior. Tampoco sustituye esa fecha por la del servidor. Si necesitas la tasa vigente por fecha, tu aplicación debe guardar las publicaciones y seleccionar la que corresponda.

| Ruta | Resultado |
| --- | --- |
| `GET /api/v1/rate` | Última publicación USD/VES; 502 si el BCV falla o cambia su HTML |
| `GET /health` | 200 con `{"status":"ok"}`; comprueba el proceso, no la conexión al BCV |
| Ruta desconocida | 404 con `{"error":"not_found"}` |

Error del proveedor:

```json
{"error":"bcv_unavailable","message":"No fue posible consultar el BCV por HTTPS."}
```

Si vence la caché y falla la actualización, devuelve 502; no entrega silenciosamente una tasa anterior. Al reiniciar se pierde la caché. Las solicitudes concurrentes comparten una consulta por proceso.

## Uso en varios proyectos

Puedes ejecutar una sola instancia y consumir su URL desde distintos proyectos o instalar el cliente Python en cada entorno virtual:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install /ruta/absoluta/APIBs
```

La instalación usa setuptools como herramienta de empaquetado; pip puede necesitar conexión para descargarla. Después puedes ejecutar `apibs-bcv` o importar el cliente:

```python
from decimal import Decimal, ROUND_HALF_UP
from bcv_api import BCVClient

client = BCVClient(ttl=300, timeout=15)  # Reutiliza esta instancia
publication = client.get_rate()
bolivares = (Decimal('10.00') * Decimal(publication['rate'])).quantize(
    Decimal('0.01'), rounding=ROUND_HALF_UP
)
print(publication['effective_date'], bolivares)
```

Desde JavaScript (servidor):

```js
const response = await fetch('http://127.0.0.1:8000/api/v1/rate');
if (!response.ok) throw new Error(`BCV: HTTP ${response.status}`);
const publication = await response.json();
console.log(publication.rate, publication.effective_date);
```

Para cálculos monetarios en JavaScript, utiliza una biblioteca decimal y define el redondeo de tu proyecto. Para navegadores, expón la API en el mismo origen mediante tu proxy; no se habilita CORS por defecto.

Para distribuir un archivo instalable:

```sh
python -m pip wheel . --no-deps --wheel-dir dist
# Copia el .whl generado a otro proyecto y ejecuta:
python -m pip install /ruta/al/apibs_bcv-0.1.0-py3-none-any.whl
```

También puedes instalar directamente el ZIP descargado con `python -m pip install /ruta/APIBs.zip`. El paquete no está publicado en PyPI.

## Configuración y despliegue

```sh
python3 -m bcv_api --host 127.0.0.1 --port 8000 --ttl 300 --timeout 15
```

`ttl` y `timeout` se expresan en segundos y deben ser positivos. En equipos donde Python no logra verificar la cadena TLS del BCV, se necesita `curl` disponible en PATH (incluido normalmente en macOS y Linux). Si ambos transportes fallan se devuelve 502. La conexión al BCV valida HTTPS; no se desactiva la validación de certificados ni se usan proveedores alternativos.

Para acceso desde otros equipos, usa `--host 0.0.0.0`. El servidor incluido es para desarrollo e integraciones internas pequeñas. Para exposición pública, coloca un proxy con HTTPS, control de acceso y límites de solicitudes; el servicio no incluye autenticación ni límites propios. Cada proceso tiene su propia caché. Evita TTL demasiado bajos para no sobrecargar al BCV.

La extracción depende del HTML público: cambios de estructura, bloqueos, problemas TLS o indisponibilidad del BCV pueden producir 502. No es un servicio afiliado al BCV.

## Pruebas

Pruebas reproducibles, sin conexión al BCV:

```sh
python3 -m unittest discover -s tests -v
```

Cubren extracción de una muestra real, fecha valor, separadores decimales, datos inválidos, caché, concurrencia, vencimiento, errores del proveedor y respuestas HTTP en un puerto local temporal.

Prueba real con conexión al BCV, desde la raíz del proyecto:

```sh
python3 -m scripts.check_live
```

Si hay un problema de red, certificado o estructura, la prueba real termina con código distinto de cero; no usa una tasa simulada. La muestra en `tests/fixtures/bcv.html` es un recorte de la publicación consultada el 8 de diciembre de 2026, con fecha valor 9 de diciembre. No representa una tasa actual para pruebas futuras.

Para contribuir, ejecuta las pruebas y actualiza el README cuando cambie el contrato HTTP. Si cambia el HTML oficial, actualiza el parser y agrega una muestra que reproduzca el cambio.

## Licencia

MIT; consulta [LICENSE](LICENSE). La licencia cubre el código del proyecto.
