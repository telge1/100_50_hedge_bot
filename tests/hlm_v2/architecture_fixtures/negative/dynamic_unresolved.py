import importlib

name = "hlm.core.models.session"


def load() -> object:
    return importlib.import_module(name)