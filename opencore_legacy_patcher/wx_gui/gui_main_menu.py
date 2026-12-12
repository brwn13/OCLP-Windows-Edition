"""
gui_main_menu.py: Generate GUI for main menu
"""

import wx
import wx.html2

import sys
import logging
import requests
import markdown2
import threading
import webbrowser

from pathlib import Path
from base64 import b64encode
from html import escape
from io import BytesIO

from .. import constants

from ..support import (
    global_settings,
    updates
)
from ..datasets import (
    os_data,
    css_data
)
from ..wx_gui import (
    gui_build,
    gui_efi_editor,
    gui_macos_installer_download,
    gui_support,
    gui_help,
    gui_settings,
    gui_sys_patch_display,
    gui_update,
)


class MainFrame(wx.Frame):
    def __init__(self, parent: wx.Frame, title: str, global_constants: constants.Constants, screen_location: tuple = None):
        logging.info("Initializing Main Menu Frame")
        super(MainFrame, self).__init__(parent, title=title, size=(600, 400), style=wx.DEFAULT_FRAME_STYLE & ~(wx.RESIZE_BORDER | wx.MAXIMIZE_BOX))
        gui_support.GenerateMenubar(self, global_constants).generate()

        self.constants: constants.Constants = global_constants
        self.title: str = title

        self.model_label: wx.StaticText = None
        self.build_button: wx.Button = None

        self.constants.update_stage = gui_support.AutoUpdateStages.INACTIVE

        self._generate_elements()

        self.Centre()
        self.Show()


        if global_settings.GlobalEnviromentSettings().read_property("FirstLaunchWelcomeShown") is not True:
            wx.CallAfter(self._show_credits, True)
        else:
            self._preflight_checks()


    def _generate_elements(self) -> None:
        """
        Generate UI elements for the main menu
        """
        if sys.platform == "win32":
            self._generate_windows_elements()
            return

        # Logo
        logo_bmp = gui_support.load_icon_bitmap(self.constants.icns_resource_path / "OC-Patcher.icns", (128, 128))
        if sys.platform == "win32":
            self.SetIcon(wx.Icon(logo_bmp))
        logo = wx.StaticBitmap(self, bitmap=logo_bmp, pos=(-1, 0), size=(128, 128))
        logo.Centre(wx.HORIZONTAL)

        # Title label: OpenCore Legacy Patcher v{X.Y.Z}
        title_label = wx.StaticText(self, label=f"OpenCore Legacy Patcher", pos=(-1, 128))
        title_label.SetFont(gui_support.font_factory(25, wx.FONTWEIGHT_BOLD))
        title_label.Centre(wx.HORIZONTAL)

        version_label = wx.StaticText(self, label=f"Version {self.constants.patcher_version}{' (Nightly)' if not self.constants.commit_info[0].startswith('refs/tags') else ''}", pos=(-1, title_label.GetPosition()[1] + 32))
        version_label.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_NORMAL))
        version_label.Centre(wx.HORIZONTAL)
        version_label.SetForegroundColour(wx.Colour(128, 128, 128))

        # Text: Model: {Build or Host Model}
        model_label = wx.StaticText(self, label=f"Model: {self.constants.custom_model or self.constants.computer.real_model}", pos=(-1, version_label.GetPosition()[1] + 30))
        model_label.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_NORMAL))
        model_label.Centre(wx.HORIZONTAL)
        self.model_label = model_label

        # Buttons:
        menu_buttons = {
            "Build and Install OpenCore": {
                "function": self.on_build_and_install,
                "description": [
                    "Prepares provided drive to be able",
                    "to boot unsupported OSes.",
                    "Use on installers or internal drives."
                ],
                "icon": str(self.constants.icns_resource_path / "OC-Build.icns"),
            },
            "Create macOS Installer": {
                "function": self.on_create_macos_installer,
                "description": [
                    "Download and flash a macOS",
                    "Installer for your system.",
                ],
                "icon": str(self.constants.icns_resource_path / "OC-Installer.icns"),
            },
            "⚙️ Settings": {
                "function": self.on_settings,
                "description": [
                ],
            },
            "Post-Install Root Patch": {
                "function": self.on_post_install_root_patch,
                "description": [
                    "Installs hardware drivers and",
                    "patches for your system after",
                    "installing a new version of macOS.",
                ],
                "icon": str(self.constants.icns_resource_path / "OC-Patch.icns"),
            },

            "Support": {
                "function": self.on_help,
                "description": [
                    "Resources for OpenCore Legacy",
                    "Patcher.",
                ],
                "icon": str(self.constants.icns_resource_path / "OC-Support.icns"),
            },
        }
        button_x = 30
        button_y = model_label.GetPosition()[1] + 30
        rollover = len(menu_buttons) / 2
        if rollover % 1 != 0:
            rollover = int(rollover) + 1
        index = 0
        max_height = 0
        for button_name, button_function in menu_buttons.items():
            # place icon
            if "icon" in button_function:
                icon = wx.StaticBitmap(self, bitmap=gui_support.load_icon_bitmap(button_function["icon"], (64, 64)), pos=(button_x - 10, button_y), size=(64, 64))
                if button_name == "Post-Install Root Patch":
                    icon.SetPosition((-1, button_y + 7))
                if button_name == "Create macOS Installer":
                    icon.SetPosition((button_x - 5, button_y + 3))
                if button_name == "Support":
                    # icon_mac.SetSize((80, 80))
                    icon.SetPosition((button_x - 7, button_y + 3))
                if button_name == "Build and Install OpenCore":
                    icon.SetSize((70, 70))
            if button_name == "⚙️ Settings":
                button_y += 5

            button = wx.Button(self, label=button_name, pos=(button_x + 70, button_y), size=(180, 30))
            button.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_NORMAL))
            button.Bind(wx.EVT_BUTTON, lambda event, function=button_function["function"]: function(event))
            button_y += 30

            # # Text: Description
            description_label = wx.StaticText(self, label='\n'.join(button_function["description"]), pos=(button_x + 75, button.GetPosition()[1] + button.GetSize()[1] + 3))
            description_label.SetFont(gui_support.font_factory(10, wx.FONTWEIGHT_NORMAL))
            # button_y += 15

            for i, line in enumerate(button_function["description"]):
                if line == "":
                    continue
                if i == 0:
                    button_y += 11
                else:
                    button_y += 13

            button_y += 25

            if button_name == "Build and Install OpenCore":
                self.build_button = button
                if sys.platform != "win32" and gui_support.CheckProperties(self.constants).host_can_build() is False:
                    button.Disable()
            elif button_name == "Post-Install Root Patch":
                if sys.platform != "win32" and self.constants.detected_os < os_data.os_data.big_sur:
                    button.Disable()
            elif button_name == "⚙️ Settings":
                button.SetSize((100, -1))
                credits_button = wx.Button(self, label="Credits", pos=(-1, button.GetPosition()[1]), size=(100, 30))
                credits_button.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_NORMAL))
                credits_button.Bind(wx.EVT_BUTTON, self.on_credits)
                button_x_position = (self.GetClientSize()[0] - button.GetSize()[0] - credits_button.GetSize()[0] - 12) // 2
                button.SetPosition((button_x_position, button.GetPosition()[1]))
                credits_button.SetPosition((button_x_position + button.GetSize()[0] + 12, button.GetPosition()[1]))
                description_label.Centre(wx.HORIZONTAL)

            index += 1
            if index == rollover:
                max_height = button_y
                button_x = 320
                button_y = model_label.GetPosition()[1] + 30


        # Text: Copyright
        copy_label = wx.StaticText(self, label=self.constants.copyright_date, pos=(-1, max_height - 15))
        copy_label.SetFont(gui_support.font_factory(10, wx.FONTWEIGHT_NORMAL))
        copy_label.Centre(wx.HORIZONTAL)

        # Set window size
        self.SetSize((-1, copy_label.GetPosition()[1] + 50))

    def _generate_windows_elements(self) -> None:
        """
        Modern card-based sizer UI for Windows with Mount & Edit EFI replacing Post-Install Root Patch.
        """
        theme = gui_support.get_windows_theme()
        self.SetSize((720, 540))
        panel = wx.Panel(self)
        panel.SetBackgroundColour(theme["bg"])
        panel.SetForegroundColour(theme["fg"])

        root = wx.BoxSizer(wx.VERTICAL)

        # --- Header ---
        logo_bmp = gui_support.load_icon_bitmap(self.constants.icns_resource_path / "OC-Patcher.icns", (84, 84))
        self.SetIcon(wx.Icon(logo_bmp))
        logo = wx.StaticBitmap(panel, bitmap=logo_bmp)
        root.Add(logo, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP, 16)

        title_label = wx.StaticText(panel, label="OCLP Windows Edition")
        title_label.SetFont(gui_support.font_factory(24, wx.FONTWEIGHT_BOLD))
        root.Add(title_label, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP, 6)

        nightly_tag = " (Nightly)" if not self.constants.commit_info[0].startswith("refs/tags") else ""
        version_label = wx.StaticText(
            panel,
            label=f"OpenCore Legacy Patcher v{self.constants.patcher_version}{nightly_tag}",
        )
        version_label.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_NORMAL))
        version_label.SetForegroundColour(theme["fg_muted"])
        root.Add(version_label, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP, 2)

        model_label = wx.StaticText(
            panel,
            label=f"Model: {self.constants.custom_model or self.constants.computer.real_model}",
        )
        model_label.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_BOLD))
        model_label.SetForegroundColour(theme["accent"])
        self.model_label = model_label
        root.Add(model_label, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP | wx.BOTTOM, 10)

        # --- 2x2 Action Cards Grid ---
        cards_grid = wx.GridSizer(2, 2, 14, 14)

        cards = [
            (
                "Build and Install OpenCore",
                "Prepare a USB or EFI partition to boot macOS on unsupported Macs.",
                str(self.constants.icns_resource_path / "OC-Build.icns"),
                self.on_build_and_install,
                True,
            ),
            (
                "Create macOS Installer",
                "Download macOS installers from AppleDB and flash them to a USB drive.",
                str(self.constants.icns_resource_path / "OC-Installer.icns"),
                self.on_create_macos_installer,
                False,
            ),
            (
                "Mount & Edit EFI",
                "Mount a connected USB/EFI partition, browse files/kexts, and edit config.plist live.",
                str(self.constants.icns_resource_path / "OC-Patch.icns"),
                self.on_mount_and_edit_efi,
                False,
            ),
            (
                "Support & Resources",
                "Documentation, guides, and community resources for OpenCore Legacy Patcher.",
                str(self.constants.icns_resource_path / "OC-Support.icns"),
                self.on_help,
                False,
            ),
        ]

        for label, desc_text, icon_path, handler, is_build in cards:
            card = wx.Panel(panel, style=wx.BORDER_SIMPLE)
            card.SetBackgroundColour(theme["card_bg"])
            card_sizer = wx.BoxSizer(wx.HORIZONTAL)

            icon_bmp = gui_support.load_icon_bitmap(icon_path, (56, 56))
            icon_ctrl = wx.StaticBitmap(card, bitmap=icon_bmp)
            card_sizer.Add(icon_ctrl, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.TOP | wx.BOTTOM, 12)

            right_col = wx.BoxSizer(wx.VERTICAL)
            btn = wx.Button(card, label=label, size=(-1, 32))
            btn.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_BOLD))
            btn.Bind(wx.EVT_BUTTON, handler)
            if is_build:
                self.build_button = btn
            right_col.Add(btn, 0, wx.EXPAND | wx.BOTTOM, 6)

            desc_lbl = wx.StaticText(card, label=desc_text)
            desc_lbl.SetFont(gui_support.font_factory(11, wx.FONTWEIGHT_NORMAL))
            desc_lbl.SetForegroundColour(theme["fg_muted"])
            desc_lbl.Wrap(225)
            right_col.Add(desc_lbl, 0, wx.EXPAND)

            card_sizer.Add(right_col, 1, wx.ALIGN_CENTER_VERTICAL | wx.ALL, 12)
            card.SetSizer(card_sizer)
            cards_grid.Add(card, 1, wx.EXPAND)

        root.Add(cards_grid, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 20)

        # --- Footer ---
        footer_btns = wx.BoxSizer(wx.HORIZONTAL)
        settings_btn = wx.Button(panel, label="Settings", size=(130, 32))
        settings_btn.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_NORMAL))
        settings_btn.Bind(wx.EVT_BUTTON, self.on_settings)

        credits_btn = wx.Button(panel, label="Credits", size=(130, 32))
        credits_btn.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_NORMAL))
        credits_btn.Bind(wx.EVT_BUTTON, self.on_credits)

        footer_btns.Add(settings_btn, 0, wx.RIGHT, 12)
        footer_btns.Add(credits_btn, 0)
        root.Add(footer_btns, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP, 14)

        copy_label = wx.StaticText(panel, label=self.constants.copyright_date)
        copy_label.SetFont(gui_support.font_factory(10, wx.FONTWEIGHT_NORMAL))
        copy_label.SetForegroundColour(theme["fg_muted"])
        root.Add(copy_label, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.TOP | wx.BOTTOM, 10)

        panel.SetSizer(root)
        panel.Layout()

    def on_mount_and_edit_efi(self, event: wx.Event = None) -> None:
        self.Hide()
        gui_efi_editor.EFIEditorFrame(
            parent=None,
            title=self.title,
            global_constants=self.constants,
            screen_location=self.GetPosition(),
        )
        self.Destroy()


    def _preflight_checks(self):
        if (
                self.constants.computer.build_model != None and
                self.constants.computer.build_model != self.constants.computer.real_model and
                self.constants.host_is_hackintosh is False
            ):
            # Notify user they're booting an unsupported configuration
            pop_up = wx.MessageDialog(
                self,
                f"We found you are currently booting OpenCore built for a different unit: {self.constants.computer.build_model}\n\nWe builds configs to match individual units and cannot be mixed or reused with different Macs.\n\nPlease Build and Install a new OpenCore config, and reboot your Mac.",
                "Unsupported Configuration Detected!",
                style=wx.OK | wx.ICON_EXCLAMATION
            )
            pop_up.ShowModal()
            self.on_build_and_install()
            return

        if "--update_installed" in sys.argv and self.constants.has_checked_updates is False and gui_support.CheckProperties(self.constants).host_can_build():
            # Notify user that the update has been installed
            self.constants.has_checked_updates = True
            pop_up = wx.MessageDialog(
                self,
                f"OpenCore Legacy Patcher has been updated to the latest version: {self.constants.patcher_version}\n\nWould you like to update OpenCore and your root volume patches?",
                "Update successful!",
                style=wx.YES_NO | wx.YES_DEFAULT | wx.ICON_INFORMATION
            )
            pop_up.ShowModal()

            if pop_up.GetReturnCode() != wx.ID_YES:
                logging.info("Skipping OpenCore and root volume patch update...")
                return


            logging.info("Updating OpenCore and root volume patches...")
            self.constants.update_stage = gui_support.AutoUpdateStages.CHECKING
            self.Hide()
            pos = self.GetPosition()
            gui_build.BuildFrame(
                parent=None,
                title=self.title,
                global_constants=self.constants,
                screen_location=pos
            )
            self.Close()

        threading.Thread(target=self._check_for_updates).start()


    def _check_for_updates(self):
        if self.constants.has_checked_updates is True:
            return

        ignore_updates = global_settings.GlobalEnviromentSettings().read_property("IgnoreAppUpdates")
        if ignore_updates is True:
            self.constants.ignore_updates = True
            return

        self.constants.ignore_updates = False
        self.constants.has_checked_updates = True
        dict = updates.CheckBinaryUpdates(self.constants).check_binary_updates()
        if not dict:
            return

        version = dict["Version"]
        logging.info(f"New version: {version}")

        wx.CallAfter(self.on_update, dict["Link"], version, dict["Github Link"])

    def on_build_and_install(self, event: wx.Event = None):
        if sys.platform == "win32" and gui_support.CheckProperties(self.constants).host_can_build() is False:
            wx.MessageBox(
                "Please select a Target Model in Settings before building OpenCore on Windows.",
                "Target Model Required",
                wx.OK | wx.ICON_INFORMATION,
            )
            self.on_settings()
            return
        self.Hide()
        gui_build.BuildFrame(
            parent=None,
            title=self.title,
            global_constants=self.constants,
            screen_location=self.GetPosition()
        )
        self.Destroy()


    def on_post_install_root_patch(self, event: wx.Event = None):
        gui_sys_patch_display.SysPatchDisplayFrame(
            parent=self,
            title=self.title,
            global_constants=self.constants,
            screen_location=self.GetPosition()
        )


    def on_create_macos_installer(self, event: wx.Event = None):
        gui_macos_installer_download.macOSInstallerDownloadFrame(
            parent=self,
            title=self.title,
            global_constants=self.constants,
            screen_location=self.GetPosition()
        )


    def on_settings(self, event: wx.Event = None):
        gui_settings.SettingsFrame(
            parent=self,
            title=self.title,
            global_constants=self.constants,
            screen_location=self.GetPosition()
        )


    def on_credits(self, event: wx.Event = None):
        self._show_credits()


    def _show_credits(self, first_launch: bool = False):
        style = wx.DEFAULT_DIALOG_STYLE & ~(wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        if first_launch:
            style &= ~wx.CLOSE_BOX
        dialog = wx.Dialog(self, title="Welcome" if first_launch else "Credits", size=(700, 600), style=style)
        web_view = wx.html2.WebView.New(dialog)
        web_view.EnableContextMenu(False)
        html_path = Path(__file__).with_name("credits.html")
        logo_stream = BytesIO()
        if sys.platform == "win32":
            from PIL import Image
            Image.open(str(self.constants.icns_resource_path / "OC-Patcher.icns")).convert("RGBA").save(logo_stream, format="PNG")
        else:
            logo = wx.Bitmap(str(self.constants.icns_resource_path / "OC-Patcher.icns"), wx.BITMAP_TYPE_ICON).ConvertToImage()
            logo.SaveFile(logo_stream, wx.BITMAP_TYPE_PNG)
        page = html_path.read_text(encoding="utf-8")
        page = page.replace("{{LOGO}}", b64encode(logo_stream.getvalue()).decode("ascii"))
        page = page.replace("{{VERSION}}", escape(self.constants.patcher_version))
        page = page.replace("{{MODE}}", "welcome" if first_launch else "credits")
        web_view.SetPage(page, html_path.as_uri())

        def on_navigation(event):
            if first_launch and event.GetURL() == "oclp://welcome/close":
                event.Veto()
                global_settings.GlobalEnviromentSettings().write_property("FirstLaunchWelcomeShown", True)
                wx.CallAfter(dialog.Close)
            elif event.GetURL().startswith(("https://", "http://")):
                event.Veto()
                webbrowser.open(event.GetURL())

        def on_close(event):
            dialog.Destroy()
            if first_launch and self:
                wx.CallAfter(self._preflight_checks)

        web_view.Bind(wx.html2.EVT_WEBVIEW_NAVIGATING, on_navigation)
        web_view.Bind(wx.html2.EVT_WEBVIEW_NEWWINDOW, on_navigation)
        dialog.Bind(wx.EVT_CLOSE, on_close)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(web_view, 1, wx.EXPAND | wx.ALL, 10)
        if first_launch:
            dialog.SetEscapeId(wx.ID_NONE)
        else:
            close_button = wx.Button(dialog, wx.ID_CLOSE, label="Close")
            close_button.Bind(wx.EVT_BUTTON, lambda event: dialog.Close())
            close_button.SetDefault()
            dialog.SetEscapeId(wx.ID_CLOSE)
            sizer.Add(close_button, 0, wx.ALIGN_CENTER | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        dialog.SetSizer(sizer)
        dialog.CentreOnParent()
        gui_support.show_dialog_nonblocking(dialog)


    def on_help(self, event: wx.Event = None):
        gui_help.HelpFrame(
            parent=self,
            title=self.title,
            global_constants=self.constants,
            screen_location=self.GetPosition()
        )

    def on_update(self, oclp_url: str, oclp_version: str, oclp_github_url: str):

        ID_GITHUB = wx.NewId()
        ID_UPDATE = wx.NewId()

        url = "https://api.github.com/repos/dortania/OpenCore-Legacy-Patcher/releases/latest"
        response = requests.get(url).json()
        try:
            changelog = response["body"].split("## Asset Information")[0]
        except: #if user constantly checks for updates, github will rate limit them
            changelog = """## Unable to fetch changelog

Please check the Github page for more information about this release."""

        html_markdown = markdown2.markdown(changelog, extras=["tables"])
        html_css = css_data.updater_css
        frame = wx.Dialog(None, -1, title="", size=(650, 500))
        frame.SetMinSize((650, 500))
        frame.SetWindowStyle(wx.STAY_ON_TOP)
        panel = wx.Panel(frame)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.AddSpacer(10)
        self.title_text = wx.StaticText(panel, label="A new version of OpenCore Legacy Patcher is available!")
        self.description = wx.StaticText(panel, label=f"OpenCore Legacy Patcher {oclp_version} is now available - You have {self.constants.patcher_version}{' (Nightly)' if not self.constants.commit_info[0].startswith('refs/tags') else ''}. Would you like to update?")
        self.title_text.SetFont(gui_support.font_factory(19, wx.FONTWEIGHT_BOLD))
        self.description.SetFont(gui_support.font_factory(13, wx.FONTWEIGHT_NORMAL))
        self.web_view = wx.html2.WebView.New(panel, style=wx.BORDER_SUNKEN)
        html_code = f'''
<html>
    <head>
        <style>
            {html_css}
        </style>
    </head>
    <body class="markdown-body">
        {html_markdown.replace("<a href=", "<a target='_blank' href=")}
    </body>
</html>
'''
        self.web_view.SetPage(html_code, "")
        self.web_view.Bind(wx.html2.EVT_WEBVIEW_NEWWINDOW, self._onWebviewNav)
        self.web_view.EnableContextMenu(False)
        self.close_button = wx.Button(panel, label="Dismiss")
        self.close_button.Bind(wx.EVT_BUTTON, lambda event: frame.EndModal(wx.ID_CANCEL))
        self.view_button = wx.Button(panel, ID_GITHUB, label="View on GitHub")
        self.view_button.Bind(wx.EVT_BUTTON, lambda event: frame.EndModal(ID_GITHUB))
        self.install_button = wx.Button(panel, label="Download and Install")
        self.install_button.Bind(wx.EVT_BUTTON, lambda event: frame.EndModal(ID_UPDATE))
        self.install_button.SetDefault()

        buttonsizer = wx.BoxSizer(wx.HORIZONTAL)
        buttonsizer.Add(self.close_button, 0, wx.ALIGN_CENTRE | wx.RIGHT, 5)
        buttonsizer.Add(self.view_button, 0, wx.ALIGN_CENTRE | wx.LEFT|wx.RIGHT, 5)
        buttonsizer.Add(self.install_button, 0, wx.ALIGN_CENTRE | wx.LEFT, 5)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.title_text, 0, wx.ALIGN_CENTRE | wx.TOP, 20)
        sizer.Add(self.description, 0, wx.ALIGN_CENTRE | wx.BOTTOM, 20)
        sizer.Add(self.web_view, 1, wx.EXPAND | wx.LEFT|wx.RIGHT, 10)
        sizer.Add(buttonsizer, 0, wx.ALIGN_RIGHT | wx.ALL, 20)
        panel.SetSizer(sizer)
        frame.Centre()

        result = frame.ShowModal()


        if result == ID_GITHUB:
            webbrowser.open(oclp_github_url)
        elif result == ID_UPDATE:
            gui_update.UpdateFrame(
            parent=self,
            title=self.title,
            global_constants=self.constants,
            screen_location=self.GetPosition(),
            url=oclp_url,
            version_label=oclp_version
        )

        frame.Destroy()

    def _onWebviewNav(self, event):
        url = event.GetURL()
        webbrowser.open(url)
