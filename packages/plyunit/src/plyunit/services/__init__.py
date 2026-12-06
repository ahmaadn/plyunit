"""Engine services and shared service data.

Services attach to the active application through the global unit registry.
Optional ``physics`` services live behind ``plyunit.backends.physics`` (with
contracts in ``plyunit.backends.ports.physics``), and optional ``imgui`` UI
services load lazily on demand.
"""

from . import (
    animations as animations,
    assets as assets,
    audio as audio,
    camera2d as camera2d,
    imgui as imgui,
    input as input,
    particles as particles,
    physics as physics,
    scene_manager as scene_manager,
    shaders as shaders,
    spatial_index as spatial_index,
    text as text,
    tilemap as tilemap,
    timers as timers,
    tween as tween,
    window as window,
)
