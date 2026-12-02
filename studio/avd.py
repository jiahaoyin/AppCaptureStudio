"""Start or reuse an explicitly selected Android Virtual Device."""
import hashlib
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import preferences
from .capture import devices
from .common import DATA, read, run, save, tool

_LOCK = threading.Lock()
_STARTING = {}


def executable(configured=None):
    override = (preferences.current()['emulator_path'] if configured is None else configured) or os.environ.get('APPCAPTURE_EMULATOR', '')
    if override:
        candidate = Path(override).resolve()
        if not candidate.is_file() or candidate.name.lower() not in {'emulator','emulator.exe'}:
            raise ValueError('模拟器路径应指向 Android SDK 的 emulator.exe')
        return candidate
    filename = 'emulator.exe' if os.name=='nt' else 'emulator'
    for var in ('ANDROID_HOME','ANDROID_SDK_ROOT'):
        if os.environ.get(var):
            candidate=Path(os.environ[var])/'emulator'/filename
            if candidate.is_file():return candidate
    return Path(tool('emulator'))


def saved_names(exe):
    output=run([exe,'-list-avds'],timeout=12).decode('utf-8','replace')
    return sorted({v.strip() for v in output.splitlines() if re.fullmatch(r'[\w.-]+',v.strip())})


def running(connected):
    result={}
    for device in connected:
        serial=device['serial']
        if re.fullmatch(r'emulator-\d+',serial) and device['state']=='device':
            try:
                answer=run([tool('adb'),'-s',serial,'emu','avd','name'],timeout=4).decode().splitlines()
                if answer and re.fullmatch(r'[\w.-]+',answer[0].strip()):
                    result.setdefault(answer[0].strip(),[]).append(serial)
            except (OSError,ValueError):pass
    return result


def inventory(connected):
    exe=executable(); live=running(connected)
    return {'executable':str(exe),'profiles':[{'name':n,'serials':live.get(n,[])} for n in saved_names(exe)]}


def free_port(connected):
    busy={d['serial'] for d in connected}
    for port in range(5554,5682,2):
        if f'emulator-{port}' in busy:continue
        try:
            with socket.socket() as console, socket.socket() as adb:
                console.bind(('127.0.0.1',port));adb.bind(('127.0.0.1',port+1))
            return port
        except OSError:continue
    raise ValueError('没有可用的 Android 模拟器端口')


def booted(serial):
    adb=[tool('adb'),'-s',serial,'shell']
    try:
        return (run([*adb,'getprop','sys.boot_completed'],timeout=5).strip()==b'1' and
                b'package:' in run([*adb,'pm','path','android'],timeout=6))
    except ValueError:return False


def launching(pid):
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x00100000,False,pid)
        if not handle:return False
        try:return kernel.WaitForSingleObject(handle,0)==258
        finally:kernel.CloseHandle(handle)
    try:os.kill(pid,0)
    except ProcessLookupError:return False
    return True


def ensure(name, report=lambda text:None, timeout=240):
    with _LOCK:
        exe=executable()
        if name not in saved_names(exe):raise ValueError('本机没有这个 AVD：'+name)
        connected=devices(); live=running(connected).get(name,[])
        if len(live)>1:raise ValueError('同名 AVD 已启动多个实例，请改选明确的 ADB 序列号')
        report('正在等待 Android 启动 · '+name)
        process=None;serial=live[0] if live else ''
        log=DATA/'emulator-logs'/(hashlib.sha256(name.encode()).hexdigest()[:12]+'.log')
        marker=log.with_suffix('.json')
        if not serial:
            pending=_STARTING.get(name)
            saved=read(marker) if marker.exists() else {}
            if pending and pending[1].poll() is None:
                serial,process=pending
            elif saved.get('name')==name and time.time()-saved['at']<timeout*2 and launching(saved['pid']):
                serial=saved['serial']
            else:
                port=free_port(connected);serial=f'emulator-{port}'
                log.parent.mkdir(parents=True,exist_ok=True)
                args=[str(exe),'-avd',name,'-read-only','-no-snapshot-save','-no-window','-no-audio','-port',str(port)]
                with log.open('wb') as stream:
                    process=subprocess.Popen(args,cwd=exe.parent,stdout=stream,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                _STARTING[name]=(serial,process)
                save(marker,dict(name=name,serial=serial,pid=process.pid,at=time.time()))
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if serial in running(devices()).get(name,[]) and booted(serial):
                _STARTING.pop(name,None)
                return serial
            if process and process.poll() is not None:
                _STARTING.pop(name,None)
                raise ValueError(f'模拟器 {name} 启动失败，退出码 {process.returncode}。日志：{log}')
            time.sleep(2)
        raise ValueError(f'等待 {name} 启动超时，可在设备与配置中重试。日志：{log}')
