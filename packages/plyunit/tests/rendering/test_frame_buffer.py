"""Domain FrameBuffer + runs (no GPU expand)."""

from __future__ import annotations

import pytest

from plyunit._constants import MAX_SPRITES
from plyunit.native import load_buffer
from plyunit.rendering.frame_buffer import (
    FrameBuffer,
    build_runs,
    resolve_uv,
)
from rendering_fakes import TextureIdAdapter, make_texture


def test_max_sprites_default():
    assert MAX_SPRITES == 16384


def test_resolve_uv():
    assert resolve_uv(None, 32, 32) == (0.0, 0.0, 1.0, 1.0)
    u0, v0, u1, v1 = resolve_uv((8, 0, 8, 16), 32, 32)
    assert abs(u0 - 0.25) < 1e-6 and abs(u1 - 0.5) < 1e-6


def test_build_runs():
    nb = load_buffer().NativeBuffer
    tex = nb.from_sequence("i32", [1, 2, 2, 1])
    order, runs = build_runs(tex, 4)
    assert [tex[i] for i in order] == [1, 1, 2, 2]
    assert runs.shape == (2, 3)


def test_frame_buffer_requires_native_fb_no_python_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "plyunit._native", None)
    with pytest.raises(RuntimeError, match="no pure-Python fallback"):
        FrameBuffer(capacity=4)


@pytest.mark.parametrize("capacity", [0, -2, True, 1.5])
def test_frame_buffer_rejects_invalid_capacity(capacity: object) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        FrameBuffer(capacity=capacity)  # type: ignore[arg-type]


def test_frame_buffer_force_flush_on_full():
    flushes = []

    def on_full():
        flushes.append(fb.count)
        fb.reset()

    fb = FrameBuffer(capacity=2)
    fb.set_on_full(on_full)
    kw = dict(
        size=(1.0, 1.0),
        origin=(0.0, 0.0),
        rotation=0.0,
        rgba=(255, 255, 255, 255),
        uv=(0.0, 0.0, 1.0, 1.0),
        tex_id=1,
        sort_key=0.0,
        layer=100,
        state_id=0,
        pass_hash=1,
        depth_sorted=False,
        screen_space=False,
    )
    fb.append(pos=(0.0, 0.0), submit_index=0, **kw)
    fb.append(pos=(1.0, 0.0), submit_index=1, **kw)
    assert fb.count == 2
    fb.append(pos=(2.0, 0.0), submit_index=2, **kw)
    assert flushes == [2]
    assert fb.count == 1


def test_renderer_requires_ubr():
    from types import SimpleNamespace

    from plyunit.rendering.renderer import Renderer

    with pytest.raises(RuntimeError, match="requires a UnifiedBufferBatch"):
        Renderer(canvas=SimpleNamespace())


def test_renderer_submit_and_flush_calls_submit_frame():
    from types import SimpleNamespace

    from plyunit.rendering.renderer import Renderer

    class FakeUbr(TextureIdAdapter):
        capacity = 64
        calls = 0

        def init(self, n):
            self.capacity = n

        def shutdown(self):
            pass

        def submit_frame(self, **kwargs):
            FakeUbr.calls += 1
            self.last = kwargs
            assert kwargs["n_sprites"] >= 1

    FakeUbr.calls = 0
    ubr = FakeUbr()
    r = Renderer(canvas=SimpleNamespace(), ubr=ubr, max_sprites=64)
    r.create_pass("world", order=0, screen_space=False)
    r.reset_frame()
    tex = make_texture(42, 8, 8)
    r.render_sprite(texture=tex, pos=(1.0, 2.0), pass_name="world")
    r.render_batch(
        texture=tex, positions=[(0.0, 0.0), (1.0, 1.0)], pass_name="world"
    )
    assert r._frame_buffer.count == 3
    r.flush_all()
    assert FakeUbr.calls == 1
    assert ubr.last["n_sprites"] == 3


def test_renderer_defers_gpu_initialization_until_requested():
    from types import SimpleNamespace

    from plyunit.rendering.renderer import Renderer

    class FakeUbr(TextureIdAdapter):
        def __init__(self):
            self.init_calls = 0

        def init(self, n):
            _ = n
            self.init_calls += 1

        def shutdown(self):
            pass

    ubr = FakeUbr()
    renderer = Renderer(canvas=SimpleNamespace(), ubr=ubr)

    assert ubr.init_calls == 0
    renderer.init()
    renderer.init()
    assert ubr.init_calls == 1


def test_submit_tile_writes_frame_buffer_soa():
    """Tiles share the same FrameBuffer path as sprites (UBR)."""
    from types import SimpleNamespace

    from plyunit.rendering.renderer import Renderer

    class FakeUbr(TextureIdAdapter):
        capacity = 64

        def init(self, n):
            self.capacity = n

        def shutdown(self):
            pass

        def submit_frame(self, **kwargs):
            pass

    r = Renderer(canvas=SimpleNamespace(), ubr=FakeUbr(), max_sprites=64)
    r.create_pass("world", order=0, screen_space=False)
    r.reset_frame()
    tex = make_texture(7, 32, 32)
    r.render_sprite(
        texture=tex,
        pass_name="world",
        dest=(10.0, 20.0, 16.0, 16.0),
        source=(0.0, 0.0, 16.0, 16.0),
        tint=(255, 128, 64, 200),
        rotation=15.0,
    )
    r.render_sprite(
        texture=tex,
        pass_name="world",
        dest=(0.0, 0.0, 64.0, 64.0),
        source=(0.0, 0.0, 32.0, 32.0),
    )
    fb = r._frame_buffer
    assert fb.count == 2
    assert int(fb.tex_id[0]) == 7
    assert float(fb.pos_xy[0, 0]) == pytest.approx(10.0)
    assert float(fb.pos_xy[0, 1]) == pytest.approx(20.0)
    assert float(fb.size_wh[0, 0]) == pytest.approx(16.0)
    assert float(fb.size_wh[0, 1]) == pytest.approx(16.0)
    assert float(fb.rotation_deg[0]) == pytest.approx(15.0)
    assert list(fb.rgba[0]) == [255, 128, 64, 200]
    assert float(fb.uv_rect[0, 2]) == pytest.approx(0.5)
    assert float(fb.uv_rect[0, 3]) == pytest.approx(0.5)
    assert int(fb.tex_id[1]) == 7
    assert float(fb.size_wh[1, 0]) == pytest.approx(64.0)


def test_submit_text_shaped_writes_frame_buffer():
    """Shaped text glyphs land in FrameBuffer like sprites (UBR)."""
    from types import SimpleNamespace

    from plyunit.rendering.renderer import Renderer
    from plyunit.services.text import ShapedText

    class FakeUbr(TextureIdAdapter):
        capacity = 64

        def init(self, n):
            self.capacity = n

        def shutdown(self):
            pass

        def submit_frame(self, **kwargs):
            pass

    nb = load_buffer().NativeBuffer
    r = Renderer(canvas=SimpleNamespace(), ubr=FakeUbr(), max_sprites=64)
    r.create_pass("world", order=0, screen_space=False)
    r.reset_frame()
    shaped = ShapedText(
        offsets_xy=nb.from_sequence("f32", [[0.0, 0.0], [8.0, 0.0]], cols=2).freeze(),
        sizes_wh=nb.from_sequence("f32", [[8.0, 12.0], [8.0, 12.0]], cols=2).freeze(),
        uv_rects=nb.from_sequence(
            "f32", [[0.0, 0.0, 0.25, 0.375], [0.25, 0.0, 0.5, 0.375]], cols=4
        ).freeze(),
        texture=make_texture(11, 32, 32),
        total_width=16.0,
        total_height=16.0,
    )
    r.render_shaped_text(
        shaped,
        pos=(100.0, 50.0),
        pass_name="world",
        color=(255, 0, 0, 255),
        origin=(0.0, 0.0),
    )
    fb = r._frame_buffer
    assert fb.count == 2
    assert int(fb.tex_id[0]) == 11
    assert float(fb.pos_xy[0, 0]) == pytest.approx(100.0)
    assert float(fb.pos_xy[1, 0]) == pytest.approx(108.0)
    assert float(fb.pos_xy[0, 1]) == pytest.approx(50.0)
    assert list(fb.rgba[0]) == [255, 0, 0, 255]
    assert float(fb.size_wh[0, 0]) == pytest.approx(8.0)

    empty = ShapedText(
        offsets_xy=nb.zeros("f32", (0, 2)).freeze(),
        sizes_wh=nb.zeros("f32", (0, 2)).freeze(),
        uv_rects=nb.zeros("f32", (0, 4)).freeze(),
        texture=make_texture(11, 32, 32),
        total_width=0.0,
        total_height=16.0,
    )
    r.render_shaped_text(empty, pos=(0, 0), pass_name="world")
    assert fb.count == 2


def test_frame_buffer_and_runs_accept_f64_i64_long_and_strided_buffers() -> None:
    import array

    from plyunit.rendering.frame_buffer import build_depth_runs, runs_from_ordered

    fb = FrameBuffer(capacity=16)

    # 2D float64 buffer.
    arr_f64 = array.array("d", [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    mv_f64 = memoryview(arr_f64).cast("B").cast("d", shape=(3, 2))
    written = fb.append_batch(
        pos_xy=mv_f64,
        size_wh=(8.0, 8.0),
        origin_xy=(0.0, 0.0),
        rotation=0.0,
        rgba=(255, 255, 255, 255),
        uv=(0.0, 0.0, 1.0, 1.0),
        tex_id=1,
        sort_key=0.0,
        layer=0,
        state_id=0,
        pass_hash=1,
        submit_index_start=0,
        depth_sorted=False,
        screen_space=False,
    )
    assert written == 3
    assert fb.pos_xy[0] == pytest.approx((1.0, 2.0))
    assert fb.pos_xy[2] == pytest.approx((5.0, 6.0))
    assert fb.pos_xy.size == 16 * 2

    # Strided non-contiguous and negative-stride float32 views.
    arr_f32 = array.array("f", [10.0, 11.0, 20.0, 21.0, 30.0, 31.0, 40.0, 41.0])
    mv_strided = memoryview(arr_f32).cast("B").cast("f", shape=(4, 2))[::2]
    assert fb.append_batch(
        pos_xy=mv_strided,
        size_wh=(4.0, 4.0),
        origin_xy=(0.0, 0.0),
        rotation=0.0,
        rgba=(255, 255, 255, 255),
        uv=(0.0, 0.0, 1.0, 1.0),
        tex_id=2,
        sort_key=0.0,
        layer=0,
        state_id=0,
        pass_hash=1,
        submit_index_start=3,
        depth_sorted=False,
        screen_space=False,
    ) == 2
    assert fb.pos_xy[3] == pytest.approx((10.0, 11.0))
    assert fb.pos_xy[4] == pytest.approx((30.0, 31.0))

    mv_rev = memoryview(arr_f32).cast("B").cast("f", shape=(4, 2))[::-1]
    assert fb.append_batch(
        pos_xy=mv_rev,
        size_wh=(4.0, 4.0),
        origin_xy=(0.0, 0.0),
        rotation=0.0,
        rgba=(255, 255, 255, 255),
        uv=(0.0, 0.0, 1.0, 1.0),
        tex_id=3,
        sort_key=0.0,
        layer=0,
        state_id=0,
        pass_hash=1,
        submit_index_start=5,
        depth_sorted=False,
        screen_space=False,
    ) == 4
    assert fb.pos_xy[5] == pytest.approx((40.0, 41.0))
    assert fb.pos_xy[8] == pytest.approx((10.0, 11.0))

    # runs_from_ordered / build_runs / build_depth_runs with i64, l, and f64.
    tex_i64 = array.array("q", [2, 2, 1, 1])
    runs_ord = runs_from_ordered(tex_i64, 4)
    assert list(runs_ord) == [(0, 2, 2), (2, 2, 1)]

    tex_l = array.array("l", [5, 1, 5, 1])
    order, runs = build_runs(tex_l, 4)
    assert [tex_l[i] for i in order] == [1, 1, 5, 5]
    assert list(runs) == [(0, 2, 1), (2, 2, 5)]

    sort_f64 = array.array("d", [30.0, 10.0, 20.0, 0.0])
    d_order, d_runs = build_depth_runs(tex_i64, sort_f64, 4)
    assert list(d_order) == [3, 1, 2, 0]
    assert list(d_runs) == [(0, 1, 1), (1, 1, 2), (2, 1, 1), (3, 1, 2)]


def test_frame_buffer_row_count_and_properties() -> None:
    import array

    from plyunit.rendering.frame_buffer import _buffer_row_count

    class _WithRows:
        rows = 7

    assert _buffer_row_count(_WithRows()) == 7  # type: ignore[arg-type]

    bad_cols = memoryview(array.array("f", [0.0] * 6)).cast("B").cast("f", shape=(2, 3))
    with pytest.raises(ValueError, match="expected buffer with 2 columns"):
        _buffer_row_count(bad_cols, 2)

    flat_f32 = array.array("f", [1.0, 2.0, 3.0, 4.0])
    assert _buffer_row_count(flat_f32, 2) == 2

    raw_bytes = bytearray(16)
    assert _buffer_row_count(raw_bytes, 2) == 2

    fb = FrameBuffer(capacity=4)
    fb.count = 0
    assert fb.count == 0
    assert fb.origin_xy.size == 8
    assert fb.sort_key.size == 4
    assert fb.layer.size == 4
    assert fb.state_id.size == 4
    assert fb.pass_hash.size == 4
    assert fb.submit_index.size == 4
    assert fb.depth_sorted.size == 4
    assert fb.screen_space.size == 4


def test_frame_buffer_full_without_freeing_raises() -> None:
    fb = FrameBuffer(capacity=1)
    fb.set_on_full(lambda: None)
    kw = dict(
        size=(1.0, 1.0),
        origin=(0.0, 0.0),
        rotation=0.0,
        rgba=(255, 255, 255, 255),
        uv=(0.0, 0.0, 1.0, 1.0),
        tex_id=1,
        sort_key=0.0,
        layer=0,
        state_id=0,
        pass_hash=1,
        depth_sorted=False,
        screen_space=False,
    )
    fb.append(pos=(0.0, 0.0), submit_index=0, **kw)
    with pytest.raises(RuntimeError, match="force-flush did not free space"):
        fb.append(pos=(1.0, 0.0), submit_index=1, **kw)


def test_frame_buffer_batch_shaped_text_and_nine_patch_flows() -> None:
    nb = load_buffer().NativeBuffer
    flushes: list[int] = []
    fb = FrameBuffer(capacity=2)
    fb.set_on_full(lambda: (flushes.append(fb.count), fb.reset()))

    # Empty batch is a no-op
    pos_empty = nb.zeros("f32", (0, 2))
    assert (
        fb.append_batch(
            pos_xy=pos_empty,
            size_wh=(4.0, 4.0),
            origin_xy=(0.0, 0.0),
            rotation=0.0,
            rgba=(255, 255, 255, 255),
            uv=(0.0, 0.0, 1.0, 1.0),
            tex_id=1,
            sort_key=0.0,
            layer=0,
            state_id=0,
            pass_hash=1,
            submit_index_start=0,
            depth_sorted=False,
            screen_space=False,
        )
        == 0
    )

    # Batch with per-sprite size_wh buffer spanning multiple flushes
    pos = nb.from_sequence("f32", [[0.0, 0.0], [1.0, 1.0], [2.0, 2.0]], cols=2)
    sizes = nb.from_sequence("f32", [[4.0, 4.0], [5.0, 5.0], [6.0, 6.0]], cols=2)
    written = fb.append_batch(
        pos_xy=pos,
        size_wh=sizes,
        origin_xy=(0.0, 0.0),
        rotation=0.0,
        rgba=(255, 255, 255, 255),
        uv=(0.0, 0.0, 1.0, 1.0),
        tex_id=1,
        sort_key=0.0,
        layer=0,
        state_id=0,
        pass_hash=1,
        submit_index_start=0,
        depth_sorted=False,
        screen_space=False,
    )
    assert written == 3
    assert flushes == [2]

    # Shaped text: empty and chunked across flush boundary
    flushes.clear()
    fb.reset()
    uvs = nb.from_sequence(
        "f32", [[0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 1.0, 1.0]], cols=4
    )
    assert (
        fb.append_shaped_text(
            offsets_xy=pos,
            sizes_wh=sizes,
            uv_rects=uvs,
            n_glyphs=0,
            pos=(0.0, 0.0),
            origin=(0.0, 0.0),
            rotation=0.0,
            rgba=(255, 255, 255, 255),
            tex_id=1,
            sort_key=0.0,
            layer=0,
            state_id=0,
            pass_hash=1,
            submit_index_start=0,
            depth_sorted=False,
            screen_space=False,
        )
        == 0
    )
    got_glyphs = fb.append_shaped_text(
        offsets_xy=pos,
        sizes_wh=sizes,
        uv_rects=uvs,
        n_glyphs=3,
        pos=(10.0, 20.0),
        origin=(0.0, 0.0),
        rotation=0.0,
        rgba=(255, 255, 255, 255),
        tex_id=1,
        sort_key=0.0,
        layer=0,
        state_id=0,
        pass_hash=1,
        submit_index_start=0,
        depth_sorted=False,
        screen_space=False,
    )
    assert got_glyphs == 3
    assert flushes == [2]

    # Nine-patch validation and degenerate size
    fb_np = FrameBuffer(capacity=16)
    with pytest.raises(ValueError, match="invalid nine-patch layout_code"):
        fb_np.append_nine_patch(
            pos=(0.0, 0.0),
            dest_size=(16.0, 16.0),
            origin=(0.0, 0.0),
            rotation=0.0,
            uv=(0.0, 0.0, 1.0, 1.0),
            tex_size=(16.0, 16.0),
            borders=(2.0, 2.0, 2.0, 2.0),
            layout_code=9,
            rgba=(255, 255, 255, 255),
            tex_id=1,
            sort_key=0.0,
            layer=0,
            state_id=0,
            pass_hash=1,
            submit_index_start=0,
            depth_sorted=False,
            screen_space=False,
        )
    assert (
        fb_np.append_nine_patch(
            pos=(0.0, 0.0),
            dest_size=(0.0, 16.0),
            origin=(0.0, 0.0),
            rotation=0.0,
            uv=(0.0, 0.0, 1.0, 1.0),
            tex_size=(16.0, 16.0),
            borders=(2.0, 2.0, 2.0, 2.0),
            layout_code=0,
            rgba=(255, 255, 255, 255),
            tex_id=1,
            sort_key=0.0,
            layer=0,
            state_id=0,
            pass_hash=1,
            submit_index_start=0,
            depth_sorted=False,
            screen_space=False,
        )
        == 0
    )
    n_quads = fb_np.append_nine_patch(
        pos=(0.0, 0.0),
        dest_size=(32.0, 32.0),
        origin=(0.0, 0.0),
        rotation=0.0,
        uv=(0.0, 0.0, 1.0, 1.0),
        tex_size=(16.0, 16.0),
        borders=(2.0, 2.0, 2.0, 2.0),
        layout_code=0,
        rgba=(255, 255, 255, 255),
        tex_id=1,
        sort_key=0.0,
        layer=0,
        state_id=0,
        pass_hash=1,
        submit_index_start=0,
        depth_sorted=False,
        screen_space=False,
    )
    assert n_quads == 9
