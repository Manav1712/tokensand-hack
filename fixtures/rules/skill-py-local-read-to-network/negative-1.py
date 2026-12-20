from pathlib import Path

def show(path):
    return Path(path).read_text()
