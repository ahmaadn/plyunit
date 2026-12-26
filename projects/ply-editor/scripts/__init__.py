"""ply-editor application package.

Dependencies flow strictly one way (enforced by ``.importlinter``):
``app -> ui -> services -> utils -> core -> engine``
(and ``canvases -> {services, utils, core, engine}``).
"""

from scripts.__version__ import __version__ as __version__

__all__ = ("__version__",)
