"""Tests for polymorphic Rust ``NativeBuffer`` and buffer-protocol safety."""

from __future__ import annotations

import array

import pytest

from plyunit.native import load_buffer


@pytest.mark.parametrize(
    ("dtype", "expected_fmt", "itemsize"),
    [
        ("f32", "f", 4),
        ("f64", "d", 8),
        ("i32", "i", 4),
        ("u32", "I", 4),
        ("u8", "B", 1),
        ("bool", "?", 1),
    ],
)
def test_native_buffer_dtypes_and_buffer_protocol(
    dtype: str, expected_fmt: str, itemsize: int
) -> None:
    nb = load_buffer().NativeBuffer
    buf = nb.zeros(dtype, (4,))
    assert buf.dtype == dtype
    assert buf.shape == (4,)
    assert buf.nbytes == 4 * itemsize
    with memoryview(buf) as mv:
        assert mv.format == expected_fmt
        assert mv.shape == (4,)
        assert mv.itemsize == itemsize
        assert mv.readonly is False


def test_native_buffer_2d_freeze_and_export_guard() -> None:
    nb = load_buffer().NativeBuffer
    buf = nb.from_sequence("f32", [(1.0, 2.0), (3.0, 4.0)], cols=2)
    assert buf.shape == (2, 2)
    assert buf[1] == (3.0, 4.0)
    assert buf[0, 1] == 2.0

    # Resize refused while a memoryview export is active.
    mv = memoryview(buf)
    try:
        with pytest.raises(BufferError):
            buf.resize_rows(5)
    finally:
        mv.release()

    buf.resize_rows(3)
    assert buf.rows == 3
    buf.freeze()
    assert buf.readonly is True
    with pytest.raises(ValueError, match="read-only"):
        buf.set_row_2(0, 9.0, 9.0)


def test_native_buffer_from_stdlib_array_concat_slice_and_ops() -> None:
    nb = load_buffer().NativeBuffer
    arr = array.array("f", [1.0, 2.0, 3.0, 4.0])
    pos = nb.from_buffer("f32", arr, cols=2)
    vel = nb.from_sequence("f32", [(5.0, -5.0), (-2.0, 10.0)], cols=2)
    pos.clamp_reflect_2d(vel, 0.0, 4.0, 0.0, 8.0)
    assert pos[0] == pytest.approx((4.0, 0.0))
    assert vel[0] == pytest.approx((-5.0, 5.0))
    assert pos[1] == pytest.approx((1.0, 8.0))
    assert vel[1] == pytest.approx((-2.0, -10.0))

    combined = pos.concat_rows(nb.from_sequence("f32", [(9.0, 10.0)], cols=2))
    assert combined.shape == (3, 2)
    assert combined.slice_rows(1, 3).shape == (2, 2)
    assert len(bytes(combined)) == 3 * 2 * 4


def test_native_buffer_from_buffer_typed_strided_and_2d() -> None:
    nb = load_buffer().NativeBuffer

    # 2D float64 buffer preserves shape when cols is omitted.
    raw_f64 = array.array("d", [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    mv_f64 = memoryview(raw_f64).cast("B").cast("d", shape=(3, 2))
    from_f64 = nb.from_buffer("f32", mv_f64)
    assert from_f64.dtype == "f32"
    assert from_f64.shape == (3, 2)
    assert from_f64[2] == pytest.approx((5.0, 6.0))

    # Non-contiguous strided 2D float32 slice (every other row).
    raw_f32 = array.array("f", [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0])
    mv_strided = memoryview(raw_f32).cast("B").cast("f", shape=(4, 2))[::2]
    assert mv_strided.c_contiguous is False
    from_strided = nb.from_buffer("f32", mv_strided)
    assert from_strided.shape == (2, 2)
    assert from_strided[0] == pytest.approx((10.0, 20.0))
    assert from_strided[1] == pytest.approx((50.0, 60.0))

    # Negative-stride reversed view.
    mv_rev = memoryview(raw_f32).cast("B").cast("f", shape=(4, 2))[::-1]
    from_rev = nb.from_buffer("f32", mv_rev)
    assert from_rev.shape == (4, 2)
    assert from_rev[0] == pytest.approx((70.0, 80.0))
    assert from_rev[3] == pytest.approx((10.0, 20.0))

    # int64 ("q") and platform long ("l" / "L") buffers.
    from_i64 = nb.from_buffer("i32", array.array("q", [1, -2, 3, 4]))
    assert list(from_i64) == [1, -2, 3, 4]
    from_l = nb.from_buffer("i32", array.array("l", [5, 6, 7]))
    assert list(from_l) == [5, 6, 7]
    from_ul = nb.from_buffer("u32", array.array("L", [8, 9, 10]))
    assert list(from_ul) == [8, 9, 10]

    # NativeBuffer dtype conversion and NativeArrayView conversion.
    converted = nb.from_buffer("f64", from_f64)
    assert converted.dtype == "f64"
    assert converted.shape == (3, 2)
    assert converted[1] == pytest.approx((3.0, 4.0))

    # Raw packed bytes still work with explicit cols.
    raw_bytes = array.array("f", [2.0, 4.0, 6.0, 8.0]).tobytes()
    from_bytes = nb.from_buffer("f32", raw_bytes, cols=2)
    assert from_bytes.shape == (2, 2)
    assert from_bytes[1] == pytest.approx((6.0, 8.0))

    # PyBUF_SIMPLE (bytes) and PyBUF_FULL_RO (memoryview) export compliance.
    assert len(bytes(from_bytes)) == 16
    with memoryview(from_bytes) as mv:
        assert mv.ndim == 2
        assert mv.shape == (2, 2)
        assert mv.format == "f"
