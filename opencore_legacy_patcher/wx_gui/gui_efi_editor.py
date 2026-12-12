"""
gui_efi_editor.py: Live EFI Partition Manager & config.plist Editor for Windows
"""

import os
import plistlib
import shutil
import threading
import logging
from datetime import datetime
from pathlib import Path

import wx

from .. import constants
from ..support import win_tools
from ..wx_gui import gui_main_menu, gui_support


_EDITABLE_EXTENSIONS = {".plist", ".txt", ".json", ".log", ".dsl", ".xml", ".md"}


class EFIEditorFrame(wx.Frame):
    """
    Live EFI Partition Manager & Editor:
    - Enumerate connected USB/internal disks and EFI/FAT32 partitions
    - Mount / Unmount EFI partitions cleanly using Windows diskpart
    - Browse, add files/kext folders, delete, backup, or open EFI in Explorer
    - Edit & validate config.plist (XML/plist syntax check + automatic .bak backup)
    """

    def __init__(
        self,
        parent: wx.Frame,
        title: str,
        global_constants: constants.Constants,
        screen_location: tuple = None,
    ) -> None:
        logging.info("Initializing Live EFI Editor Frame")
        super().__init__(
            parent,
            title=f"{title} — Mount & Edit EFI",
            size=(940, 640),
            style=wx.DEFAULT_FRAME_STYLE,
        )
        self.SetMinSize((800, 520))
        self.constants: constants.Constants = global_constants
        self.title: str = title
        self.theme: dict = gui_support.get_windows_theme()

        gui_support.GenerateMenubar(self, global_constants).generate()

        self.disk_entries: list[dict] = []
        self.mounted_root: Path | None = None
        self.mounted_disk_num: int | None = None
        self.mounted_part_num: int | None = None
        self.temp_letter: str | None = None
        self.current_file: Path | None = None
        self.tree_paths: dict[wx.TreeItemId, Path] = {}

        self._build_ui()
        self.Bind(wx.EVT_CLOSE, self._on_close)

        self.Centre()
        self.Show()
        self._refresh_disks()

    def _build_ui(self) -> None:
        panel = wx.Panel(self)
        panel.SetBackgroundColour(self.theme["bg"])
        panel.SetForegroundColour(self.theme["fg"])

        root_sizer = wx.BoxSizer(wx.VERTICAL)

        # --- Top Bar: Disk/EFI Selector & Actions ---
        top_card = wx.Panel(panel, style=wx.BORDER_SIMPLE)
        top_card.SetBackgroundColour(self.theme["card_bg"])
        top_sizer = wx.BoxSizer(wx.VERTICAL)

        row1 = wx.BoxSizer(wx.HORIZONTAL)
        disk_lbl = wx.StaticText(top_card, label="Target EFI / USB Partition:")
        disk_lbl.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_BOLD))
        self.disk_choice = wx.Choice(top_card, choices=["Scanning disks..."])
        self.disk_choice.SetSelection(0)
        self.disk_choice.Bind(wx.EVT_CHOICE, self._on_disk_selection_changed)

        self.status_badge = wx.StaticText(top_card, label="Not mounted")
        self.status_badge.SetFont(gui_support.font_factory(12, wx.FONTWEIGHT_BOLD))
        self.status_badge.SetForegroundColour(self.theme["fg_muted"])

        row1.Add(disk_lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        row1.Add(self.disk_choice, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 12)
        row1.Add(self.status_badge, 0, wx.ALIGN_CENTER_VERTICAL)

        row2 = wx.BoxSizer(wx.HORIZONTAL)
        self.refresh_disks_btn = wx.Button(top_card, label="Refresh Disks")
        self.mount_btn = wx.Button(top_card, label="Mount EFI")
        self.unmount_btn = wx.Button(top_card, label="Unmount EFI")
        self.explorer_btn = wx.Button(top_card, label="Open in Explorer")
        self.backup_btn = wx.Button(top_card, label="Backup EFI...")

        self.unmount_btn.Disable()
        self.explorer_btn.Disable()
        self.backup_btn.Disable()

        self.refresh_disks_btn.Bind(wx.EVT_BUTTON, lambda e: self._refresh_disks())
        self.mount_btn.Bind(wx.EVT_BUTTON, self._on_mount)
        self.unmount_btn.Bind(wx.EVT_BUTTON, self._on_unmount)
        self.explorer_btn.Bind(wx.EVT_BUTTON, self._on_open_explorer)
        self.backup_btn.Bind(wx.EVT_BUTTON, self._on_backup_efi)

        for btn in (self.refresh_disks_btn, self.mount_btn, self.unmount_btn, self.explorer_btn, self.backup_btn):
            row2.Add(btn, 0, wx.RIGHT, 8)

        top_sizer.Add(row1, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        top_sizer.Add(row2, 0, wx.EXPAND | wx.ALL, 10)
        top_card.SetSizer(top_sizer)
        root_sizer.Add(top_card, 0, wx.EXPAND | wx.ALL, 10)

        # --- Center Splitter: EFI Tree (Left) + File/Plist Editor (Right) ---
        splitter = wx.SplitterWindow(panel, style=wx.SP_LIVE_UPDATE | wx.SP_3D)
        splitter.SetMinimumPaneSize(240)

        # Left Pane
        left_pane = wx.Panel(splitter)
        left_pane.SetBackgroundColour(self.theme["card_bg"])
        left_sizer = wx.BoxSizer(wx.VERTICAL)

        tree_header = wx.StaticText(left_pane, label="EFI Structure")
        tree_header.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_BOLD))
        left_sizer.Add(tree_header, 0, wx.LEFT | wx.TOP | wx.RIGHT, 8)

        self.tree = wx.TreeCtrl(left_pane, style=wx.TR_DEFAULT_STYLE | wx.TR_HAS_BUTTONS)
        self.tree.SetBackgroundColour(self.theme["editor_bg"])
        self.tree.SetForegroundColour(self.theme["editor_fg"])
        self.tree.Bind(wx.EVT_TREE_SEL_CHANGED, self._on_tree_select)
        left_sizer.Add(self.tree, 1, wx.EXPAND | wx.ALL, 8)

        tree_btns = wx.BoxSizer(wx.HORIZONTAL)
        self.add_file_btn = wx.Button(left_pane, label="+ File")
        self.add_folder_btn = wx.Button(left_pane, label="+ Kext/Folder")
        self.delete_btn = wx.Button(left_pane, label="Delete")
        self.refresh_tree_btn = wx.Button(left_pane, label="Reload")

        for btn in (self.add_file_btn, self.add_folder_btn, self.delete_btn, self.refresh_tree_btn):
            btn.Disable()
            tree_btns.Add(btn, 1, wx.RIGHT, 4)

        self.add_file_btn.Bind(wx.EVT_BUTTON, self._on_add_file)
        self.add_folder_btn.Bind(wx.EVT_BUTTON, self._on_add_folder)
        self.delete_btn.Bind(wx.EVT_BUTTON, self._on_delete_item)
        self.refresh_tree_btn.Bind(wx.EVT_BUTTON, lambda e: self._populate_tree())

        left_sizer.Add(tree_btns, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        left_pane.SetSizer(left_sizer)

        # Right Pane
        right_pane = wx.Panel(splitter)
        right_pane.SetBackgroundColour(self.theme["card_bg"])
        right_sizer = wx.BoxSizer(wx.VERTICAL)

        self.editor_header = wx.StaticText(right_pane, label="Mount an EFI partition and select config.plist (or any text/plist file) to edit")
        self.editor_header.SetFont(gui_support.font_factory(12, wx.FONTWEIGHT_BOLD))
        right_sizer.Add(self.editor_header, 0, wx.LEFT | wx.TOP | wx.RIGHT, 8)

        self.editor = wx.TextCtrl(
            right_pane,
            value="",
            style=wx.TE_MULTILINE | wx.TE_DONTWRAP | wx.HSCROLL,
        )
        self.editor.SetFont(
            wx.Font(10, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL)
        )
        self.editor.SetBackgroundColour(self.theme["editor_bg"])
        self.editor.SetForegroundColour(self.theme["editor_fg"])
        self.editor.Disable()
        right_sizer.Add(self.editor, 1, wx.EXPAND | wx.ALL, 8)

        editor_btns = wx.BoxSizer(wx.HORIZONTAL)
        self.save_btn = wx.Button(right_pane, label="Validate && Save")
        self.open_ext_btn = wx.Button(right_pane, label="Open External")
        self.save_status = wx.StaticText(right_pane, label="")
        self.save_status.SetForegroundColour(self.theme["fg_muted"])

        self.save_btn.Disable()
        self.open_ext_btn.Disable()

        self.save_btn.Bind(wx.EVT_BUTTON, self._on_save_file)
        self.open_ext_btn.Bind(wx.EVT_BUTTON, self._on_open_external)

        editor_btns.Add(self.save_btn, 0, wx.RIGHT, 8)
        editor_btns.Add(self.open_ext_btn, 0, wx.RIGHT, 12)
        editor_btns.Add(self.save_status, 1, wx.ALIGN_CENTER_VERTICAL)

        right_sizer.Add(editor_btns, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        right_pane.SetSizer(right_sizer)

        splitter.SplitVertically(left_pane, right_pane, 310)
        root_sizer.Add(splitter, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        # --- Bottom Bar ---
        bottom_sizer = wx.BoxSizer(wx.HORIZONTAL)
        hint = wx.StaticText(
            panel,
            label="Tip: .plist files are XML-validated before saving and backed up as .bak automatically.",
        )
        hint.SetFont(gui_support.font_factory(11, wx.FONTWEIGHT_NORMAL))
        hint.SetForegroundColour(self.theme["fg_muted"])

        return_btn = wx.Button(panel, label="Return to Main Menu", size=(160, 30))
        return_btn.Bind(wx.EVT_BUTTON, self._on_return_to_main_menu)

        bottom_sizer.Add(hint, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        bottom_sizer.Add(return_btn, 0, wx.ALIGN_CENTER_VERTICAL)
        root_sizer.Add(bottom_sizer, 0, wx.EXPAND | wx.ALL, 10)

        panel.SetSizer(root_sizer)

    def _refresh_disks(self) -> None:
        self.refresh_disks_btn.Disable()
        self.disk_choice.Set(["Scanning disks..."])
        self.disk_choice.SetSelection(0)

        entries: list[dict] = []

        def _worker():
            disks = win_tools.list_windows_disks()
            # Sort USB disks first so external USB EFI drives are immediately visible
            sorted_disks = sorted(
                disks.values(),
                key=lambda d: (0 if (d.get("bus_type") or "").upper() == "USB" else 1, d.get("disk_number", 99)),
            )
            for d in sorted_disks:
                bus = d.get("bus_type") or "Disk"
                for part_id, p in d.get("partitions", {}).items():
                    letter = p.get("drive_letter") or ""
                    mount_tag = f" ({letter}:)" if letter else " [Unmounted]"
                    label = f"{part_id} — {d['name']} [{bus}] — {p.get('name', 'EFI')}{mount_tag}"
                    entries.append({
                        "label": label,
                        "part_id": part_id,
                        "disk_number": p.get("disk_number"),
                        "partition_number": p.get("partition_number"),
                        "drive_letter": letter,
                    })

        t = threading.Thread(target=_worker)
        t.start()
        gui_support.wait_for_thread(t)

        self.disk_entries = entries
        if entries:
            self.disk_choice.Set([e["label"] for e in entries])
            self.disk_choice.SetSelection(0)
            self.mount_btn.Enable()
            self._update_status_for_selection()
        else:
            self.disk_choice.Set(["No EFI / FAT32 partitions found"])
            self.disk_choice.SetSelection(0)
            self.mount_btn.Disable()
        self.refresh_disks_btn.Enable()

    def _on_disk_selection_changed(self, event: wx.Event) -> None:
        self._update_status_for_selection()

    def _update_status_for_selection(self) -> None:
        idx = self.disk_choice.GetSelection()
        if idx == wx.NOT_FOUND or idx >= len(self.disk_entries):
            return
        entry = self.disk_entries[idx]
        if self.mounted_root and self.mounted_disk_num == entry["disk_number"] and self.mounted_part_num == entry["partition_number"]:
            self.status_badge.SetLabel(f"Mounted at {self.mounted_root}")
            self.status_badge.SetForegroundColour(wx.Colour(46, 160, 67))
        elif entry["drive_letter"]:
            self.status_badge.SetLabel(f"Mounted at {entry['drive_letter']}:\\")
            self.status_badge.SetForegroundColour(wx.Colour(46, 160, 67))
        else:
            self.status_badge.SetLabel("Not mounted")
            self.status_badge.SetForegroundColour(self.theme["fg_muted"])

    def _on_mount(self, event: wx.Event) -> None:
        idx = self.disk_choice.GetSelection()
        if idx == wx.NOT_FOUND or idx >= len(self.disk_entries):
            return

        # Unmount previous temp letter if switching partitions
        self._release_temp_mount()

        entry = self.disk_entries[idx]
        disk_num = entry["disk_number"]
        part_num = entry["partition_number"]

        try:
            mount_root, temp_letter = win_tools.mount_efi_partition_windows(disk_num, part_num)
        except Exception as e:
            wx.MessageBox(
                f"Could not mount {entry['part_id']}.\nMake sure OpenCore Legacy Patcher is running as Administrator.\n\n{e}",
                "Mount Failed",
                wx.OK | wx.ICON_ERROR,
            )
            return

        self.mounted_root = mount_root
        self.mounted_disk_num = disk_num
        self.mounted_part_num = part_num
        self.temp_letter = temp_letter

        self._update_status_for_selection()
        self.explorer_btn.Enable()
        self.backup_btn.Enable()
        self.add_file_btn.Enable()
        self.add_folder_btn.Enable()
        self.delete_btn.Enable()
        self.refresh_tree_btn.Enable()
        if temp_letter:
            self.unmount_btn.Enable()
        else:
            self.unmount_btn.Disable()

        self._populate_tree()

        # Auto-open EFI/OC/config.plist if it exists
        config_plist = mount_root / "EFI" / "OC" / "config.plist"
        if config_plist.exists():
            self._load_file(config_plist)

    def _release_temp_mount(self) -> None:
        if self.temp_letter and self.mounted_disk_num is not None and self.mounted_part_num is not None:
            try:
                win_tools.unmount_efi_partition_windows(self.mounted_disk_num, self.mounted_part_num, self.temp_letter)
            except Exception as e:
                logging.warning(f"Failed to unmount temp EFI letter: {e}")
        self.temp_letter = None
        self.mounted_root = None
        self.mounted_disk_num = None
        self.mounted_part_num = None

    def _on_unmount(self, event: wx.Event) -> None:
        self._release_temp_mount()
        self.tree.DeleteAllItems()
        self.tree_paths.clear()
        self.current_file = None
        self.editor.SetValue("")
        self.editor.Disable()
        self.save_btn.Disable()
        self.open_ext_btn.Disable()
        self.unmount_btn.Disable()
        self.explorer_btn.Disable()
        self.backup_btn.Disable()
        self.add_file_btn.Disable()
        self.add_folder_btn.Disable()
        self.delete_btn.Disable()
        self.refresh_tree_btn.Disable()
        self.editor_header.SetLabel("EFI unmounted.")
        self._refresh_disks()

    def _populate_tree(self) -> None:
        self.tree.DeleteAllItems()
        self.tree_paths.clear()
        if not self.mounted_root or not self.mounted_root.exists():
            return

        efi_dir = self.mounted_root / "EFI"
        base_dir = efi_dir if efi_dir.exists() else self.mounted_root

        root_item = self.tree.AddRoot(base_dir.name or str(base_dir))
        self.tree_paths[root_item] = base_dir
        self._add_tree_children(root_item, base_dir, depth=0)
        self.tree.Expand(root_item)

    def _add_tree_children(self, parent_item: wx.TreeItemId, directory: Path, depth: int) -> None:
        try:
            entries = sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except PermissionError:
            return

        for entry in entries:
            if entry.name.startswith("System Volume Information") or entry.name.startswith("$"):
                continue
            item = self.tree.AppendItem(parent_item, entry.name)
            self.tree_paths[item] = entry
            if entry.is_dir():
                # Avoid huge recursion inside .kext Contents unless user expands later; 3 levels covers EFI/OC/Kexts/*.kext
                if depth < 3:
                    self._add_tree_children(item, entry, depth + 1)
                if entry.name in ("OC", "Kexts", "ACPI", "Drivers", "Tools"):
                    self.tree.Expand(item)

    def _get_selected_dir(self) -> Path | None:
        item = self.tree.GetSelection()
        if item.IsOk() and item in self.tree_paths:
            p = self.tree_paths[item]
            return p if p.is_dir() else p.parent
        if self.mounted_root:
            efi_dir = self.mounted_root / "EFI"
            return efi_dir if efi_dir.exists() else self.mounted_root
        return None

    def _on_tree_select(self, event: wx.Event) -> None:
        item = event.GetItem()
        if not item.IsOk() or item not in self.tree_paths:
            return
        path = self.tree_paths[item]
        if path.is_file() and path.suffix.lower() in _EDITABLE_EXTENSIONS:
            self._load_file(path)

    def _load_file(self, path: Path) -> None:
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            wx.MessageBox(f"Failed to read {path}:\n{e}", "Read Error", wx.OK | wx.ICON_ERROR)
            return
        self.current_file = path
        self.editor_header.SetLabel(f"Editing: {path}")
        self.editor.SetValue(content)
        self.editor.Enable()
        self.save_btn.Enable()
        self.open_ext_btn.Enable()
        self.save_status.SetLabel("")

    def _on_save_file(self, event: wx.Event) -> None:
        if not self.current_file:
            return
        content = self.editor.GetValue()

        if self.current_file.suffix.lower() == ".plist":
            try:
                plistlib.loads(content.encode("utf-8"))
            except Exception as e:
                wx.MessageBox(
                    f"Invalid plist/XML syntax! Save aborted so your EFI stays bootable.\n\n{e}",
                    "Validation Error",
                    wx.OK | wx.ICON_ERROR,
                )
                return

        try:
            bak_path = self.current_file.with_suffix(self.current_file.suffix + ".bak")
            if self.current_file.exists():
                shutil.copy2(self.current_file, bak_path)
            self.current_file.write_text(content, encoding="utf-8")
            self.save_status.SetLabel(f"Saved at {datetime.now().strftime('%H:%M:%S')} (backup: {bak_path.name})")
        except Exception as e:
            wx.MessageBox(f"Failed to save {self.current_file}:\n{e}", "Save Error", wx.OK | wx.ICON_ERROR)

    def _on_open_external(self, event: wx.Event) -> None:
        if self.current_file and self.current_file.exists():
            os.startfile(str(self.current_file))

    def _on_open_explorer(self, event: wx.Event) -> None:
        if not self.mounted_root:
            return
        efi_dir = self.mounted_root / "EFI"
        win_tools.reveal_in_explorer(efi_dir if efi_dir.exists() else self.mounted_root)

    def _on_backup_efi(self, event: wx.Event) -> None:
        if not self.mounted_root:
            return
        src = self.mounted_root / "EFI"
        if not src.exists():
            src = self.mounted_root

        dlg = wx.DirDialog(self, "Choose folder to save EFI backup")
        if dlg.ShowModal() != wx.ID_OK:
            dlg.Destroy()
            return
        dest_parent = Path(dlg.GetPath())
        dlg.Destroy()

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = dest_parent / f"EFI-Backup-{stamp}"
        try:
            shutil.copytree(src, dest, dirs_exist_ok=True)
            wx.MessageBox(f"EFI backed up successfully to:\n{dest}", "Backup Complete", wx.OK | wx.ICON_INFORMATION)
        except Exception as e:
            wx.MessageBox(f"Backup failed:\n{e}", "Backup Error", wx.OK | wx.ICON_ERROR)

    def _on_add_file(self, event: wx.Event) -> None:
        target_dir = self._get_selected_dir()
        if not target_dir:
            return
        dlg = wx.FileDialog(self, f"Select file to copy into {target_dir.name}", style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        if dlg.ShowModal() != wx.ID_OK:
            dlg.Destroy()
            return
        src = Path(dlg.GetPath())
        dlg.Destroy()

        try:
            shutil.copy2(src, target_dir / src.name)
            self._populate_tree()
        except Exception as e:
            wx.MessageBox(f"Failed to copy file:\n{e}", "Copy Error", wx.OK | wx.ICON_ERROR)

    def _on_add_folder(self, event: wx.Event) -> None:
        target_dir = self._get_selected_dir()
        if not target_dir:
            return
        dlg = wx.DirDialog(self, f"Select folder (e.g. .kext) to copy into {target_dir.name}")
        if dlg.ShowModal() != wx.ID_OK:
            dlg.Destroy()
            return
        src = Path(dlg.GetPath())
        dlg.Destroy()

        try:
            shutil.copytree(src, target_dir / src.name, dirs_exist_ok=True)
            self._populate_tree()
        except Exception as e:
            wx.MessageBox(f"Failed to copy folder:\n{e}", "Copy Error", wx.OK | wx.ICON_ERROR)

    def _on_delete_item(self, event: wx.Event) -> None:
        item = self.tree.GetSelection()
        if not item.IsOk() or item not in self.tree_paths:
            return
        target = self.tree_paths[item]
        if target == self.mounted_root or target == (self.mounted_root / "EFI"):
            wx.MessageBox("Cannot delete the root EFI folder.", "Protected", wx.OK | wx.ICON_WARNING)
            return
        if wx.MessageBox(f"Delete '{target.name}' from the EFI partition?", "Confirm Delete", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING) != wx.YES:
            return
        try:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
            if self.current_file == target:
                self.current_file = None
                self.editor.SetValue("")
                self.editor.Disable()
                self.save_btn.Disable()
            self._populate_tree()
        except Exception as e:
            wx.MessageBox(f"Failed to delete {target.name}:\n{e}", "Delete Error", wx.OK | wx.ICON_ERROR)

    def _on_return_to_main_menu(self, event: wx.Event = None) -> None:
        self._release_temp_mount()
        self.Hide()
        gui_main_menu.MainFrame(
            None,
            title=self.title,
            global_constants=self.constants,
            screen_location=self.GetScreenPosition(),
        )
        self.Destroy()

    def _on_close(self, event: wx.CloseEvent) -> None:
        self._release_temp_mount()
        event.Skip()
