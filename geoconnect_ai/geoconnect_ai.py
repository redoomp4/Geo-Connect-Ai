"""Modul utama integrasi QGIS untuk GeoConnect-AI.

Mengelola siklus hidup plugin (initGui, unload, run), registrasi menu,
serta pembukaan dialog antarmuka utama.
"""

import importlib
import os
import sys
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .ui.dialog import GeoConnectAIDialog


_URUTAN_RELOAD_MODUL = (
    "geoconnect_ai.core.config",
    "geoconnect_ai.core.validator",
    "geoconnect_ai.core.crs_utils",
    "geoconnect_ai.core.nearest",
    "geoconnect_ai.core.graph_builder",
    "geoconnect_ai.core.snapping",
    "geoconnect_ai.core.dangling",
    "geoconnect_ai.core.anomali_app",
    "geoconnect_ai.core.sltr_berantai",
    "geoconnect_ai.core.usulan",
    "geoconnect_ai.core.styler",
    "geoconnect_ai.core.layer_group",
    "geoconnect_ai.core.exporter",
    "geoconnect_ai.core.reporter",
    "geoconnect_ai.core.excel_importer",
    "geoconnect_ai.core.pipeline",
    "geoconnect_ai.ui.dialog",
)


class GeoConnectAI:
    """Kelas utama plugin GeoConnect-AI untuk QGIS."""

    def __init__(self, iface):
        """Konstruktor plugin GeoConnect-AI.

        Args:
            iface (QgisInterface): Antarmuka QGIS.
        """
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None
        self.menu_name = "&GeoConnect-AI"
        self.dialog = None

    def tr(self, message):
        """Fungsi helper terjemahan i18n."""
        return QCoreApplication.translate("GeoConnectAI", message)

    def initGui(self):
        """Membuat action, ikon toolbar, dan entri menu pada QGIS."""
        icon_path = os.path.join(self.plugin_dir, "icon.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

        self.action = QAction(icon, self.tr("GeoConnect-AI"), self.iface.mainWindow())
        self.action.setStatusTip(
            self.tr("Otomatisasi Topologi Jaringan APP-SLTR-JTR-Gardu (PLN UID Kaltimtara)")
        )
        self.action.triggered.connect(self.run)

        # Tambahkan ke toolbar dan menu Plugins
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(self.menu_name, self.action)

    def unload(self):
        """Membersihkan action, toolbar, dan menu saat plugin dinonaktifkan."""
        if self.action:
            self.iface.removePluginMenu(self.menu_name, self.action)
            self.iface.removeToolBarIcon(self.action)
            del self.action
            self.action = None

        if self.dialog:
            self.dialog.close()
            self.dialog = None

    def run(self):
        """Membuka atau mengaktifkan dialog utama GeoConnect-AI dengan muat ulang aman."""
        if self.dialog is not None and getattr(self.dialog, "is_running", False):
            self.dialog.show()
            self.dialog.raise_()
            self.dialog.activateWindow()
            return

        if self.dialog is not None:
            try:
                self.dialog.close()
                self.dialog.deleteLater()
            except Exception:
                pass
            self.dialog = None

        pkg_prefix = (__package__ or "geoconnect_ai").split(".")[0]
        for suffix_mod in _URUTAN_RELOAD_MODUL:
            mod_name = suffix_mod if pkg_prefix == "geoconnect_ai" else suffix_mod.replace("geoconnect_ai.", f"{pkg_prefix}.", 1)
            mod = sys.modules.get(mod_name)
            if mod is not None:
                try:
                    importlib.reload(mod)
                except Exception:
                    pass

        from .ui.dialog import GeoConnectAIDialog as DialogTerbaru

        self.dialog = DialogTerbaru(parent=self.iface.mainWindow(), iface=self.iface)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
