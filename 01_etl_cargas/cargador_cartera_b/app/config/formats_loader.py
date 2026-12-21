import os, yaml

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
FORMATS_DIR = os.path.join(BASE_DIR, "configs", "defaults", "formats")

def load_format(name: str) -> dict:
    """Carga un YAML de formato por nombre (e.g., 'asignacion' o 'pagos')."""
    path = os.path.join(FORMATS_DIR, f"{name}.yaml")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Formato no encontrado: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)
