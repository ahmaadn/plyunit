"""ply-editor application package.

Dependencies flow strictly one way (enforced by ``.importlinter``):
``app -> ui -> services -> core -> engine``
(and ``editor_nodes -> {core, services, engine}``).
"""
