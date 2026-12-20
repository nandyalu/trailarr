# Direct Installation

{{ version_badge("upd", "0.10.0") }}

Trailarr supports native direct installation on **Linux, macOS, and Windows** — no Docker required.
The only prerequisite is [`uv`](https://docs.astral.sh/uv/), a fast Python package manager that also manages Python versions.

!!! tip "Need more control?"
    See the [Build and Install](self-install.md) guide if the installer script doesn't work in your
    environment, or if you want to set up each step manually.

!!! info "System Requirements"
    - Linux (Ubuntu 20.04+ / Debian 11+ / Fedora 38+ / Arch), macOS 13+, or Windows 10/11
    - Internet connection
    - At least 2 GB of free disk space
    - For GPU hardware acceleration: NVIDIA, Intel, or AMD GPU (optional)

---

## Step 1 — Install uv

=== "Linux / macOS"

    ```bash
    curl -LsSf https://astral.sh/uv/install.sh | sh
    ```
    Then restart your shell (or run `source ~/.bashrc` / `source ~/.zshrc`).

=== "Windows"

    Open PowerShell and run:
    ```powershell
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    ```
    Restart PowerShell after installation.

---

## Step 2 — Install Trailarr

!!! success "sudo/Admin"
    Trailarr installation script requires sudo/admin permissions so that it can install to set proper permissions as well as configure it to startup on boot. However, the actual app is run as a non-root user on linux and macOS, and as the installing user on Windows.

=== "Linux / macOS"

    ```bash
    curl -LsSf https://raw.githubusercontent.com/nandyalu/trailarr/main/install.sh | sudo sh
    ```

=== "Windows"

    !!! warning ""
        Needs to be run from an elevated PowerShell (Run as Administrator)

    ```powershell
    Set-ExecutionPolicy Bypass -Scope Process -Force
    irm https://raw.githubusercontent.com/nandyalu/trailarr/main/install.ps1 | iex
    ```

The installer will:

1. Download the latest release (includes pre-built web interface) and verify its checksum
2. Set up an isolated Python environment with `uv sync`
3. Download the correct ffmpeg static binary for your OS and CPU architecture
4. Automatically select an available port starting from `7889`
5. Create and start a system service (systemd / launchd / Task Scheduler)
6. Detect GPU hardware and display driver installation instructions

!!! tip "Re-running the installer"
    Re-running the installer over an existing install is safe: it stops the running service first, keeps your configured port, and preserves any settings you have changed (log level, monitor interval, etc.). Only the application files and recorded version are refreshed.

!!! note "Installing a specific version"
    Set `TRAILARR_VERSION` to pin a release instead of installing the latest:

    ```bash
    # Linux / macOS
    curl -LsSf https://raw.githubusercontent.com/nandyalu/trailarr/main/install.sh | sudo TRAILARR_VERSION=v0.9.9 sh
    ```

    ```powershell
    # Windows (before running the installer)
    $env:TRAILARR_VERSION = 'v0.9.9'
    ```

---

## Directory Structure

=== "Linux"

    ```
    /opt/trailarr/              # Application
    ├── backend/                # Python source + .venv/
    ├── frontend-build/         # Web interface
    ├── bin/                    # ffmpeg, ffprobe
    └── scripts/                # start.py, cli/

    /var/lib/trailarr/          # Data (persists across updates)
    ├── trailarr.db             # SQLite database
    ├── .env                    # Configuration
    ├── backups/                # Automatic DB backups (30 kept)
    ├── logs/                   # Application logs
    └── web/images/             # Downloaded images

    /etc/systemd/system/trailarr.service
    ```

=== "macOS"

    ```
    /usr/local/opt/trailarr/    # Application
    ├── backend/                # Python source + .venv/
    ├── frontend-build/         # Web interface
    ├── bin/                    # ffmpeg, ffprobe
    └── scripts/                # start.py, cli/

    ~/.local/share/trailarr/    # Data (persists across updates)
    ├── trailarr.db
    ├── .env
    ├── backups/
    ├── logs/
    └── web/images/

    ~/Library/LaunchAgents/com.trailarr.app.plist
    ```

=== "Windows"

    ```
    C:\Program Files\Trailarr\  # Application
    ├── backend\                # Python source + .venv\
    ├── frontend-build\         # Web interface
    ├── bin\                    # ffmpeg.exe, ffprobe.exe
    └── scripts\                # start.py, cli\

    C:\ProgramData\Trailarr\    # Data (persists across updates)
    ├── trailarr.db
    ├── .env
    ├── backups\
    ├── logs\
    └── web\images\

    Task Scheduler task: "Trailarr"
    ```

---

## Service Management

Use the `trailarr` CLI that is installed automatically:

```bash
trailarr run             # Start the service
trailarr stop            # Stop the service
trailarr restart         # Restart the service
trailarr status          # Show current status
trailarr logs            # Show last 50 log lines
trailarr logs 200        # Show last 200 log lines
trailarr version         # Show installed and latest versions
trailarr update          # Update to the latest version
trailarr update vX.Y.Z   # Install a specific version
trailarr update --force  # Reinstall even if already up to date
trailarr uninstall       # Remove Trailarr
```

!!! note "Windows"
    On Windows, open a PowerShell with Administrator rights before running `trailarr` commands
    that affect the service (run, stop, restart, update, uninstall).

!!! warning "Windows: media on network shares"
    The Trailarr startup task runs without stored network credentials (S4U logon), so mapped drives and password-protected network shares are **not** accessible to it. If your media lives on a network share, open **Task Scheduler → Trailarr → Properties** and select *"Run whether user is logged on or not"* (which stores your password), or mount the media on a local path.

You can also use OS-native tools directly:

=== "Linux"

    ```bash
    sudo systemctl start trailarr
    sudo systemctl stop trailarr
    sudo systemctl status trailarr
    sudo journalctl -u trailarr -f          # Follow live logs
    ```

=== "macOS"

    The service is a LaunchAgent in your user's launchd session:

    ```bash
    launchctl kickstart gui/$(id -u)/com.trailarr.app   # Start
    launchctl bootout gui/$(id -u)/com.trailarr.app     # Stop
    launchctl print gui/$(id -u)/com.trailarr.app       # Status
    tail -f ~/Library/Logs/trailarr/trailarr.log
    ```

    After a stop, load it again with:

    ```bash
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.trailarr.app.plist
    ```

=== "Windows"

    ```powershell
    Start-ScheduledTask -TaskName 'Trailarr'
    Stop-ScheduledTask -TaskName 'Trailarr'
    (Get-ScheduledTask -TaskName 'Trailarr').State
    Get-Content "C:\ProgramData\Trailarr\logs\trailarr.log" -Tail 50 -Wait
    ```

---

## GPU Hardware Acceleration

At the end of installation, Trailarr detects your GPU hardware and displays the exact
commands needed to install drivers.  **Drivers are not installed automatically** — you
review and run the commands yourself.

After installing drivers, restart Trailarr and enable hardware acceleration in
**Settings → Video Processing**.

### Supported acceleration

| GPU | Linux | macOS | Windows |
|---|---|---|---|
| NVIDIA | CUDA / NVENC | — | NVENC |
| Intel | VAAPI | Metal (built-in) | DirectX |
| AMD | VAAPI | Metal (built-in) | DirectX |

### Common driver commands

=== "NVIDIA (Linux)"

    ```bash
    # Ubuntu / Debian
    sudo apt install nvidia-driver-535

    # Fedora
    sudo dnf install akmod-nvidia

    # Arch
    sudo pacman -S nvidia
    ```

=== "Intel (Linux)"

    ```bash
    # Ubuntu / Debian
    sudo apt install intel-media-va-driver intel-media-va-driver-non-free libva-drm2

    # Fedora
    sudo dnf install intel-media-driver libva

    # Arch
    sudo pacman -S intel-media-driver libva
    ```

=== "AMD (Linux)"

    ```bash
    # Ubuntu / Debian
    sudo apt install mesa-va-drivers libva-drm2

    # Fedora
    sudo dnf install mesa-va-drivers libva

    # Arch
    sudo pacman -S mesa libva
    ```

=== "Windows"

    - **NVIDIA** — [GeForce Experience](https://www.nvidia.com/en-us/geforce/geforce-experience/) or [nvidia.com/drivers](https://www.nvidia.com/Download/index.aspx)
    - **AMD** — [AMD Adrenalin Software](https://www.amd.com/en/support)
    - **Intel** — [Intel Graphics Driver](https://www.intel.com/content/www/us/en/download-center/home.html)

!!! note "macOS"
    Metal hardware acceleration is built-in — no extra drivers are needed.

---

## Configuration

All settings can be changed from the **Trailarr web interface** after installation.
The configuration file is at:

| OS | Path |
|---|---|
| Linux | `/var/lib/trailarr/.env` |
| macOS | `~/.local/share/trailarr/.env` |
| Windows | `C:\ProgramData\Trailarr\.env` |

!!! note ""
    Restart the Trailarr service after editing `.env` manually.

---

## Updating

```bash
trailarr version           # Check for updates without installing anything
trailarr update            # Update to the latest release
trailarr update vX.Y.Z     # Install a specific version
trailarr update --force    # Reinstall even if already up to date
```

An update will:

1. Check the target release — if you are already on it, nothing is changed
2. Stop the service
3. Back up your database and `.env` to the `backups/` folder
4. Download the release and verify its checksum
5. Swap in the new application files and run `uv sync` to update Python dependencies
6. Restart the service

If any step fails, the previous version is automatically restored and the service restarted — a failed update never leaves a broken install. Your data directory is **never modified** during an update.

### ffmpeg updates

{{ version_badge("add", "0.15.2") }}

Trailarr keeps ffmpeg and ffprobe in the `bin` folder of the install folder up to date. The [FFmpeg Update](../../user-guide/tasks/index.md#ffmpeg-update) task runs 1 minute after the start and then every 7 days. When a newer build is published, the task downloads it, checks its checksum and replaces the old files. When ffmpeg is missing, the same task downloads it, and tries again every hour until ffmpeg is there. Until the new ffmpeg is installed and starts, Trailarr keeps using the ffmpeg that it has.

Trailarr does not change an ffmpeg that you installed yourself. When `FFMPEG_PATH` points to an ffmpeg in another folder, or ffmpeg is on the system PATH, Trailarr uses that ffmpeg and does not schedule the task.

---

## Uninstalling

```bash
trailarr uninstall
```

You will be asked to confirm before anything is removed, and separately asked
whether to also delete your data directory (database, backups, config).
This removes the application, service, and CLI.

---

## Troubleshooting

### Service won't start

```bash
# Linux
sudo journalctl -u trailarr -n 100

# macOS
cat ~/Library/Logs/trailarr/trailarr.log

# Windows (PowerShell)
Get-Content "C:\ProgramData\Trailarr\logs\trailarr.log" -Tail 100
```

Common causes: port already in use, database corruption, missing `uv` or ffmpeg.

### Port conflict

Edit the `.env` file and change `APP_PORT`, then restart the service.

```bash
# Check what's on port 7889
# Linux / macOS
lsof -i :7889
# Windows
netstat -ano | findstr :7889
```

### Permission errors (Linux)

```bash
sudo chown -R trailarr:trailarr /opt/trailarr /var/lib/trailarr
```

### GPU acceleration not working

Verify drivers are installed and detected at startup:

```bash
# NVIDIA
nvidia-smi

# Intel / AMD (Linux)
vainfo

# Check Trailarr logs for "GPU detected" lines
trailarr logs 100
```

Then confirm hardware acceleration is enabled in **Settings → Video Processing**.

---

## Comparison: Direct vs Docker

| | Docker | Direct |
|---|---|---|
| **Setup complexity** | Easy | Moderate (uv required) |
| **GPU support** | Complex in LXC/Proxmox | Native (direct driver access) |
| **Performance** | Good | Optimal (no container overhead) |
| **Resource usage** | Higher | Lower |
| **Updates** | `docker pull` | `trailarr update` |
| **System integration** | Isolated | Native service (systemd / launchd / SCM) |
| **Best for** | Quick setup, isolated environments | Maximum performance, complex GPU setups |

Choose direct installation when you need full GPU hardware access, run in an
environment where Docker GPU passthrough is difficult (e.g., Proxmox LXC), or
simply prefer a native system service.
