"""ply-editor application package.

Dependencies flow strictly one way (enforced by ``.importlinter``):
``app -> ui -> services -> utils -> core -> engine``
(and ``canvases -> {services, utils, core, engine}``).
"""
