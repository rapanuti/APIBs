"""Cliente reutilizable de la tasa USD/VES publicada por el BCV."""
from .core import BCVClient, BCVError, parse_html

__all__ = ['BCVClient', 'BCVError', 'parse_html']
