"""plyunit - a Python-based 2D game engine."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader
from plyunit._version import __version__ as __version__

if TYPE_CHECKING:
    from plyunit import services
    from plyunit._bootstrap import init
    from plyunit.backends import ports as ports
    from plyunit.core.app import (
        App as App,
        AppConfig as AppConfig,
        AudioConfig as AudioConfig,
        GraphicsConfig as GraphicsConfig,
        ImGuiConfig as ImGuiConfig,
        PhysicsConfig as PhysicsConfig,
    )
    from plyunit.core.components import (
        Component as Component,
        ComponentNotFoundError as ComponentNotFoundError,
        ComponentRegistry as ComponentRegistry,
        UnitNotSetError as UnitNotSetError,
        builtin as builtin,
        components as components,
    )
    from plyunit.core.components.transform import TransformState as TransformState
    from plyunit.core.logging import configure_logging as configure_logging
    from plyunit.core.units import (
        MultipleResultsFound as MultipleResultsFound,
        NodeUnit as NodeUnit,
        NoResultFound as NoResultFound,
        QueryScope as QueryScope,
        SceneUnit as SceneUnit,
        ServiceUnit as ServiceUnit,
        Unit as Unit,
        UnitRegistry as UnitRegistry,
        units as units,
    )
    from plyunit.events.event_bus import EventBus as EventBus
    from plyunit.events.signal import Signal as Signal, on as on
    from plyunit.handler import (
        Font as Font,
        Image as Image,
        PixelBuffer as PixelBuffer,
        RenderTexture as RenderTexture,
        Shader as Shader,
        StreamingTexture as StreamingTexture,
        Texture2D as Texture2D,
        TextureTarget as TextureTarget,
    )
    from plyunit.rendering import (
        BlendMode as BlendMode,
        Canvas2D as Canvas2D,
        RenderContext as RenderContext,
        Renderer as Renderer,
        RenderPass as RenderPass,
        RenderState as RenderState,
        UnifiedBufferBatch as UnifiedBufferBatch,
        blend_mode as blend_mode,
        scissor_mode as scissor_mode,
        shader_mode as shader_mode,
        stencil_mode as stencil_mode,
        texture_mode as texture_mode,
    )
    from plyunit.services.animations import (
        AnimationClip as AnimationClip,
        AnimationFrame as AnimationFrame,
        Animations as Animations,
    )
    from plyunit.services.assets import Assets as Assets
    from plyunit.services.audio import Audio as Audio, VoiceId as VoiceId
    from plyunit.services.camera2d import Camera2D as Camera2D
    from plyunit.services.imgui import ImGui as ImGui
    from plyunit.services.input import (
        Gamepad as Gamepad,
        Input as Input,
        Mouse as Mouse,
        Touch as Touch,
    )
    from plyunit.services.particles import (
        ParticlePool as ParticlePool,
        ParticleView as ParticleView,
        TileMapCollider as TileMapCollider,
        particle_effect as particle_effect,
        register_particle as register_particle,
    )
    from plyunit.services.physics import (
        AABB as AABB,
        BodyType as BodyType,
        BoxShape as BoxShape,
        CircleShape as CircleShape,
        CollisionFilter as CollisionFilter,
        CollisionInfo as CollisionInfo,
        IPhysics as IPhysics,
        Physics as Physics,
        PhysicsArea as PhysicsArea,
        PhysicsBody as PhysicsBody,
        PhysicsDebugDraw as PhysicsDebugDraw,
        PhysicsHandle as PhysicsHandle,
        PhysicsShape as PhysicsShape,
        PolygonShape as PolygonShape,
        SegmentShape as SegmentShape,
        StaticBody as StaticBody,
    )
    from plyunit.services.scene_manager import SceneManager as SceneManager
    from plyunit.services.shaders import Shaders as Shaders
    from plyunit.services.spatial_index import SpatialIndex as SpatialIndex
    from plyunit.services.text import (
        ShapedText as ShapedText,
        TemplateText as TemplateText,
        Text as Text,
    )
    from plyunit.services.tilemap import (
        AutotileProcessor as AutotileProcessor,
        TileMapNode as TileMapNode,
    )
    from plyunit.services.timers import (
        CoroutineHandle as CoroutineHandle,
        Timer as Timer,
        TimerHandle as TimerHandle,
        WaitToken as WaitToken,
    )
    from plyunit.services.tween import Tween as Tween, TweenAnimation as TweenAnimation
    from plyunit.services.window import (
        DisplayMode as DisplayMode,
        ScaleMode as ScaleMode,
        Viewport as Viewport,
        Window as Window,
    )


__all__ = (
    "AABB",
    "AnimationClip",
    "AnimationFrame",
    "Animations",
    "App",
    "AppConfig",
    "Assets",
    "Audio",
    "AudioConfig",
    "AutotileProcessor",
    "BlendMode",
    "BodyType",
    "BoxShape",
    "Camera2D",
    "Canvas2D",
    "CircleShape",
    "CollisionFilter",
    "CollisionInfo",
    "Component",
    "ComponentNotFoundError",
    "ComponentRegistry",
    "CoroutineHandle",
    "DisplayMode",
    "EventBus",
    "Font",
    "Gamepad",
    "GraphicsConfig",
    "IPhysics",
    "ImGui",
    "ImGuiConfig",
    "Image",
    "Input",
    "Mouse",
    "MultipleResultsFound",
    "NoResultFound",
    "NodeUnit",
    "ParticlePool",
    "ParticleView",
    "Physics",
    "PhysicsArea",
    "PhysicsBody",
    "PhysicsConfig",
    "PhysicsDebugDraw",
    "PhysicsHandle",
    "PhysicsShape",
    "PixelBuffer",
    "PolygonShape",
    "QueryScope",
    "RenderContext",
    "RenderPass",
    "RenderState",
    "RenderTexture",
    "Renderer",
    "ScaleMode",
    "SceneManager",
    "SceneUnit",
    "SegmentShape",
    "ServiceUnit",
    "Shader",
    "Shaders",
    "ShapedText",
    "Signal",
    "SpatialIndex",
    "SpriteSheetAnimation",
    "StaticBody",
    "StreamingTexture",
    "TemplateText",
    "Text",
    "Texture2D",
    "TextureTarget",
    "TileMapCollider",
    "TileMapNode",
    "Timer",
    "TimerHandle",
    "Touch",
    "TransformState",
    "Tween",
    "TweenAnimation",
    "UnifiedBufferBatch",
    "Unit",
    "UnitNotSetError",
    "UnitRegistry",
    "Viewport",
    "VoiceId",
    "WaitToken",
    "Window",
    "__version__",
    "blend_mode",
    "builtin",
    "components",
    "configure_logging",
    "init",
    "on",
    "particle_effect",
    "ports",
    "register_particle",
    "scissor_mode",
    "services",
    "shader_mode",
    "stencil_mode",
    "texture_mode",
    "units",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "services": "plyunit",
        # _bootstrap
        "init": "plyunit._bootstrap",
        # Physics backend ports
        "ports": "plyunit.backends",
        # App & Core Config
        "App": "plyunit.core.app",
        "AppConfig": "plyunit.core.app",
        "AudioConfig": "plyunit.core.app",
        "GraphicsConfig": "plyunit.core.app",
        "ImGuiConfig": "plyunit.core.app",
        "PhysicsConfig": "plyunit.core.app",
        # Core Components
        "Component": "plyunit.core.components",
        "ComponentNotFoundError": "plyunit.core.components",
        "ComponentRegistry": "plyunit.core.components",
        "UnitNotSetError": "plyunit.core.components",
        "builtin": "plyunit.core.components",
        "components": "plyunit.core.components",
        "TransformState": "plyunit.core.components.transform",
        # Core Logging
        "configure_logging": "plyunit.core.logging",
        # Core Units
        "MultipleResultsFound": "plyunit.core.units",
        "NoResultFound": "plyunit.core.units",
        "NodeUnit": "plyunit.core.units",
        "QueryScope": "plyunit.core.units",
        "SceneUnit": "plyunit.core.units",
        "ServiceUnit": "plyunit.core.units",
        "Unit": "plyunit.core.units",
        "UnitRegistry": "plyunit.core.units",
        "units": "plyunit.core.units",
        # Events
        "EventBus": "plyunit.events.event_bus",
        "Signal": "plyunit.events.signal",
        "on": "plyunit.events.signal",
        # Handlers
        "Font": "plyunit.handler",
        "Image": "plyunit.handler",
        "PixelBuffer": "plyunit.handler",
        "RenderTexture": "plyunit.handler",
        "Shader": "plyunit.handler",
        "StreamingTexture": "plyunit.handler",
        "Texture2D": "plyunit.handler",
        "TextureTarget": "plyunit.handler",
        # Rendering
        "BlendMode": "plyunit.rendering",
        "Canvas2D": "plyunit.rendering.canvas",
        "RenderContext": "plyunit.rendering",
        "RenderPass": "plyunit.rendering",
        "RenderState": "plyunit.rendering",
        "Renderer": "plyunit.rendering",
        "UnifiedBufferBatch": "plyunit.rendering.ubr",
        "blend_mode": "plyunit.rendering.scopes",
        "scissor_mode": "plyunit.rendering.scopes",
        "shader_mode": "plyunit.rendering.scopes",
        "stencil_mode": "plyunit.rendering.scopes",
        "texture_mode": "plyunit.rendering.scopes",
        # Audio Service
        "Audio": "plyunit.services.audio",
        "VoiceId": "plyunit.services.audio",
        # Services
        "AnimationClip": "plyunit.services.animations",
        "AnimationFrame": "plyunit.services.animations",
        "Animations": "plyunit.services.animations",
        "Assets": "plyunit.services.assets",
        "Camera2D": "plyunit.services.camera2d",
        "ImGui": "plyunit.services.imgui",
        "Gamepad": "plyunit.services.input",
        "Input": "plyunit.services.input",
        "Mouse": "plyunit.services.input",
        "Touch": "plyunit.services.input",
        # Particle Service
        "ParticlePool": "plyunit.services.particles",
        "ParticleView": "plyunit.services.particles",
        "SpriteSheetAnimation": "plyunit.services.particles._models",
        "TileMapCollider": "plyunit.services.particles",
        "particle_effect": "plyunit.services.particles",
        "register_particle": "plyunit.services.particles",
        # Physics Service
        "AABB": "plyunit.services.physics",
        "BodyType": "plyunit.services.physics",
        "BoxShape": "plyunit.services.physics",
        "CircleShape": "plyunit.services.physics",
        "CollisionFilter": "plyunit.services.physics",
        "CollisionInfo": "plyunit.services.physics",
        "IPhysics": "plyunit.services.physics",
        "Physics": "plyunit.services.physics",
        "PhysicsArea": "plyunit.services.physics",
        "PhysicsBody": "plyunit.services.physics",
        "PhysicsDebugDraw": "plyunit.services.physics",
        "PhysicsHandle": "plyunit.services.physics",
        "PhysicsShape": "plyunit.services.physics",
        "PolygonShape": "plyunit.services.physics",
        "SegmentShape": "plyunit.services.physics",
        "StaticBody": "plyunit.services.physics",
        # Remaining Services
        "SceneManager": "plyunit.services.scene_manager",
        "Shaders": "plyunit.services.shaders",
        "SpatialIndex": "plyunit.services.spatial_index",
        "ShapedText": "plyunit.services.text",
        "TemplateText": "plyunit.services.text",
        "Text": "plyunit.services.text",
        "CoroutineHandle": "plyunit.services.timers",
        "Timer": "plyunit.services.timers",
        "TimerHandle": "plyunit.services.timers",
        "WaitToken": "plyunit.services.timers",
        "Tween": "plyunit.services.tween",
        "TweenAnimation": "plyunit.services.tween",
        "DisplayMode": "plyunit.services.window",
        "ScaleMode": "plyunit.services.window",
        "Viewport": "plyunit.services.window",
        "Window": "plyunit.services.window",
        # Tilemap
        "AutotileProcessor": "plyunit.services.tilemap",
        "TileMapNode": "plyunit.services.tilemap",
    },
    global_dict=globals(),
    all_exports=__all__,
)
