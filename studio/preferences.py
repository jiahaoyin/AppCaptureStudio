"""Workstation preferences. Credentials are owned by LogoGen."""
import threading
from .common import DATA, read, save

_LOCK = threading.Lock()
_DEFAULTS = {'image_provider':'', 'emulator_path':'', 'default_avd':'', 'flutter_sdk':'', 'dedicated_capture_avd':''}


def current():
    path = DATA/'production-settings.json'
    return {**_DEFAULTS, **(read(path) if path.is_file() else {})}


def update(**values):
    if not values.keys() <= _DEFAULTS.keys():
        raise ValueError('未知的工作站配置')
    with _LOCK:
        result = {**current(), **values}
        save(DATA/'production-settings.json', result)
    return result
