"""Choose the model store without changing the signed application bundle."""

import os
import sys
from pathlib import Path


def data_directory(profile, resources):
    if override := os.environ.get("VOXDROP_MODEL_DATA"):
        return Path(override).expanduser().absolute()
    if (
        sys.platform == "win32"
        and (resources / "VoxDrop.exe").is_file()
        and (resources / "windows/uv.lock").is_file()
    ):
        return resources / "Modelle"
    return profile / "data"
