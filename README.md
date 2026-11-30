# AlphaDeep Capture

<p align="center">
  <img src="src/alphadeep_capture/logo-capture.png" alt="AlphaDeep Capture Logo" width="400">
</p>

AlphaDeep Capture is a high-performance Python/Pygame application designed for live streaming, data capture, and realtime cloud-inference using the AlphaDeep AI platform.

## Installation

Install the application directly from PyPI using pip:

```bash
pip install alphadeep-capture
```

## Configuration

AlphaDeep Capture uses a YAML configuration file stored in your user configuration directory (following the XDG Base Directory standard). 

**Configuration Path**: `~/.config/alphadeep/capture/config.yaml`

If this file does not exist when the app is first launched, a default configuration will be automatically generated. 

### Example `config.yaml`
```yaml
cameras:
  - id: 0
    name: Camera 1
    fps: 200                # (Optional) Per-camera FPS (defaults to top-level fps)
    fourcc: "MJPG"          # (Optional) Codec, defaults to MJPG to reduce USB bandwidth
    auto_exposure: false    # (Optional) V4L2: false = manual (1), true = auto (3)
    exposure: 20            # (Optional) Manual exposure time (V4L2 100µs units -> 20 = 2ms)
    gain: 150               # (Optional) Camera gain
    autofocus: false        # (Optional) Disable continuous autofocus to prevent hunting
    focus: 250              # (Optional) Manual focus_absolute value
  - id: 1
    name: Camera 2

fps: 30
fullscreen: false
language: "en" # Supported UI languages: "en", "sr", "de", "fr"
samples_dir: ~/alphadeep_samples

# AlphaDeep API Configuration
alphadeep_session: "your_session_id"
alphadeep_adapter: "zero_adapter"
alphadeep_api_key: "your_api_key_here"
alphadeep_auto_upload: false
alphadeep_upload_full_res: false

# Set the AI task. Supported values: 
# "detection", "segmentation", "classification", "ocr", "captioning"
alphadeep_task: "detection"

# (Optional) List of target classes to look for
alphadeep_classes: 
  - "car"
  - "person"

# (Optional) Per-class toast colors: preset ("info", "warning", "error", "success"), "#RRGGBB", or [r, g, b]
alphadeep_classes_colors:
  car: "success"
  person: "error"

# Number of parallel threads to use when calling the AlphaDeep API (default is 4)
alphadeep_workers: 4

# Target square resolution to send to the server. Supported: 224, 448, 896
alphadeep_resolution: 448

# The default resolution for the camera hardware (if save_full_res is False) and standard saved images.
capture_resolution: [640, 480]

# (Optional) Shell command executed by the "Reset Cameras" button after releasing cameras
# Example (Linux with passwordless sudoers rule for alphadeep-capture-camera-reset):
# camera_reset_cmd: "sudo alphadeep-capture-camera-reset"
camera_reset_cmd: ""

# Auto Capture configuration
autocapture:
  length: 2.0                  # Total duration (in seconds) to run auto capture
  period: 0.5                  # Trigger frequency (in seconds) between captures
  new_sample_on_start: true    # Create a new sample automatically when auto capture starts
  show_countdown_overlay: true # Show a large countdown timer in the bottom-left corner
  countdown_font_size: 120     # Font size for the bottom-left countdown overlay

# Full-screen toast notification configuration
toast:
  duration: 0.5             # Default notification display duration (in seconds)
  font_size: 240            # Target font size for toast text (auto-scales down to fit)

# Keyboard / Presenter shortcuts (set debug: true to log pressed key names)
keybindings:
  auto_capture: "PAGE_DOWN"
  cycle_class: "PAGE_UP"

# Enable verbose console output for debugging API responses and keypresses
debug: true
```

### Adding Your API Key
In order to use the **Analyze** functionality, you must edit your `config.yaml` and provide your `alphadeep_api_key`, `alphadeep_session`, and `alphadeep_task`.

## Running the Application

Once installed, you can launch the application directly from your terminal:

```bash
alphadeep-capture
```

## Features and Controls

* **New Sample**: Creates a fresh timestamped directory in your `samples_dir` for saving data.
* **Capture**: Instantly grabs the current frame from all active cameras and saves them as `.jpg` files in the current sample directory.
* **Auto Capture**: Automatically captures frames repeatedly over a configurable duration and frequency.
* **Preview Sample**: Opens an interactive gallery overlay to view all images captured in the current sample.
* **Analyze**: Sends the current sample to the AlphaDeep API for remote inference. Results are saved locally as `.json` and rendered interactively in the gallery (supports detection, segmentation, classification, OCR, and captioning).
* **Comment**: Opens a dialog to attach text notes to the current sample (saved as `comment.txt`).
* **Config**: Opens `config.yaml` in your default XDG text editor.
* **Reset Cameras**: Releases and reopens all camera streams (and optionally runs `camera_reset_cmd` for a hardware USB reset without rebooting the PC).
* **Restart**: Prompts for confirmation and reboots the machine (`systemctl reboot`).
* **Click-to-Focus Camera & Live Controls**: Click any camera feed in the grid to expand it across the full camera area and adjust Exposure, Gain, Focus, Brightness, Contrast, and Sharpness live (with **Save Config** to persist to `config.yaml`); click the video outside the panel or press `ESC` to return to the grid.
