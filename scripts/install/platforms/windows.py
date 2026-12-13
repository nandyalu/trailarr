"""Windows-specific installer: installs to Program Files, registers Task Scheduler startup task."""

import os
import subprocess
from pathlib import Path

from common.display import (
    print_info,
    print_warning,
    step_context,
)
from platforms.base import BaseInstaller

_INSTALL_DIR = Path("C:/Program Files/Trailarr")
_DATA_DIR = Path("C:/ProgramData/Trailarr")
_LOG_DIR = _DATA_DIR / "logs"
_TASK_NAME = "Trailarr"


def _ps_quote(value: object) -> str:
    """Put a value inside a PowerShell single-quoted string. \n
    PowerShell escapes a single quote by doubling it. A Windows account can
    hold an apostrophe (`O'Brien`), and without this the string ends early
    and the rest of the name runs as a command. \n
    Args:
        value (object): The value to quote. \n
    Returns:
        str: The value as a PowerShell string literal, quotes included."""
    return "'" + str(value).replace("'", "''") + "'"


def build_register_task_ps(
    exe: Path, script: Path, username: str, task_name: str = _TASK_NAME
) -> str:
    """Build the PowerShell that registers and starts the startup task.

    Every value goes inside single quotes. The install path holds a space
    ("Program Files"), and an unquoted -Execute makes PowerShell read
    "C:\\Program" as the program and the rest of the path as the positional
    -WorkingDirectory. PowerShell reports no error for this, so the task
    registers, reports "Ready", and never starts. \n
    Args:
        exe (Path): The program that the task runs. \n
        script (Path): The start script, passed as an argument. \n
        username (str): The account that the task runs as. \n
        task_name (str): The name to register the task under. \n
    Returns:
        str: The PowerShell script to run."""
    # The start script keeps its double quotes: they are part of the command
    # line that trailarr.exe reads, because that path holds a space too.
    exe_q = _ps_quote(exe)
    script_q = _ps_quote(f'"{script}"')
    user_q = _ps_quote(username)
    task_q = _ps_quote(task_name)
    return f"""
$action   = New-ScheduledTaskAction -Execute {exe_q} -Argument {script_q}
$trigger  = New-ScheduledTaskTrigger -AtLogon -User {user_q}
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -RestartCount 3 `
              -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable `
              -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId {user_q} -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName {task_q} `
  -Description 'Trailarr - Trailer downloader for Radarr and Sonarr' `
  -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName {task_q}
"""


class WindowsInstaller(BaseInstaller):
    def __init__(self, source_dir: Path, version: str) -> None:
        super().__init__(
            source_dir=source_dir,
            install_dir=_INSTALL_DIR,
            data_dir=_DATA_DIR,
            log_dir=_LOG_DIR,
            version=version,
        )

    def check_prerequisites(self) -> None:
        import ctypes

        if not ctypes.windll.shell32.IsUserAnAdmin():
            raise RuntimeError(
                "This installer must be run as Administrator.\n"
                "Right-click install.ps1 and choose 'Run as Administrator'."
            )

    def stop_existing_service(self) -> None:
        subprocess.run(
            [
                "powershell",
                "-NonInteractive",
                "-Command",
                f"Stop-ScheduledTask -TaskName '{_TASK_NAME}'"
                " -ErrorAction SilentlyContinue",
            ],
            check=False,
            capture_output=True,
        )

    def create_dirs(self) -> None:
        with step_context("Creating directories"):
            for directory in [
                _INSTALL_DIR,
                _DATA_DIR,
                _LOG_DIR,
                _DATA_DIR / "backups",
                _DATA_DIR / "web" / "images",
                _DATA_DIR / "tmp",
            ]:
                directory.mkdir(parents=True, exist_ok=True)

            # The installer runs as Administrator, so dirs under ProgramData
            # may inherit ACLs that deny write access to the normal user who
            # will run the app via Task Scheduler.  Grant the installing user
            # full control so dotenv and SQLite can write freely.
            username = os.environ.get("USERNAME", "")
            if username:
                result = subprocess.run(
                    [
                        "icacls",
                        str(_DATA_DIR),
                        "/grant",
                        f"{username}:(OI)(CI)F",
                        "/T",
                    ],
                    capture_output=True,
                    text=True,
                )
                if result.returncode != 0:
                    print_warning(
                        "Could not set data directory permissions:"
                        f" {result.stderr.strip()}"
                    )

    def copy_files(self) -> None:
        super().copy_files()
        # The installer runs as Administrator, but the Task Scheduler service
        # runs as the current user (RunLevel Limited). Grant that user write
        # access to the browser directory and index.html — setup_url_base_folder()
        # creates a URL_BASE subfolder inside browser/ (requires directory write),
        # and update_base_href() patches <base href> for URL_BASE.
        username = os.environ.get("USERNAME", "")
        browser_dir = _INSTALL_DIR / "frontend-build" / "browser"
        index_html = browser_dir / "index.html"
        if username and browser_dir.exists():
            for target in [browser_dir, index_html]:
                if not target.exists():
                    continue
                result = subprocess.run(
                    ["icacls", str(target), "/grant", f"{username}:(W)"],
                    capture_output=True,
                    text=True,
                )
                if result.returncode != 0:
                    print_warning(
                        f"Could not set write permissions on {target.name}:"
                        f" {result.stderr.strip()}"
                    )

    def download_ffmpeg_binary(self) -> None:
        super().download_ffmpeg_binary()
        # Trailarr keeps ffmpeg in bin\ up to date while it runs, as the
        # current user (RunLevel Limited). Grant that user modify access.
        username = os.environ.get("USERNAME", "")
        if not username:
            return
        result = subprocess.run(
            ["icacls", str(self.bin_dir), "/grant", f"{username}:(OI)(CI)M"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            print_warning(
                "Could not set write permissions on bin:"
                f" {result.stderr.strip()}"
            )

    def create_service(self, port: int) -> None:
        exe = (
            _INSTALL_DIR / "backend" / ".venv" / "Scripts" / "trailarr.exe"
        )
        script = _INSTALL_DIR / "scripts" / "start" / "start.py"
        username = os.environ.get("USERNAME", "")
        if not username:
            raise RuntimeError(
                "Could not determine current Windows username"
            )

        ps = build_register_task_ps(exe, script, username)
        with step_context("Registering Task Scheduler startup task"):
            result = subprocess.run(
                ["powershell.exe", "-NonInteractive", "-Command", ps],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f"Failed to register task:\n{result.stderr.strip()}"
                )
        print_info(f"Task Scheduler startup task registered for {username}")
        # S4U runs without network credentials — flag the limitation for
        # users whose media lives on a NAS.
        print_warning(
            "The Trailarr task runs without network credentials (S4U logon):"
            " mapped drives and password-protected network shares will NOT be"
            " accessible. If your media is on a network share, re-register the"
            " task with a password-based logon"
            " (Task Scheduler > Trailarr > Properties > 'Run whether user is"
            " logged on or not' with your password), or mount the media"
            " locally."
        )

    def install_cli(self) -> None:
        with step_context("Installing trailarr CLI command"):
            cli_src = _INSTALL_DIR / "scripts" / "cli" / "trailarr_cli.py"
            python_exec = self._python_exec()

            # Copy python.exe → trailarr.exe so Task Manager shows "trailarr.exe"
            # instead of "python.exe".  The copy is self-contained inside the venv.
            import shutil

            trailarr_exe = python_exec.parent / "trailarr.exe"
            shutil.copy2(python_exec, trailarr_exe)

            # Create trailarr.cmd in the install dir
            cmd_wrapper = _INSTALL_DIR / "trailarr.cmd"
            cmd_wrapper.write_text(
                f'@echo off\n"{python_exec}" "{cli_src}" %*\n',
                encoding="utf-8",
            )

            # Add install dir to system PATH if not already present
            _add_to_system_path(str(_INSTALL_DIR))
        print_info(f"CLI installed: {cmd_wrapper}")


def _add_to_system_path(new_path: str) -> None:
    """Add a directory to the Windows system PATH (machine-level) if not already present."""
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        )
        current, _ = winreg.QueryValueEx(key, "Path")
        if new_path.lower() not in current.lower():
            winreg.SetValueEx(
                key, "Path", 0, winreg.REG_EXPAND_SZ, current + ";" + new_path
            )
            print_info(
                f"Added {new_path} to system PATH (restart shell to take"
                " effect)"
            )
        winreg.CloseKey(key)
    except Exception as e:
        print_warning(f"Could not update system PATH automatically: {e}")
        print_warning(f"Add manually: {new_path}")
