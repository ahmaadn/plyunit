"""Backend-neutral engine services and shared service data.

Concrete backend services live under ``backends.integrations`` and implement
contracts in ``backends.ports``. Services attach to the active application
through the global unit registry.
"""

from . import (
    animations as animations,
    assets as assets,
    audio as audio,
    camera2d as camera2d,
    imgui as imgui,
    input as input,
    physics as physics,
    scene_manager as scene_manager,
    shaders as shaders,
    spatial_index as spatial_index,
    text as text,
    timers as timers,
    tween as tween,
    window as window,
)
