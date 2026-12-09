"""Prueba real, separada de las pruebas reproducibles sin conexión."""
import json
from bcv_api import BCVClient

print(json.dumps(BCVClient().get_rate(), indent=2, ensure_ascii=False))
