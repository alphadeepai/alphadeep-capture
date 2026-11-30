import copy
import os
import yaml
from pathlib import Path

DEFAULT_CONFIG = {
    "cameras": [
        {"id": 0, "name": "Camera 1", "save_full_res": False},
        {"id": 1, "name": "Camera 2", "save_full_res": False},
        {"id": 2, "name": "Camera 3", "save_full_res": False},
        {"id": 3, "name": "Camera 4", "save_full_res": False}
    ],
    "fps": 30,
    "fullscreen": False,
    "language": "en",
    "samples_dir": str(Path.home() / "alphadeep_samples"),
    "alphadeep_session": "",
    "alphadeep_adapter": "zero_adapter",
    "alphadeep_task": "",
    "alphadeep_api_key": "",
    "alphadeep_auto_upload": False,
    "alphadeep_upload_full_res": False,
    "alphadeep_classes": [],
    "alphadeep_classes_colors": {},
    "alphadeep_workers": 4,
    "alphadeep_resolution": 448,
    "capture_resolution": [640, 480],
    "camera_reset_cmd": "",
    "autocapture": {
        "length": 2.0,
        "period": 0.5,
        "new_sample_on_start": True,
        "show_countdown_overlay": True,
        "countdown_font_size": 120
    },
    "toast": {
        "duration": 0.5,
        "font_size": 240
    },
    "keybindings": {
        "auto_capture": "PAGE_DOWN",
        "cycle_class": "PAGE_UP"
    },
    "debug": False
}

def _deep_merge(default: dict, override: dict) -> dict:
    merged = copy.deepcopy(default)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged

def get_config_path() -> Path:
    xdg_config_home = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    config_dir = Path(xdg_config_home) / "alphadeep" / "capture"
    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir / "config.yaml"

def load_config() -> dict:
    config_path = get_config_path()
    if config_path.exists():
        with open(config_path, "r") as f:
            try:
                user_config = yaml.safe_load(f)
                if isinstance(user_config, dict):
                    return _deep_merge(DEFAULT_CONFIG, user_config)
            except yaml.YAMLError as e:
                print(f"Error loading config: {e}")
                
    # If not exists or error, save and return default
    default_copy = copy.deepcopy(DEFAULT_CONFIG)
    save_config(default_copy)
    return default_copy

def save_config(config: dict):
    config_path = get_config_path()
    with open(config_path, "w") as f:
        yaml.safe_dump(config, f)
