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
    "samples_dir": str(Path.home() / "alphadeep_samples"),
    "alphadeep_session": "",
    "alphadeep_adapter": "zero_adapter",
    "alphadeep_task": "",
    "alphadeep_api_key": "",
    "alphadeep_classes": [],
    "alphadeep_workers": 4,
    "alphadeep_resolution": 448,
    "capture_resolution": [640, 480],
    "autocapture": {
        "length": 2.0,
        "period": 0.5
    },
    "debug": False
}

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
                if user_config:
                    # Merge with default config
                    merged = DEFAULT_CONFIG.copy()
                    merged.update(user_config)
                    return merged
            except yaml.YAMLError as e:
                print(f"Error loading config: {e}")
                
    # If not exists or error, save and return default
    save_config(DEFAULT_CONFIG)
    return DEFAULT_CONFIG.copy()

def save_config(config: dict):
    config_path = get_config_path()
    with open(config_path, "w") as f:
        yaml.safe_dump(config, f)
