"""What differs between operating systems, in one place: where an installed myLibrary keeps
this computer's own settings, opening a file for editing, and the folder dialog.

Windows is what myLibrary is developed and tested on; its behaviour here is the behaviour the
app always had. The macOS branches are groundwork for a later macOS version (ROADMAP X1): they
are tested with mocked system calls only, never on a Mac. Other systems keep what they had
(xdg-open; no folder dialog).

Every function takes `platform` (default: sys.platform) so the tests can check each branch on
any computer. Nothing here starts a shell: programs get their arguments as a list, so a path
with spaces, quotes or Chinese characters is passed as it is.
"""

import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "myLibrary"


def user_data_dir(platform: str | None = None) -> Path:
    """The folder for this computer's own records of an installed (packaged) myLibrary: the
    settings file, logs, the list of libraries. Never inside the application's folder, so an
    update or a reinstall leaves it alone. Windows: %APPDATA%/myLibrary (as always); macOS:
    ~/Library/Application Support/myLibrary (for a future macOS package); elsewhere what it
    always was. Nothing is moved: this only says where to look."""
    platform = platform or sys.platform
    if platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME


# --- opening a file for editing -----------------------------------------------------------


# What cmd.exe acts on in a batch file's arguments: & | < > split or redirect the command, ^ is
# removed, % (even inside quotes) and ! expand variables, ( ) " change the parsing (B28)
CMD_SPECIAL = frozenset('&|<>^%!()"')


# VS Code's bin/code.CMD: "%~dp0..\Code.exe" "%~dp0..\<build>\resources\app\out\cli.js" %*
_CODE_CMD_PART = re.compile(r'"%~dp0\.\.\\([^"%]+?\.(?:exe|js))"', re.IGNORECASE)


def _what_code_cmd_runs(code: Path) -> tuple[Path, Path] | None:
    """(Code.exe, cli.js) as VS Code's code.CMD starts them, if both are there."""
    try:
        text = code.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = [code.parent.parent / part for part in _CODE_CMD_PART.findall(text)]
    exe = next((p for p in found if p.suffix.lower() == ".exe"), None)
    cli = next((p for p in found if p.suffix.lower() == ".js"), None)
    return (exe, cli) if exe and cli and exe.is_file() and cli.is_file() else None


def vscode_command(
    code: str, args: list[str], platform: str | None = None
) -> tuple[list[str], dict | None] | None:
    """How to start VS Code (`code`, as shutil.which found it) with these arguments: (the
    program and its arguments, the environment or None for this one's), or None when it can't
    be done safely (the caller uses another editor).

    On Windows `code` is the batch file bin/code.CMD, which Windows runs through cmd.exe: an
    argument (the library's folder, a note's path) holding a CMD_SPECIAL character can then be
    cut, changed, or even start another command (B28). For such arguments myLibrary does what
    code.CMD does, without cmd.exe: Code.exe runs VS Code's cli.js with ELECTRON_RUN_AS_NODE=1
    (and VSCODE_DEV unset), the arguments passed as they are. Never Code.exe with the paths
    alone: with ELECTRON_RUN_AS_NODE in the environment (set for programs VS Code starts) it
    would run the library folder as a Node.js script. Other arguments, and every other system,
    start `code` as always."""
    platform = platform or sys.platform
    batch = Path(code).suffix.lower() in (".cmd", ".bat")
    if platform != "win32" or not batch or not any(CMD_SPECIAL & set(a) for a in args):
        return [code, *args], None
    parts = _what_code_cmd_runs(Path(code))
    if not parts:
        return None
    exe, cli = parts
    env = {k: v for k, v in os.environ.items() if k.upper() != "VSCODE_DEV"}
    env["ELECTRON_RUN_AS_NODE"] = "1"
    return [str(exe), str(cli), *args], env


def _custom_command(command: str, file: Path, platform: str) -> str | list[str]:
    """The user's own editor command with the file in it. On Windows the command line goes to
    CreateProcess as written (as it always did; no shell). Elsewhere it's split into arguments
    first and {file} replaced inside them, so the path is one argument whatever it contains."""
    if platform == "win32":
        if "{file}" not in command:
            command += ' "{file}"'
        return command.replace("{file}", str(file))
    try:
        args = shlex.split(command)
    except ValueError as e:  # e.g. an unclosed quote
        raise OSError(f"the editor command can't be read: {e}") from None
    if not args:
        raise OSError("the editor command is empty")
    if not any("{file}" in a for a in args):
        args.append("{file}")
    return [a.replace("{file}", str(file)) for a in args]


NATIVE_PROGRAMS = (".exe", ".com")  # what CreateProcess starts itself, without cmd.exe


def _search_folders() -> list[Path]:
    """Where CreateProcess looks for a program named without a folder: the running program's
    folder, the current folder, the system folders, then PATH (more rather than fewer)."""
    windows = Path(os.environ.get("SystemRoot") or os.environ.get("windir") or "C:/Windows")
    base = getattr(sys, "_base_executable", sys.executable)
    folders = [Path(sys.executable).parent, Path(base).parent, Path.cwd()]
    folders += [windows / "System32", windows / "System", windows]
    return folders + [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p.strip()]


def _found_as_createprocess_finds(name: str) -> Path | None:
    """The file CreateProcess would start for this program name, or None. Windows drops
    trailing dots and spaces from a name (so "edit.cmd." is edit.cmd); a name without an
    extension gets .exe (never PATHEXT)."""
    tidy = name.rstrip(". ")
    if not tidy:
        return None
    program = Path(tidy)
    if not program.suffix:
        program = program.with_name(program.name + ".exe")
    if program.is_absolute() or len(program.parts) > 1 or ":" in tidy:  # a folder is named
        return program if program.is_file() else None
    return next((f / program for f in _search_folders() if (f / program).is_file()), None)


def _program_names(command: str) -> list[str]:
    """The names CreateProcess tries as the program of this command line: the quoted first
    part, or (unquoted) each longer stretch up to a space, shortest first."""
    command = command.lstrip()
    if command.startswith('"'):
        end = command.find('"', 1)
        return [command[1:end] if end != -1 else command[1:]]
    pieces = re.split(r"([ \t]+)", command)
    names, so_far = [], ""
    for i, piece in enumerate(pieces):
        so_far += piece
        if i % 2 == 0:
            names.append(so_far)
    return names


def cmd_exe_risk(command: str, file: Path) -> str:
    """Why this custom editor command line mustn't be given this file on Windows ("" if it
    may), B28: the path holds a CMD_SPECIAL character and the program may be run by, or be,
    cmd.exe, which would act on it (% even inside quotes). Anything this can't settle counts
    as a risk: such a file then goes to the system editor instead."""
    if not CMD_SPECIAL & set(str(file)):
        return ""  # nothing cmd.exe would act on: the command runs as it always did
    for name in _program_names(command):
        if program := _found_as_createprocess_finds(name):
            break
    else:
        return "its program couldn't be found"
    if program.suffix.lower() not in NATIVE_PROGRAMS:
        return "it is a batch file (.bat/.cmd), which runs through cmd.exe"
    if program.stem.lower() == "cmd":
        return "it runs cmd.exe"
    bare = Path(name.rstrip(". "))
    if not bare.suffix and len(bare.parts) == 1:  # PATHEXT could find a batch file instead
        found = shutil.which(name)
        if found and Path(found).suffix.lower() not in NATIVE_PROGRAMS:
            return "its name also finds a batch file"
    return ""


def open_for_editing(
    file: Path, editor: str, command: str = "", platform: str | None = None
) -> None:
    """Open one file with the editor chosen in the settings (not VS Code: that opens the
    project window, see library_server.open_in_editor). OSError when it can't be opened.

    A .py is never opened with its default app (on Windows that can *run* it): it goes to a
    plain text editor instead, unless the user chose their own command. On Windows a custom
    command that cmd.exe would run is never given a path cmd.exe would act on (cmd_exe_risk):
    that file opens with the system editor instead, and the server's log says why."""
    platform = platform or sys.platform
    command = command.strip()
    if editor == "custom" and command:
        risk = cmd_exe_risk(command, file) if platform == "win32" else ""
        if not risk:
            subprocess.Popen(_custom_command(command, file, platform))
            return
        print(
            f"The custom editor wasn't used for {file.name}: {risk}, and the file's path holds "
            "characters cmd.exe would act on (B28). Opened with the system editor instead."
        )
        editor = "system"
    if editor == "notepad" or file.suffix.lower() == ".py":
        if platform == "win32":
            subprocess.Popen(["notepad.exe", str(file)])
        elif platform == "darwin":
            subprocess.Popen(["open", "-t", str(file)])  # the default *text editor*, never run
        else:
            raise OSError(f"no plain text editor known here for {file.name}")
    elif platform == "win32":
        os.startfile(file)  # the app set for .md files (e.g. Typora, Notepad)
    elif platform == "darwin":
        subprocess.Popen(["open", str(file)])
    else:
        subprocess.Popen(["xdg-open", str(file)])


# --- the folder dialog --------------------------------------------------------------------


@dataclass
class FolderChoice:
    """What the folder dialog gave: status "chosen" (with folder), "cancelled", "unsupported"
    (no dialog on this system) or "error"; message says why for the last two."""

    status: str
    folder: str | None = None
    message: str = ""


def _ps_quote(text: str) -> str:
    """A PowerShell string literal (a quote doubled)."""
    return "'" + text.replace("'", "''") + "'"


def _windows_folder(prompt: str) -> FolderChoice:
    script = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true};"
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
        f"$d.Description = {_ps_quote(prompt)};"
        "$d.ShowNewFolderButton = $true;"
        "if ($d.ShowDialog($owner) -eq 'OK') { $d.SelectedPath }"
    )
    done = subprocess.run(
        ["powershell", "-NoProfile", "-STA", "-Command", script],
        capture_output=True,
        text=True,
        timeout=900,
    )
    if done.returncode != 0:
        return FolderChoice(
            "error", message=(done.stderr or "").strip()[-300:] or "PowerShell failed"
        )
    folder = done.stdout.strip()
    return FolderChoice("chosen", folder) if folder else FolderChoice("cancelled")


def _mac_folder(prompt: str) -> FolderChoice:
    if not shutil.which("osascript"):
        return FolderChoice("unsupported", message="osascript isn't available")
    # The prompt goes in as an argument (argv), never into the script's text
    done = subprocess.run(
        ["osascript", "-e", "on run argv",
         "-e", "return POSIX path of (choose folder with prompt (item 1 of argv))",
         "-e", "end run", prompt],
        capture_output=True,
        text=True,
        timeout=900,
    )  # fmt: skip
    if done.returncode != 0:
        if "-128" in (done.stderr or ""):  # "User canceled. (-128)"
            return FolderChoice("cancelled")
        return FolderChoice(
            "error", message=(done.stderr or "").strip()[-300:] or "osascript failed"
        )
    folder = done.stdout.strip()
    if len(folder) > 1:
        folder = folder.rstrip("/")  # POSIX path of a folder ends in "/"
    return FolderChoice("chosen", folder) if folder else FolderChoice("cancelled")


def pick_folder(prompt: str, platform: str | None = None) -> FolderChoice:
    """Ask for a folder with the system's own dialog (the server runs on this computer)."""
    platform = platform or sys.platform
    try:
        if platform == "win32":
            return _windows_folder(prompt)
        if platform == "darwin":
            return _mac_folder(prompt)
    except FileNotFoundError as e:  # the system tool itself is missing
        return FolderChoice(
            "unsupported", message=f"{Path(e.filename or '?').name} isn't available"
        )
    except subprocess.TimeoutExpired:
        return FolderChoice("error", message="the folder dialog was open too long")
    except OSError as e:
        return FolderChoice("error", message=str(e))
    return FolderChoice("unsupported", message="no folder dialog on this system")


# --- Windows file-system questions for the settings transaction (M7.1 S3) ----------------------

# CreateFileW and GetFileInformationByHandleEx, called through ctypes (no dependency). Both
# answer only what was asked; any failure is reported, never guessed around (the callers fail
# closed). _kernel32 is replaceable so the tests can give exact answers and error codes.
_FILE_READ_ATTRIBUTES = 0x80
_DELETE = 0x10000
_SHARE_ALL = 0x1 | 0x2 | 0x4  # read, write, delete
_OPEN_EXISTING = 3
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000  # (needed to open a folder)
_FILE_CASE_SENSITIVE_INFO = 23  # FILE_INFO_BY_HANDLE_CLASS.FileCaseSensitiveInfo
_FILE_CS_FLAG_CASE_SENSITIVE_DIR = 0x1
ERROR_SHARING_VIOLATION = 32


def _kernel32():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
        wintypes.DWORD, wintypes.HANDLE,
    ]  # fmt: skip
    kernel32.GetFileInformationByHandleEx.restype = wintypes.BOOL
    kernel32.GetFileInformationByHandleEx.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]  # fmt: skip
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel32


def _open_handle(kernel32, path: str, access: int, flags: int):
    """(handle, 0) or (None, Windows error code)."""
    import ctypes

    handle = kernel32.CreateFileW(path, access, _SHARE_ALL, None, _OPEN_EXISTING, flags, None)
    if handle is None or handle == ctypes.c_void_p(-1).value:
        return None, ctypes.get_last_error()
    return handle, 0


def windows_case_sensitive(folder: str) -> bool:
    """Whether a Windows folder is set to tell upper and lower case apart (the per-folder
    setting `fsutil file setCaseSensitiveInfo`). True or False only from a successful query;
    every failure (the folder can't be opened, the file system can't answer, an unexpected
    error) raises OSError with Windows' error code: the caller then refuses the folder,
    never assumes the usual case-insensitive behaviour (M7.1 S3, D5)."""
    import ctypes

    kernel32 = _kernel32()
    handle, error = _open_handle(
        kernel32, folder, _FILE_READ_ATTRIBUTES, _FILE_FLAG_BACKUP_SEMANTICS
    )
    if handle is None:
        raise OSError(0, f"couldn't open the folder to ask (Windows error {error})", folder)
    try:
        flags = ctypes.c_ulong(0)
        if not kernel32.GetFileInformationByHandleEx(
            handle, _FILE_CASE_SENSITIVE_INFO, ctypes.byref(flags), ctypes.sizeof(flags)
        ):
            error = ctypes.get_last_error()
            raise OSError(0, f"the folder couldn't say (Windows error {error})", folder)
        return bool(flags.value & _FILE_CS_FLAG_CASE_SENSITIVE_DIR)
    finally:
        kernel32.CloseHandle(handle)


def windows_file_in_use(path: str) -> bool:
    """Whether a file is open somewhere in a way that keeps it from being replaced, tested by
    opening it for deletion (nothing is deleted or written; the handle is closed at once).
    True only for Windows' "sharing violation"; False if it opens; any other failure raises
    OSError with the error code (the caller then can't confirm anything)."""
    kernel32 = _kernel32()
    handle, error = _open_handle(kernel32, path, _DELETE, 0)
    if handle is not None:
        kernel32.CloseHandle(handle)
        return False
    if error == ERROR_SHARING_VIOLATION:
        return True
    raise OSError(0, f"couldn't check whether the file is in use (Windows error {error})", path)


# --- B46: handle-bound Windows file operations (the shared filesystem-safety contract) ---------
#
# The native calls under scripts/fsguard.py: open a handle with exact access, sharing and flags;
# ask it for its identity, attributes, size and final path; rename, mark for deletion, read,
# write, flush and byte-lock through it; and bind a folder to a verified local NTFS volume (P1,
# S4 plan section 3.3). Every failure raises NativeError with the Windows error code: nothing
# here guesses, retries or falls back to a pathname. WIN is the seam: tests replace or wrap its
# methods to inject exact answers and error codes.

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
DELETE = 0x00010000
SYNCHRONIZE = 0x00100000
FILE_LIST_DIRECTORY = 0x0001
FILE_READ_ATTRIBUTES = 0x0080
FILE_WRITE_ATTRIBUTES = 0x0100
SHARE_READ, SHARE_WRITE, SHARE_DELETE = 0x1, 0x2, 0x4
CREATE_NEW, OPEN_EXISTING, OPEN_ALWAYS = 1, 3, 4
FLAG_OPEN_REPARSE_POINT = 0x00200000
FLAG_BACKUP_SEMANTICS = 0x02000000
FLAG_DELETE_ON_CLOSE = 0x04000000
ATTRIBUTE_HIDDEN = 0x2
ATTRIBUTE_DIRECTORY = 0x10
ATTRIBUTE_REPARSE_POINT = 0x400
VOLUME_NAME_DOS, VOLUME_NAME_GUID = 0x0, 0x1
DRIVE_FIXED = 3

ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3
ERROR_ACCESS_DENIED = 5
ERROR_NOT_SAME_DEVICE = 17
ERROR_LOCK_VIOLATION = 33
ERROR_FILE_EXISTS = 80
ERROR_INVALID_PARAMETER = 87
ERROR_DIR_NOT_EMPTY = 145
ERROR_ALREADY_EXISTS = 183
NOT_FOUND_ERRORS = frozenset({ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND})

_FILE_STANDARD_INFO = 1
_FILE_RENAME_INFO = 3
_FILE_DISPOSITION_INFO = 4
_FILE_ATTRIBUTE_TAG_INFO = 9
_FILE_REMOTE_PROTOCOL_INFO = 13
_FILE_ID_INFO = 18
_FILE_RENAME_INFO_EX = 22
RENAME_FLAG_REPLACE_IF_EXISTS = 0x1
RENAME_FLAG_POSIX_SEMANTICS = 0x2
_LOCKFILE_FAIL_IMMEDIATELY = 0x1
_LOCKFILE_EXCLUSIVE_LOCK = 0x2

_GUID_PATH = re.compile(r"^\\\\\?\\Volume\{[0-9a-fA-F-]{36}\}\\")


class NativeError(OSError):
    """A Windows call failed; `code` (and `winerror`) is its error code (0 off Windows)."""

    def __init__(self, call: str, code: int, path: str = ""):
        self.call, self.code = call, code
        super().__init__(0, f"{call} failed (Windows error {code})", path or None)
        self.winerror = code


class _WinApi:
    """The real calls (ctypes, kernel32). One instance, WIN; tests patch its methods."""

    def __init__(self):
        self._k = None

    def _kernel(self):
        if self._k is not None:
            return self._k
        if sys.platform != "win32":
            raise NativeError("kernel32", 0)
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        H, D, B, P = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.LPVOID
        PD = ctypes.POINTER(D)
        k.CreateFileW.restype = H
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, D, D, P, D, D, H]
        k.CloseHandle.restype = B
        k.CloseHandle.argtypes = [H]
        k.GetFileInformationByHandleEx.restype = B
        k.GetFileInformationByHandleEx.argtypes = [H, ctypes.c_int, P, D]
        k.SetFileInformationByHandle.restype = B
        k.SetFileInformationByHandle.argtypes = [H, ctypes.c_int, P, D]
        k.GetFinalPathNameByHandleW.restype = D
        k.GetFinalPathNameByHandleW.argtypes = [H, wintypes.LPWSTR, D, D]
        k.GetVolumeInformationW.restype = B
        k.GetVolumeInformationW.argtypes = [
            wintypes.LPCWSTR, wintypes.LPWSTR, D, PD, PD, PD, wintypes.LPWSTR, D,
        ]  # fmt: skip
        k.GetVolumeInformationByHandleW.restype = B
        k.GetVolumeInformationByHandleW.argtypes = [
            H, wintypes.LPWSTR, D, PD, PD, PD, wintypes.LPWSTR, D,
        ]  # fmt: skip
        k.GetDriveTypeW.restype = ctypes.c_uint
        k.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        k.ReadFile.restype = B
        k.ReadFile.argtypes = [H, P, D, PD, P]
        k.WriteFile.restype = B
        k.WriteFile.argtypes = [H, P, D, PD, P]
        k.FlushFileBuffers.restype = B
        k.FlushFileBuffers.argtypes = [H]
        k.SetFilePointerEx.restype = B
        k.SetFilePointerEx.argtypes = [H, ctypes.c_longlong, P, D]
        k.LockFileEx.restype = B
        k.LockFileEx.argtypes = [H, D, D, D, D, P]
        k.UnlockFileEx.restype = B
        k.UnlockFileEx.argtypes = [H, D, D, D, P]
        self._k = k
        return k

    @staticmethod
    def _error() -> int:
        import ctypes

        return ctypes.get_last_error()

    # handles
    def create_file(self, path: str, access: int, share: int, disposition: int, flags: int):
        import ctypes

        k = self._kernel()
        handle = k.CreateFileW(path, access, share, None, disposition, flags, None)
        if handle is None or handle == ctypes.c_void_p(-1).value:
            raise NativeError("CreateFileW", self._error(), path)
        return handle

    def close_handle(self, handle) -> None:
        if not self._kernel().CloseHandle(handle):
            raise NativeError("CloseHandle", self._error())

    # queries
    def _info(self, handle, cls: int, size: int) -> bytes:
        import ctypes

        buf = ctypes.create_string_buffer(size)
        if not self._kernel().GetFileInformationByHandleEx(handle, cls, buf, size):
            raise NativeError(f"GetFileInformationByHandleEx({cls})", self._error())
        return buf.raw

    def file_id_info(self, handle) -> tuple[int, bytes]:
        raw = self._info(handle, _FILE_ID_INFO, 24)
        return int.from_bytes(raw[0:8], "little"), raw[8:24]

    def attribute_tag_info(self, handle) -> tuple[int, int]:
        raw = self._info(handle, _FILE_ATTRIBUTE_TAG_INFO, 8)
        return int.from_bytes(raw[0:4], "little"), int.from_bytes(raw[4:8], "little")

    def standard_info(self, handle) -> tuple[int, int, bool, bool]:
        """(end of file, links, delete pending, directory)."""
        raw = self._info(handle, _FILE_STANDARD_INFO, 24)
        return (int.from_bytes(raw[8:16], "little"), int.from_bytes(raw[16:20], "little"),
                bool(raw[20]), bool(raw[21]))  # fmt: skip

    def remote_protocol_info(self, handle) -> None:
        self._info(handle, _FILE_REMOTE_PROTOCOL_INFO, 116)

    def final_path(self, handle, flags: int) -> str:
        import ctypes

        k = self._kernel()
        size = 1024
        while True:
            buf = ctypes.create_unicode_buffer(size)
            n = k.GetFinalPathNameByHandleW(handle, buf, size, flags)
            if n == 0:
                raise NativeError("GetFinalPathNameByHandleW", self._error())
            if n < size:
                return buf.value
            size = n + 1

    def volume_info(self, root: str) -> tuple[str, int]:
        import ctypes
        from ctypes import wintypes

        serial, maxlen, fsflags = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        name = ctypes.create_unicode_buffer(64)
        ok = self._kernel().GetVolumeInformationW(
            root, None, 0, ctypes.byref(serial), ctypes.byref(maxlen), ctypes.byref(fsflags),
            name, 64,
        )  # fmt: skip
        if not ok:
            raise NativeError("GetVolumeInformationW", self._error(), root)
        return name.value, serial.value

    def volume_info_by_handle(self, handle) -> tuple[str, int]:
        import ctypes
        from ctypes import wintypes

        serial, maxlen, fsflags = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        name = ctypes.create_unicode_buffer(64)
        ok = self._kernel().GetVolumeInformationByHandleW(
            handle, None, 0, ctypes.byref(serial), ctypes.byref(maxlen),
            ctypes.byref(fsflags), name, 64,
        )  # fmt: skip
        if not ok:
            raise NativeError("GetVolumeInformationByHandleW", self._error())
        return name.value, serial.value

    def drive_type(self, root: str) -> int:
        return int(self._kernel().GetDriveTypeW(root))

    # changes through a handle
    def _set(self, handle, cls: int, data: bytes, call: str) -> None:
        import ctypes

        buf = ctypes.create_string_buffer(data, len(data))
        if not self._kernel().SetFileInformationByHandle(handle, cls, buf, len(data)):
            raise NativeError(call, self._error())

    @staticmethod
    def _rename_buffer(flags: int, target: str) -> bytes:
        import struct

        name = target.encode("utf-16-le")
        # FILE_RENAME_INFO (x64): DWORD union at 0, HANDLE RootDirectory at 8 (NULL),
        # DWORD FileNameLength at 16, WCHAR FileName[] at 20; one extra NUL
        return struct.pack("<IIQI", flags, 0, 0, len(name)) + name + b"\0\0"

    def set_rename(self, handle, target: str) -> None:
        """FileRenameInfo, ReplaceIfExists FALSE, RootDirectory NULL (P6)."""
        self._set(handle, _FILE_RENAME_INFO, self._rename_buffer(0, target), "FileRenameInfo")

    def set_rename_ex(self, handle, target: str, flags: int) -> None:
        """FileRenameInfoEx with the given flags (P11's publication)."""
        self._set(handle, _FILE_RENAME_INFO_EX, self._rename_buffer(flags, target),
                  "FileRenameInfoEx")  # fmt: skip

    def set_disposition(self, handle, delete: bool) -> None:
        self._set(handle, _FILE_DISPOSITION_INFO, bytes([1 if delete else 0]),
                  "FileDispositionInfo")  # fmt: skip

    # contents
    def seek_start(self, handle) -> None:
        if not self._kernel().SetFilePointerEx(handle, 0, None, 0):
            raise NativeError("SetFilePointerEx", self._error())

    def read_all(self, handle) -> bytes:
        import ctypes
        from ctypes import wintypes

        self.seek_start(handle)
        k, chunks, got = self._kernel(), [], wintypes.DWORD()
        buf = ctypes.create_string_buffer(1 << 20)
        while True:
            if not k.ReadFile(handle, buf, len(buf), ctypes.byref(got), None):
                raise NativeError("ReadFile", self._error())
            if got.value == 0:
                return b"".join(chunks)
            chunks.append(buf.raw[: got.value])

    def write_all(self, handle, data: bytes) -> None:
        import ctypes
        from ctypes import wintypes

        k, done, view = self._kernel(), wintypes.DWORD(), memoryview(data)
        while view:
            buf = ctypes.create_string_buffer(bytes(view), len(view))
            if not k.WriteFile(handle, buf, len(view), ctypes.byref(done), None):
                raise NativeError("WriteFile", self._error())
            if done.value == 0:
                raise NativeError("WriteFile", 0)
            view = view[done.value :]

    def flush(self, handle) -> None:
        if not self._kernel().FlushFileBuffers(handle):
            raise NativeError("FlushFileBuffers", self._error())

    # byte-range locks (one byte at offset 0)
    def try_lock(self, handle) -> bool:
        """True if the exclusive lock was granted; False if someone holds it (33)."""
        import ctypes

        ov = ctypes.create_string_buffer(32)  # OVERLAPPED, all zero: offset 0, no event
        flags = _LOCKFILE_EXCLUSIVE_LOCK | _LOCKFILE_FAIL_IMMEDIATELY
        if self._kernel().LockFileEx(handle, flags, 0, 1, 0, ov):
            return True
        code = self._error()
        if code == ERROR_LOCK_VIOLATION:
            return False
        raise NativeError("LockFileEx", code)

    def unlock(self, handle) -> None:
        import ctypes

        ov = ctypes.create_string_buffer(32)
        if not self._kernel().UnlockFileEx(handle, 0, 1, 0, ov):
            raise NativeError("UnlockFileEx", self._error())

    # exclusive folder creation relative to a held parent (B46 Batch 2, C4; N3-verified)
    def nt_create_dir(self, parent_handle, name: str, access: int) -> tuple[int, object, int]:
        """NtCreateFile(RootDirectory=parent_handle, ObjectName=name, FILE_CREATE,
        FILE_DIRECTORY_FILE | FILE_SYNCHRONOUS_IO_NONALERT | FILE_OPEN_REPARSE_POINT, share
        READ | WRITE): (NTSTATUS, handle or None, IO_STATUS_BLOCK.Information)."""
        import ctypes
        from ctypes import wintypes

        if sys.platform != "win32":
            raise NativeError("NtCreateFile", 0)

        class _UnicodeString(ctypes.Structure):
            _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort),
                        ("Buffer", ctypes.c_wchar_p)]  # fmt: skip

        class _ObjectAttributes(ctypes.Structure):
            _fields_ = [("Length", ctypes.c_ulong), ("RootDirectory", wintypes.HANDLE),
                        ("ObjectName", ctypes.POINTER(_UnicodeString)),
                        ("Attributes", ctypes.c_ulong), ("SecurityDescriptor", ctypes.c_void_p),
                        ("SecurityQualityOfService", ctypes.c_void_p)]  # fmt: skip

        class _IoStatusBlock(ctypes.Structure):
            _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]

        nt = ctypes.WinDLL("ntdll")
        nt.NtCreateFile.restype = ctypes.c_long
        nt.NtCreateFile.argtypes = [
            ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, ctypes.POINTER(_ObjectAttributes),
            ctypes.POINTER(_IoStatusBlock), ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong,
        ]  # fmt: skip
        us = _UnicodeString(len(name) * 2, len(name) * 2, name)
        oa = _ObjectAttributes(ctypes.sizeof(_ObjectAttributes), parent_handle,
                               ctypes.pointer(us), _OBJ_CASE_INSENSITIVE, None, None)  # fmt: skip
        iosb, handle = _IoStatusBlock(), wintypes.HANDLE()
        status = nt.NtCreateFile(
            ctypes.byref(handle), access, ctypes.byref(oa), ctypes.byref(iosb), None,
            _FILE_ATTRIBUTE_NORMAL, SHARE_READ | SHARE_WRITE, _FILE_CREATE,
            _FILE_DIRECTORY_FILE | _FILE_SYNCHRONOUS_IO_NONALERT | _FILE_OPEN_REPARSE_POINT_OPT,
            None, 0,
        )  # fmt: skip
        status &= 0xFFFFFFFF
        return status, (handle.value if status == 0 else None), iosb.Information


WIN = _WinApi()

_OBJ_CASE_INSENSITIVE = 0x40
_FILE_ATTRIBUTE_NORMAL = 0x80
_FILE_CREATE = 2
_FILE_DIRECTORY_FILE = 0x1
_FILE_SYNCHRONOUS_IO_NONALERT = 0x20
_FILE_OPEN_REPARSE_POINT_OPT = 0x00200000
FILE_CREATED = 2
STATUS_OBJECT_NAME_COLLISION = 0xC0000035


class DirCreateRefused(OSError):
    """create_dir_handle didn't create a new folder: `status` is the NTSTATUS (0xC0000035: the
    name exists, whatever it is; it is never opened or adopted)."""

    def __init__(self, status: int, detail: str = ""):
        self.status = status
        super().__init__(f"NtCreateFile(FILE_CREATE) refused: status {status:#010x} {detail}")


def create_dir_handle(parent_handle, name: str, *, delete_access: bool):
    """Create exactly one new folder `name` (one component, checked by the caller) inside the
    folder held by `parent_handle`, and return the handle that created it (B46 Batch 2, C4.1):
    FILE_CREATE (an existing name of any kind fails: never opened, never adopted); the handle
    shares READ | WRITE only, so nobody can rename or delete the folder while it is held; with
    `delete_access` it can delete the folder (once empty) through itself. N3 verified this flag
    combination natively (a dangling junction at the name fails; without
    FILE_OPEN_REPARSE_POINT, NtCreateFile followed it and created its target). The caller
    verifies the returned handle (identity, plain, expected child) before relying on it."""
    if not name or any(c in name for c in '\\/:*?"<>|\0') or name in (".", ".."):
        raise ValueError(f"not one plain name: {name!r}")
    access = FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES | SYNCHRONIZE
    if delete_access:
        access |= DELETE
    status, handle, information = WIN.nt_create_dir(parent_handle, name, access)
    if status != 0:
        raise DirCreateRefused(status)
    if information != FILE_CREATED:  # (FILE_CREATE answers nothing else; never trusted)
        WIN.close_handle(handle)
        raise DirCreateRefused(0, f"information {information}, not FILE_CREATED")
    return handle


class VolumeRefused(OSError):
    """P1 refused the volume: `reason` is "unsupported-volume" or "identity-unverifiable" (or
    "unsafe-archive" for a reparse point at the root)."""

    def __init__(self, reason: str, detail: str):
        self.reason, self.detail = reason, detail
        super().__init__(f"{reason}: {detail}")


@dataclass(frozen=True)
class BoundVolume:
    vol64: int
    guid_root: str
    root_fid: bytes
    root_dos_path: str
    filesystem: str


def long_path(path) -> str:
    r"""The \\?\ form of an absolute Windows path (no length limit, no normalisation by the
    OS), as every handle-bound call uses."""
    text = os.fspath(path)
    if text.startswith("\\\\?\\"):
        return text
    full = os.path.normpath(os.path.abspath(text))
    if full.startswith("\\\\"):
        return "\\\\?\\UNC\\" + full[2:]
    return "\\\\?\\" + full


def _refuse(reason: str, detail: str):
    raise VolumeRefused(reason, detail)


def bind_local_ntfs(root, api=None, platform: str | None = None) -> BoundVolume:
    """P1: bind `root` (a folder) to a verified local NTFS volume, through its own open handle
    only (S4 plan 3.3, steps 1-10). Raises VolumeRefused; never falls back."""
    platform = platform or sys.platform
    if platform != "win32":
        _refuse("unsupported-volume", "not Windows")  # 10
    api = api or WIN
    flags = FLAG_OPEN_REPARSE_POINT | FLAG_BACKUP_SEMANTICS
    try:
        h = api.create_file(long_path(root), FILE_READ_ATTRIBUTES, 7, OPEN_EXISTING, flags)
    except NativeError as e:
        _refuse("identity-unverifiable", f"the folder couldn't be opened ({e})")
    try:
        try:
            attrs, _tag = api.attribute_tag_info(h)  # 1
        except NativeError as e:
            _refuse("identity-unverifiable", str(e))
        if attrs & ATTRIBUTE_REPARSE_POINT:
            _refuse("unsafe-archive", "the folder is a link or junction")
        if not attrs & ATTRIBUTE_DIRECTORY:
            _refuse("identity-unverifiable", "not a folder")
        try:
            vol_a, fid_a = api.file_id_info(h)  # 2
            guid = api.final_path(h, VOLUME_NAME_GUID)  # 3
        except NativeError as e:
            _refuse("identity-unverifiable", f"this drive couldn't be confirmed as local ({e})")
        if not vol_a or not any(fid_a):
            _refuse("identity-unverifiable", "zero volume or file id")
        m = _GUID_PATH.match(guid)
        if not m:
            _refuse("identity-unverifiable", "no volume GUID path")
        guid_root = m.group(0)
        try:
            fs_b, serial_b = api.volume_info(guid_root)  # 4
        except NativeError as e:
            _refuse("identity-unverifiable", str(e))
        if fs_b != "NTFS":
            _refuse("unsupported-volume", f"file system {fs_b or '?'}")
        dtype = api.drive_type(guid_root)  # 5
        if dtype != DRIVE_FIXED:
            _refuse("unsupported-volume", f"drive type {dtype}")
        try:  # 6
            hv = api.create_file(guid_root, FILE_READ_ATTRIBUTES, 7, OPEN_EXISTING, flags)
            try:
                vol_b, _ = api.file_id_info(hv)
            finally:
                api.close_handle(hv)
        except NativeError as e:
            _refuse("identity-unverifiable", f"volume root ({e})")
        if vol_b != vol_a:
            _refuse("identity-unverifiable", "the GUID root is another volume")
        try:
            fs_c, serial_c = api.volume_info_by_handle(h)  # 7
        except NativeError as e:
            _refuse("identity-unverifiable", str(e))
        if fs_c != "NTFS" or not serial_c == serial_b == vol_a & 0xFFFFFFFF:
            _refuse("identity-unverifiable", "volume serials disagree")
        try:  # 8
            api.remote_protocol_info(h)
        except NativeError as e:
            if e.code != ERROR_INVALID_PARAMETER:
                _refuse("identity-unverifiable", f"remote protocol query ({e})")
        else:
            _refuse("unsupported-volume", "a network volume")
        try:  # 9
            again = api.file_id_info(h)
            guid_again = api.final_path(h, VOLUME_NAME_GUID)
            dos = api.final_path(h, VOLUME_NAME_DOS)
        except NativeError as e:
            _refuse("identity-unverifiable", str(e))
        if again != (vol_a, fid_a) or guid_again != guid:
            _refuse("identity-unverifiable", "the volume mapping changed while it was checked")
        return BoundVolume(vol_a, guid_root, fid_a, dos, fs_b)
    finally:
        api.close_handle(h)
