"""Editor UI: all ImGui code lives here and nowhere else.

shell.py         EditorShell — facade over the ImGui service
layout.py        DockLayout — fixed IDE layout + splitters
panel.py         Panel — thin view base class
theme.py         Shared ImGui style presets, colors, and context managers
widgets/         Reusable ImGui components (base, buttons, containers, inputs,
                 menus, modals, text, tree)
menus.py         MainMenuBar
panels/          ExplorerPanel, StatusBar, Toolbar, TabBar, AssetProperties
screens/         StartScreen, EditorScreen
"""
