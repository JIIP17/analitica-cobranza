import unicodedata

def normalize(s: str) -> str:
    if s is None:
        return ""
    s = s.strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    # colapsar espacios múltiples
    return " ".join(s.split())
