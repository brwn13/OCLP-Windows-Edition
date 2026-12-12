<div align="center">
             <img src="docs/images/OC-Patcher.png" alt="OCLP Windows Edition Logo" width="220" />
             <h1>OCLP Windows Edition</h1>
             <p><strong>OpenCore Legacy Patcher</strong> adaptado nativamente para Windows 10 y Windows 11</p>
</div>

Port nativo de **OpenCore Legacy Patcher (OCLP)** para **Windows**, con interfaz gráfica moderna (`wxPython`, modo claro/oscuro automático) y herramientas integradas del sistema (`PowerShell CIM/Storage`, `diskpart`, `Explorer`, `Win32 API`).

> **Port comunitario no oficial para Windows** (no afiliado ni respaldado por Dortania, Dhinak G, Mykola Grymalyuk ni Apple).  
> Basado en [dortania/OpenCore-Legacy-Patcher](https://github.com/dortania/OpenCore-Legacy-Patcher) bajo licencia **BSD-4-Clause** ([LICENSE.txt](LICENSE.txt)). Documentación original en [README-UPSTREAM.md](README-UPSTREAM.md).  
> *This product includes software developed by Dortania and OpenCore Legacy Patcher contributors.*

---

## Características

- **Build and Install OpenCore**: Genera configuraciones completas `EFI/OC` (`config.plist`, kexts, drivers, ACPI, SMBIOS con generador offline o `macserial.exe`) para cualquier Mac soportado y las instala en particiones EFI/FAT32 usando `diskpart`.
- **Create macOS Installer**: Descarga instaladores oficiales desde AppleDB (`sucatalog`) y formatea/prepara memorias USB en GPT (`EFI` FAT32 + partición de datos `ExFAT`) desde Windows.
- **Mount & Edit EFI (En vivo)**:
  - Lista automáticamente todas las particiones EFI/FAT32 conectadas (priorizando memorias USB).
  - Monta y desmonta particiones EFI ocultas con `diskpart`.
  - Árbol de archivos en vivo para agregar archivos (`.aml`, `.efi`), agregar carpetas (`.kext`), eliminar, abrir en el Explorador o hacer **Backup EFI**.
  - Editor integrado de `config.plist` con **validación XML/plist antes de guardar** y respaldo automático `.bak`.
- **Settings y UI moderna**: Cuadrícula de tarjetas 2×2 con detección automática de tema claro/oscuro de Windows.

> **Nota:** El parcheo post-instalación del volumen raíz de macOS (*Post-Install Root Patching*) debe ejecutarse dentro de macOS en el Mac destino.

---

## Requisitos

- **Usando el `.exe` (Releases)**: Windows 10 / 11 (64-bit) y permisos de Administrador (el ejecutable los solicita automáticamente vía UAC para `diskpart` y montaje EFI).
- **Ejecutando o modificando desde el código fuente**:
  - Windows 10 / 11 (64-bit)
  - Python 3.10 – 3.12 (probado con Python 3.12.10)

---

## Cómo ejecutar desde código fuente

```powershell
git clone https://github.com/brwn13/OCLP-Windows-Edition.git
cd OCLP-Windows-Edition
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.txt
.\Run-OCLP-Windows.bat
```

*(Para operaciones con discos/EFI, abre la terminal como Administrador).*

---

## Cómo compilar `OCLP-Windows-Edition.exe`

Ejecuta [Build-Windows.bat](Build-Windows.bat) o corre manualmente:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm OpenCore-Patcher-Windows.spec
```

El ejecutable final se generará en `dist\OCLP-Windows-Edition.exe`.

---

## Estructura clave para colaboradores

- [OpenCore-Patcher-Windows.py](OpenCore-Patcher-Windows.py): Punto de entrada de la app en Windows.
- [OpenCore-Patcher-Windows.spec](OpenCore-Patcher-Windows.spec): Configuración de PyInstaller (`uac_admin=True`, icono y `tzdata`).
- [opencore_legacy_patcher/support/win_tools.py](opencore_legacy_patcher/support/win_tools.py): Backend nativo de Windows (`diskpart`, PowerShell `Get-Disk`/`Get-Partition`/`Get-CimInstance`, Explorer, generador SMBIOS).
- [opencore_legacy_patcher/wx_gui/gui_efi_editor.py](opencore_legacy_patcher/wx_gui/gui_efi_editor.py): Ventana **Mount & Edit EFI** y editor/validador de `config.plist`.
- [opencore_legacy_patcher/wx_gui/gui_main_menu.py](opencore_legacy_patcher/wx_gui/gui_main_menu.py): Menú principal moderno para Windows.
- [opencore_legacy_patcher/wx_gui/gui_support.py](opencore_legacy_patcher/wx_gui/gui_support.py): Tema claro/oscuro, carga de `.icns` con Pillow y utilidades UI de Windows.
