"""
win_tools.py: Windows-native helper utilities using built-in Windows tools
(PowerShell CIM/Storage, diskpart, Explorer, Win32 APIs, and pure-Python fallbacks)
"""

import ctypes
import json
import logging
import os
import random
import shutil
import string
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Optional


_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

# Apple base34 charset (excludes B, I, O, S to match Apple serial conventions)
_APPLE_CHARS = "0123456789ACDEFGHJKLMNPQRTUVWXYZ"

_EFI_GPT_GUID = "{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}"


def is_admin() -> bool:
    """Return True if the current Windows process has Administrator privileges."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def reveal_in_explorer(path: str | Path) -> None:
    """Reveal a file or open a directory in Windows Explorer."""
    target = Path(path).resolve()
    if target.is_file():
        subprocess.Popen(["explorer", f"/select,{target}"])
    elif target.exists():
        subprocess.Popen(["explorer", str(target)])
    elif target.parent.exists():
        subprocess.Popen(["explorer", str(target.parent)])


def generate_macserial(model: str, macserial_exe: Optional[Path] = None) -> tuple[str, str]:
    """
    Generate a syntactically valid Apple Serial Number (12 chars) and MLB (17 chars).
    Uses macserial.exe if present; otherwise generates a valid Apple-format SN + MLB offline.
    """
    if macserial_exe and Path(macserial_exe).exists():
        try:
            proc = subprocess.run(
                [str(macserial_exe), "--generate", "--model", model, "--num", "1"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=_CREATE_NO_WINDOW,
            )
            parts = proc.stdout.decode(errors="ignore").strip().split(" | ")
            if len(parts) == 2 and len(parts[0]) >= 11 and len(parts[1]) >= 17:
                return parts[0], parts[1]
        except Exception as e:
            logging.warning(f"macserial.exe failed, falling back to Python generator: {e}")

    # Pure-Python Apple-format Serial (12 chars: PP Y W SSS CCCC) & MLB (17 chars)
    # Plant codes commonly used by Apple (C02, FVF, C07, G8W, YM0)
    plant = random.choice(["C02", "FVF", "C07", "C1M"])
    year_code = random.choice("CDFGJKLMNPQRTVWXYZ")
    week_code = random.choice("123456789CDFGHJKLMNPQRTVWXYZ")
    unique = "".join(random.choices(_APPLE_CHARS, k=3))
    # Last 4 chars encode model family deterministically-ish from model name
    model_hash = sum(ord(c) for c in (model or "MacBookPro"))
    suffix = "".join(_APPLE_CHARS[(model_hash + i * 7) % len(_APPLE_CHARS)] for i in range(4))
    serial = f"{plant}{year_code}{week_code}{unique}{suffix}"

    mlb_prefix = f"{plant}{random.choice('0123456789')}{random.choice('0123456789')}{random.choice('12345')}"
    mlb_body = "".join(random.choices(_APPLE_CHARS, k=11))
    mlb = (mlb_prefix + mlb_body)[:17]
    return serial, mlb


def _run_powershell_json(ps_script: str, timeout: int = 20):
    """Execute a PowerShell snippet and parse its JSON stdout."""
    cmd = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        ps_script,
    ]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_CREATE_NO_WINDOW,
        timeout=timeout,
    )
    raw = proc.stdout.decode("utf-8", errors="ignore").strip()
    if not raw:
        return None
    return json.loads(raw)


def _human_fmt(num: int) -> str:
    val = float(num)
    for unit in ["B", "KB", "MB", "GB", "TB", "PB"]:
        if abs(val) < 1000.0:
            return f"{val:3.1f} {unit}"
        val /= 1000.0
    return f"{val:.1f} EB"


def list_windows_disks() -> dict:
    """
    Enumerate physical disks and their EFI/FAT32 partitions on Windows
    in the exact dict format expected by install.disk_installation & gui_install_oc.
    """
    ps_script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$disks = Get-Disk | Sort-Object Number | ForEach-Object {
    $d = $_
    $parts = Get-Partition -DiskNumber $d.Number | Sort-Object PartitionNumber | ForEach-Object {
        $p = $_
        $vol = Get-Volume -Partition $p
        [PSCustomObject]@{
            PartitionNumber = [int]$p.PartitionNumber
            DriveLetter     = if ($p.DriveLetter) { [string]$p.DriveLetter } else { "" }
            Size            = [int64]$p.Size
            Type            = [string]$p.Type
            GptType         = [string]$p.GptType
            FileSystem      = if ($vol -and $vol.FileSystem) { [string]$vol.FileSystem } else { "" }
            Label           = if ($vol -and $vol.FileSystemLabel) { [string]$vol.FileSystemLabel } else { "" }
        }
    }
    [PSCustomObject]@{
        Number       = [int]$d.Number
        FriendlyName = [string]$d.FriendlyName
        Size         = [int64]$d.Size
        BusType      = [string]$d.BusType
        MediaType    = [string]$d.MediaType
        PartitionStyle = [string]$d.PartitionStyle
        IsSystem     = [bool]$d.IsSystem
        IsBoot       = [bool]$d.IsBoot
        Partitions   = @($parts)
    }
}
@($disks) | ConvertTo-Json -Depth 4 -Compress
"""
    try:
        data = _run_powershell_json(ps_script)
    except Exception as e:
        logging.error(f"Failed to enumerate Windows disks via PowerShell: {e}")
        return {}

    if not data:
        return {}
    if isinstance(data, dict):
        data = [data]

    supported_disks = {}
    for d in data:
        disk_num = d.get("Number")
        if disk_num is None:
            continue
        disk_id = f"disk{disk_num}"
        disk_size = int(d.get("Size") or 0)
        partitions_dict = {}

        parts = d.get("Partitions") or []
        if isinstance(parts, dict):
            parts = [parts]

        for p in parts:
            part_num = p.get("PartitionNumber")
            if not part_num:
                continue
            part_id = f"{disk_id}s{part_num}"
            gpt_type = (p.get("GptType") or "").lower()
            p_type = (p.get("Type") or "").lower()
            fs = (p.get("FileSystem") or "").upper()
            label = p.get("Label") or ""
            drive_letter = p.get("DriveLetter") or ""
            p_size = int(p.get("Size") or 0)

            is_efi = (gpt_type == _EFI_GPT_GUID) or (p_type == "system")
            is_fat32 = fs in ("FAT32", "FAT")

            if not (is_efi or is_fat32):
                continue

            fs_tag = "EFI" if is_efi else "msdos"
            display_name = label or ("EFI" if is_efi else f"FAT32 ({drive_letter}:)" if drive_letter else "FAT32")
            partitions_dict[part_id] = {
                "fs": fs_tag,
                "type": p.get("Type") or fs_tag,
                "name": display_name,
                "size": p_size,
                "disk_number": disk_num,
                "partition_number": part_num,
                "drive_letter": drive_letter,
            }

        if not partitions_dict:
            continue

        supported_disks[disk_id] = {
            "disk": disk_id,
            "name": d.get("FriendlyName") or f"Disk {disk_num}",
            "size": _human_fmt(disk_size),
            "size_bytes": disk_size,
            "bus_type": d.get("BusType") or "",
            "media_type": d.get("MediaType") or "",
            "disk_number": disk_num,
            "partitions": partitions_dict,
        }

    return supported_disks


def list_windows_usb_disks(min_size_bytes: int = 15032385536) -> dict:
    """
    List removable/USB physical disks >= min_size_bytes (default 14 GB) that are NOT system/boot disks.
    Returns dict keyed by 'diskX' matching macos_installer_handler.InstallerCreation.list_disk_to_format().
    """
    ps_script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$disks = Get-Disk | Where-Object {
    ($_.BusType -eq 'USB' -or $_.IsRemovable -eq $true) -and
    ($_.IsSystem -eq $false) -and ($_.IsBoot -eq $false)
} | Sort-Object Number | ForEach-Object {
    [PSCustomObject]@{
        Number       = [int]$_.Number
        FriendlyName = [string]$_.FriendlyName
        Size         = [int64]$_.Size
        BusType      = [string]$_.BusType
    }
}
@($disks) | ConvertTo-Json -Depth 3 -Compress
"""
    try:
        data = _run_powershell_json(ps_script)
    except Exception as e:
        logging.error(f"Failed to list USB disks on Windows: {e}")
        return {}

    if not data:
        return {}
    if isinstance(data, dict):
        data = [data]

    result = {}
    for d in data:
        disk_num = d.get("Number")
        size_bytes = int(d.get("Size") or 0)
        if disk_num is None or size_bytes < min_size_bytes:
            continue
        disk_id = f"disk{disk_num}"
        result[disk_id] = {
            "identifier": f"\\\\.\\PhysicalDrive{disk_num}",
            "disk_number": disk_num,
            "name": d.get("FriendlyName") or f"USB Drive {disk_num}",
            "size": size_bytes,
        }
    return result


def get_disk_metadata(disk_number: int) -> dict:
    """Return BusType and MediaType for a Windows disk number."""
    ps_script = f"""
$d = Get-Disk -Number {int(disk_number)} -ErrorAction SilentlyContinue
if ($d) {{
    [PSCustomObject]@{{
        BusType = [string]$d.BusType
        MediaType = [string]$d.MediaType
        FriendlyName = [string]$d.FriendlyName
    }} | ConvertTo-Json -Compress
}}
"""
    try:
        data = _run_powershell_json(ps_script)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _find_free_drive_letter() -> str:
    """Return an unused Windows drive letter (preferring Z..M)."""
    used = {f"{c}:" for c in string.ascii_uppercase if Path(f"{c}:\\").exists()}
    for letter in reversed("MNOPQRSTUVWXYZ"):
        if f"{letter}:" not in used:
            return letter
    raise RuntimeError("No free drive letters available to mount EFI partition")


def _run_diskpart(script_lines: list[str]) -> subprocess.CompletedProcess:
    """Write a temporary diskpart script and execute it."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="ascii") as tf:
        tf.write("\n".join(script_lines) + "\n")
        script_path = tf.name
    try:
        return subprocess.run(
            ["diskpart", "/s", script_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=_CREATE_NO_WINDOW,
        )
    finally:
        try:
            Path(script_path).unlink(missing_ok=True)
        except Exception:
            pass


def mount_efi_partition_windows(disk_number: int, partition_number: int) -> tuple[Path, Optional[str]]:
    """
    Ensure a Windows partition has a drive letter.
    Returns (mount_root_path, temp_letter_if_assigned).
    """
    ps_script = f"""
$p = Get-Partition -DiskNumber {int(disk_number)} -PartitionNumber {int(partition_number)} -ErrorAction SilentlyContinue
if ($p -and $p.DriveLetter) {{ [string]$p.DriveLetter }}
"""
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_CREATE_NO_WINDOW,
    )
    existing = proc.stdout.decode(errors="ignore").strip()
    if existing and len(existing) == 1 and existing.isalpha():
        return Path(f"{existing.upper()}:\\"), None

    letter = _find_free_drive_letter()
    dp = _run_diskpart([
        f"select disk {int(disk_number)}",
        f"select partition {int(partition_number)}",
        f"assign letter={letter}",
    ])
    if dp.returncode != 0:
        out = dp.stdout.decode(errors="ignore")
        raise RuntimeError(f"diskpart failed to assign letter {letter}: {out}")

    return Path(f"{letter}:\\"), letter


def unmount_efi_partition_windows(disk_number: int, partition_number: int, letter: Optional[str]) -> None:
    """Remove a temporary drive letter assigned to an EFI partition."""
    if not letter:
        return
    dp = _run_diskpart([
        f"select disk {int(disk_number)}",
        f"select partition {int(partition_number)}",
        f"remove letter={letter}",
    ])
    if dp.returncode != 0:
        logging.warning(f"diskpart failed to remove letter {letter}: {dp.stdout.decode(errors='ignore')}")


def format_usb_gpt_windows(disk_number: int, label: str = "OCLP-USB") -> tuple[Path, Path]:
    """
    Clean a USB disk, convert to GPT, and create:
      - Partition 1: 200 MB FAT32 EFI System Partition (mounted temporarily)
      - Partition 2: ExFAT primary data partition for the macOS installer payload
    Returns (efi_root_path, data_root_path).
    """
    efi_letter = _find_free_drive_letter()
    # Pick a second free letter different from efi_letter
    used = {f"{c}:" for c in string.ascii_uppercase if Path(f"{c}:\\").exists()}
    used.add(f"{efi_letter}:")
    data_letter = next((c for c in reversed("DEFGHIJKLMNOPQRSTUVWXYZ") if f"{c}:" not in used), None)
    if not data_letter:
        raise RuntimeError("No free drive letters available for USB formatting")

    safe_label = "".join(c for c in label if c.isalnum() or c in "-_")[:11] or "OCLP-USB"

    dp = _run_diskpart([
        f"select disk {int(disk_number)}",
        "clean",
        "convert gpt",
        "create partition efi size=200",
        'format quick fs=fat32 label="EFI"',
        f"assign letter={efi_letter}",
        "create partition primary",
        f'format quick fs=exfat label="{safe_label}"',
        f"assign letter={data_letter}",
    ])
    if dp.returncode != 0:
        out = dp.stdout.decode(errors="ignore")
        raise RuntimeError(f"diskpart failed to format disk {disk_number}: {out}")

    return Path(f"{efi_letter}:\\"), Path(f"{data_letter}:\\")


def probe_windows_hardware() -> dict:
    """
    Query basic hardware info via PowerShell Get-CimInstance for Computer.probe() on Windows.
    """
    ps_script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$cs   = Get-CimInstance Win32_ComputerSystem | Select-Object -First 1 Manufacturer, Model
$bios = Get-CimInstance Win32_BIOS | Select-Object -First 1 Manufacturer, SMBIOSBIOSVersion
$cpu  = Get-CimInstance Win32_Processor | Select-Object -First 1 Name
$uuid = (Get-CimInstance Win32_ComputerSystemProduct | Select-Object -First 1 UUID).UUID
[PSCustomObject]@{
    Manufacturer = if ($cs.Manufacturer) { [string]$cs.Manufacturer } else { "Windows" }
    Model        = if ($cs.Model) { [string]$cs.Model } else { "WindowsPC" }
    BiosVendor   = if ($bios.Manufacturer) { [string]$bios.Manufacturer } else { "Unknown" }
    CpuName      = if ($cpu.Name) { [string]$cpu.Name } else { "x86_64 Processor" }
    UUID         = if ($uuid) { [string]$uuid } else { "00000000-0000-0000-0000-000000000000" }
} | ConvertTo-Json -Compress
"""
    try:
        data = _run_powershell_json(ps_script, timeout=10)
        if isinstance(data, dict):
            return data
    except Exception as e:
        logging.warning(f"Windows CIM hardware probe failed: {e}")

    return {
        "Manufacturer": "Windows",
        "Model": "WindowsPC",
        "BiosVendor": "Windows",
        "CpuName": os.environ.get("PROCESSOR_IDENTIFIER", "x86_64 Processor"),
        "UUID": "00000000-0000-0000-0000-000000000000",
    }
