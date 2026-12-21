"""Pure upstream primitives; not a path or device authorization layer."""

class Bloqueo(Exception):
    """Uso incorrecto o bloqueo de seguridad → rc 2."""


def confirmar_frase(accion, nombre, tam_bytes, respuesta):
    """La frase canónica es «<accion> <nombre> <bytes>»; ni --yes ni root la
    sustituyen. Devuelve True/False (el llamador decide el rc)."""
    esperada = "%s %s %d" % (accion, nombre, int(tam_bytes))
    return (respuesta or "").strip() == esperada
