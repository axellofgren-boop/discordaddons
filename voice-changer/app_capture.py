"""Hear one app only (for example Discord), using Windows' per-app capture.

Windows 10 (version 2004 or newer) and Windows 11 can hand out the sound of
a single program and its helper processes ("process loopback"). That way a
clip has your friends in Discord, but not your game or music.

This talks to Windows directly through comtypes; no extra driver is needed.
If anything here fails, the app falls back to recording your whole headset.
"""

import ctypes
import sys
import threading
from ctypes import POINTER, Structure, byref, c_int, c_int16, c_longlong, c_uint32, c_uint64, c_ushort, c_void_p, c_wchar
from ctypes import wintypes

import numpy as np

DISCORD_NAMES = ("discord.exe", "discordptb.exe", "discordcanary.exe")

# ---- finding a program's processes ------------------------------------


class PROCESSENTRY32W(Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", c_wchar * 260),
    ]


def list_processes():
    """[(pid, parent_pid, exe name)] for every running process (Windows only)."""
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snap in (None, wintypes.HANDLE(-1).value):
        return []
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    found = []
    try:
        ok = kernel32.Process32FirstW(snap, byref(entry))
        while ok:
            found.append((entry.th32ProcessID, entry.th32ParentProcessID, entry.szExeFile))
            ok = kernel32.Process32NextW(snap, byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return found


def root_pid(processes, names):
    """The top process of a program (e.g. the first Discord.exe); its helper
    processes are captured with it. None if it isn't running."""
    names = {n.lower() for n in names}
    mine = {pid: parent for pid, parent, exe in processes if exe.lower() in names}
    roots = [pid for pid, parent in mine.items() if parent not in mine]
    return min(roots) if roots else None


def discord_pid():
    if sys.platform != "win32":
        return None
    return root_pid(list_processes(), DISCORD_NAMES)


# ---- Windows audio interfaces -----------------------------------------

HAVE_COM = False
if sys.platform == "win32":
    try:
        import comtypes
        from comtypes import COMMETHOD, GUID, HRESULT, COMObject, IUnknown

        HAVE_COM = True
    except Exception as exc:  # the app still works, just without "Discord only"
        print(f"Per-app capture unavailable: {exc}", file=sys.stderr)

if HAVE_COM:

    class WAVEFORMATEX(Structure):
        _pack_ = 1
        _fields_ = [
            ("wFormatTag", c_ushort),
            ("nChannels", c_ushort),
            ("nSamplesPerSec", c_uint32),
            ("nAvgBytesPerSec", c_uint32),
            ("nBlockAlign", c_ushort),
            ("wBitsPerSample", c_ushort),
            ("cbSize", c_ushort),
        ]

    class AUDIOCLIENT_ACTIVATION_PARAMS(Structure):
        _fields_ = [
            ("ActivationType", c_int),  # 1 = process loopback
            ("TargetProcessId", wintypes.DWORD),
            ("ProcessLoopbackMode", c_int),  # 0 = include the process tree
        ]

    class PROPVARIANT_BLOB(Structure):
        _fields_ = [
            ("vt", c_ushort),
            ("r1", c_ushort),
            ("r2", c_ushort),
            ("r3", c_ushort),
            ("cbSize", wintypes.ULONG),
            ("pBlobData", c_void_p),
        ]

    class IAudioCaptureClient(IUnknown):
        _iid_ = GUID("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")
        _methods_ = [
            COMMETHOD(
                [], HRESULT, "GetBuffer",
                (["out"], POINTER(c_void_p), "ppData"),
                (["out"], POINTER(c_uint32), "pNumFramesToRead"),
                (["out"], POINTER(wintypes.DWORD), "pdwFlags"),
                (["out"], POINTER(c_uint64), "pu64DevicePosition"),
                (["out"], POINTER(c_uint64), "pu64QPCPosition"),
            ),
            COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint32, "NumFramesRead")),
            COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint32), "pNumFramesInNextPacket")),
        ]

    class IAudioClient(IUnknown):
        _iid_ = GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
        _methods_ = [
            COMMETHOD(
                [], HRESULT, "Initialize",
                (["in"], c_int, "ShareMode"),
                (["in"], wintypes.DWORD, "StreamFlags"),
                (["in"], c_longlong, "hnsBufferDuration"),
                (["in"], c_longlong, "hnsPeriodicity"),
                (["in"], POINTER(WAVEFORMATEX), "pFormat"),
                (["in"], POINTER(GUID), "AudioSessionGuid"),
            ),
            COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint32), "pNumBufferFrames")),
            COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(c_longlong), "phnsLatency")),
            COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint32), "pNumPaddingFrames")),
            COMMETHOD(
                [], HRESULT, "IsFormatSupported",
                (["in"], c_int, "ShareMode"),
                (["in"], POINTER(WAVEFORMATEX), "pFormat"),
                (["out"], POINTER(POINTER(WAVEFORMATEX)), "ppClosestMatch"),
            ),
            COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(POINTER(WAVEFORMATEX)), "ppDeviceFormat")),
            COMMETHOD(
                [], HRESULT, "GetDevicePeriod",
                (["out"], POINTER(c_longlong), "phnsDefaultDevicePeriod"),
                (["out"], POINTER(c_longlong), "phnsMinimumDevicePeriod"),
            ),
            COMMETHOD([], HRESULT, "Start"),
            COMMETHOD([], HRESULT, "Stop"),
            COMMETHOD([], HRESULT, "Reset"),
            COMMETHOD([], HRESULT, "SetEventHandle", (["in"], wintypes.HANDLE, "eventHandle")),
            COMMETHOD(
                [], HRESULT, "GetService",
                (["in"], POINTER(GUID), "riid"),
                (["out"], POINTER(POINTER(IUnknown)), "ppv"),
            ),
        ]

    class IActivateAudioInterfaceAsyncOperation(IUnknown):
        _iid_ = GUID("{72A22D78-CDE4-431D-B8CC-843A71199B6D}")
        _methods_ = [
            COMMETHOD(
                [], HRESULT, "GetActivateResult",
                (["out"], POINTER(HRESULT), "activateResult"),
                (["out"], POINTER(POINTER(IUnknown)), "activatedInterface"),
            ),
        ]

    class IActivateAudioInterfaceCompletionHandler(IUnknown):
        _iid_ = GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
        _methods_ = [
            COMMETHOD(
                [], HRESULT, "ActivateCompleted",
                (["in"], POINTER(IActivateAudioInterfaceAsyncOperation), "activateOperation"),
            ),
        ]

    class IAgileObject(IUnknown):
        _iid_ = GUID("{94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90}")
        _methods_ = []

    class _Handler(COMObject):
        _com_interfaces_ = [IActivateAudioInterfaceCompletionHandler, IAgileObject]

        def __init__(self):
            super().__init__()
            self.done = threading.Event()
            self.client = None
            self.error = None

        def ActivateCompleted(self, this, operation):
            try:
                operation.AddRef()  # we hold on to it below
                hr, unknown = operation.GetActivateResult()
                if hr < 0 or not unknown:
                    self.error = f"Windows said no (code {hr & 0xFFFFFFFF:#010x})"
                else:
                    self.client = unknown.QueryInterface(IAudioClient)
            except Exception as exc:
                self.error = str(exc)
            finally:
                self.done.set()
            return 0


def activate_process_loopback(pid: int, timeout: float = 5.0):
    """Returns an IAudioClient that hears only process `pid` and its children."""
    if not HAVE_COM:
        raise RuntimeError("needs Windows 10 or 11")
    params = AUDIOCLIENT_ACTIVATION_PARAMS(1, pid, 0)
    blob = PROPVARIANT_BLOB()
    blob.vt = 65  # VT_BLOB
    blob.cbSize = ctypes.sizeof(params)
    blob.pBlobData = ctypes.cast(byref(params), c_void_p)
    handler = _Handler()
    handler_ptr = handler.QueryInterface(IActivateAudioInterfaceCompletionHandler)
    operation = POINTER(IActivateAudioInterfaceAsyncOperation)()
    activate = ctypes.windll.mmdevapi.ActivateAudioInterfaceAsync
    activate.argtypes = [
        ctypes.c_wchar_p,
        POINTER(GUID),
        POINTER(PROPVARIANT_BLOB),
        POINTER(IActivateAudioInterfaceCompletionHandler),
        POINTER(POINTER(IActivateAudioInterfaceAsyncOperation)),
    ]
    activate.restype = HRESULT
    activate("VAD\\Process_Loopback", byref(IAudioClient._iid_), byref(blob), handler_ptr, byref(operation))
    if not handler.done.wait(timeout):
        raise RuntimeError("Windows didn't answer in time")
    if handler.client is None:
        raise RuntimeError(handler.error or "couldn't start per-app capture")
    return handler.client


class AppListener:
    """Feeds what one program plays into the replay buffer (like LoopbackListener)."""

    SAMPLERATE = 48000

    def __init__(self, replay, pid: int, label: str = "Discord"):
        self.replay = replay
        self.pid = pid
        self.label = label
        self.error = None
        self.started = threading.Event()
        self._running = False
        self._thread = None

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self):
        kernel32 = ctypes.windll.kernel32
        event = None
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            client = activate_process_loopback(self.pid)
            sr = self.replay.samplerate
            fmt = WAVEFORMATEX(1, 2, sr, sr * 4, 4, 16, 0)  # 16-bit stereo PCM
            flags = 0x00020000 | 0x00040000 | 0x80000000 | 0x08000000  # loopback, event, convert
            client.Initialize(0, flags, 200000, 0, byref(fmt), None)
            capture = client.GetService(byref(IAudioCaptureClient._iid_)).QueryInterface(IAudioCaptureClient)
            kernel32.CreateEventW.restype = wintypes.HANDLE
            event = kernel32.CreateEventW(None, False, False, None)
            client.SetEventHandle(event)
            client.Start()
            self.started.set()
            while self._running:
                kernel32.WaitForSingleObject(wintypes.HANDLE(event), 100)
                frames_waiting = capture.GetNextPacketSize()
                while frames_waiting and self._running:
                    data, frames, flag, _pos, _qpc = capture.GetBuffer()
                    if frames:
                        if flag & 0x2 or not data:  # AUDCLNT_BUFFERFLAGS_SILENT
                            mono = np.zeros(frames, dtype=np.float32)
                        else:
                            raw = np.ctypeslib.as_array(ctypes.cast(data, POINTER(c_int16)), shape=(frames * 2,))
                            mono = raw.reshape(-1, 2).mean(axis=1).astype(np.float32) / 32768.0
                        self.replay.add_heard(mono)
                    capture.ReleaseBuffer(frames)
                    frames_waiting = capture.GetNextPacketSize()
            client.Stop()
        except Exception as exc:
            self.error = str(exc) or exc.__class__.__name__
        finally:
            if event:
                kernel32.CloseHandle(wintypes.HANDLE(event))
            self.started.set()
            self._running = False
