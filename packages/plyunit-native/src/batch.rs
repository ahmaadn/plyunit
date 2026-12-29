//! `plyunit._native.batch` — Unified Buffer Renderer (UBR) native Rust backend.
//!
//! Expands SoA sprite fields into CPU staging buffers, uploads via rlgl, and
//! draws texture runs via raw GL `glDrawElements`.

use std::cell::RefCell;
use std::os::raw::{c_int, c_uint, c_void};

use pyo3::exceptions::{PyKeyError, PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::buffer::{with_f32_slice, with_i32_slice, with_u32_slice, with_u8_slice};

const LOC_POSITION: c_uint = 0;
const LOC_TEXCOORD: c_uint = 1;
const LOC_COLOR: c_uint = 3;

const PLYUNIT_OK: i32 = 0;
const PLYUNIT_ERR_INVALID_ARG: i32 = -1;
const PLYUNIT_ERR_NO_DISPATCH: i32 = -2;
const PLYUNIT_ERR_NOT_INIT: i32 = -4;
const PLYUNIT_ERR_CAPACITY: i32 = -5;

#[derive(Clone, Copy, Default)]
struct RlglDispatch {
    rl_load_vertex_array: Option<unsafe extern "C" fn() -> c_uint>,
    rl_enable_vertex_array: Option<unsafe extern "C" fn(c_uint) -> c_int>,
    rl_disable_vertex_array: Option<unsafe extern "C" fn()>,
    rl_unload_vertex_array: Option<unsafe extern "C" fn(c_uint)>,

    rl_load_vertex_buffer: Option<unsafe extern "C" fn(*const c_void, c_int, c_int) -> c_uint>,
    rl_load_vertex_buffer_element: Option<unsafe extern "C" fn(*const c_void, c_int, c_int) -> c_uint>,
    rl_update_vertex_buffer: Option<unsafe extern "C" fn(c_uint, *const c_void, c_int, c_int)>,
    rl_unload_vertex_buffer: Option<unsafe extern "C" fn(c_uint)>,

    rl_set_vertex_attribute: Option<unsafe extern "C" fn(c_uint, c_int, c_int, c_int, c_int, c_int)>,
    rl_enable_vertex_attribute: Option<unsafe extern "C" fn(c_uint)>,

    gl_bind_vertex_array: Option<unsafe extern "C" fn(c_uint)>,
    gl_bind_buffer: Option<unsafe extern "C" fn(c_uint, c_uint)>,
    gl_active_texture: Option<unsafe extern "C" fn(c_uint)>,
    gl_bind_texture: Option<unsafe extern "C" fn(c_uint, c_uint)>,
    gl_draw_elements: Option<unsafe extern "C" fn(c_uint, c_int, c_uint, *const c_void)>,
    gl_uniform1i: Option<unsafe extern "C" fn(c_int, c_int)>,

    rl_float: c_int,
    rl_unsigned_byte: c_int,
    sampler_uniform_loc: c_int,
    gl_texture0: c_uint,
    gl_texture_2d: c_uint,
    gl_element_array_buffer: c_uint,
    gl_triangles: c_uint,
    gl_unsigned_int: c_uint,
}

impl RlglDispatch {
    fn is_complete(&self) -> bool {
        self.rl_load_vertex_array.is_some()
            && self.rl_enable_vertex_array.is_some()
            && self.rl_disable_vertex_array.is_some()
            && self.rl_unload_vertex_array.is_some()
            && self.rl_load_vertex_buffer.is_some()
            && self.rl_load_vertex_buffer_element.is_some()
            && self.rl_update_vertex_buffer.is_some()
            && self.rl_unload_vertex_buffer.is_some()
            && self.rl_set_vertex_attribute.is_some()
            && self.rl_enable_vertex_attribute.is_some()
            && self.gl_bind_vertex_array.is_some()
            && self.gl_bind_buffer.is_some()
            && self.gl_active_texture.is_some()
            && self.gl_bind_texture.is_some()
            && self.gl_draw_elements.is_some()
    }
}

#[derive(Default)]
struct UbrState {
    rlgl: RlglDispatch,
    has_rlgl: bool,
    ready: bool,
    max_sprites: usize,
    vao: c_uint,
    vbo_pos: c_uint,
    vbo_uv: c_uint,
    vbo_col: c_uint,
    ebo: c_uint,
    verts_xyz: Vec<f32>,
    uvs: Vec<f32>,
    colors: Vec<u8>,
    ebo_cpu: Vec<u32>,
}

thread_local! {
    static UBR_STATE: RefCell<UbrState> = RefCell::new(UbrState::default());
}

fn parse_fn_ptr(dict: &Bound<'_, PyDict>, key: &str, required: bool) -> PyResult<usize> {
    let val = dict.get_item(key)?;
    let Some(v) = val else {
        return if required {
            Err(PyKeyError::new_err(key.to_owned()))
        } else {
            Ok(0)
        };
    };
    if v.is_none() {
        return Ok(0);
    }
    if let Ok(addr) = v.extract::<usize>() {
        return Ok(addr);
    }
    Err(PyTypeError::new_err(
        "function pointer must be int address or None",
    ))
}

fn parse_i32(dict: &Bound<'_, PyDict>, key: &str) -> PyResult<c_int> {
    let Some(v) = dict.get_item(key)? else {
        return Err(PyTypeError::new_err(format!("{key} must be int")));
    };
    v.extract::<c_int>()
        .map_err(|_| PyTypeError::new_err(format!("{key} must be int")))
}

fn parse_u32(dict: &Bound<'_, PyDict>, key: &str) -> PyResult<c_uint> {
    let Some(v) = dict.get_item(key)? else {
        return Err(PyTypeError::new_err(format!("{key} must be int")));
    };
    v.extract::<c_uint>()
        .map_err(|_| PyTypeError::new_err(format!("{key} must be int")))
}

macro_rules! fn_opt {
    ($addr:expr, $ty:ty) => {{
        let a: usize = $addr;
        if a == 0 {
            None
        } else {
            Some(unsafe { std::mem::transmute::<usize, $ty>(a) })
        }
    }};
}

fn shutdown_locked(st: &mut UbrState) {
    if st.ready && st.has_rlgl {
        if let Some(unload_vbo) = st.rlgl.rl_unload_vertex_buffer {
            unsafe {
                if st.vbo_pos != 0 {
                    unload_vbo(st.vbo_pos);
                }
                if st.vbo_uv != 0 {
                    unload_vbo(st.vbo_uv);
                }
                if st.vbo_col != 0 {
                    unload_vbo(st.vbo_col);
                }
                if st.ebo != 0 {
                    unload_vbo(st.ebo);
                }
            }
        }
        if let Some(unload_vao) = st.rlgl.rl_unload_vertex_array {
            unsafe {
                if st.vao != 0 {
                    unload_vao(st.vao);
                }
            }
        }
    }
    st.vao = 0;
    st.vbo_pos = 0;
    st.vbo_uv = 0;
    st.vbo_col = 0;
    st.ebo = 0;
    st.verts_xyz.clear();
    st.uvs.clear();
    st.colors.clear();
    st.ebo_cpu.clear();
    st.max_sprites = 0;
    st.ready = false;
}

#[inline]
fn expand_sprite(
    i: usize,
    pos_xy: &[f32],
    size_wh: &[f32],
    origin_xy: &[f32],
    rotation_deg: &[f32],
    rgba: &[u8],
    uv_rect: &[f32],
    verts_xyz: &mut [f32],
    uvs: &mut [f32],
    colors: &mut [u8],
) {
    let px = pos_xy[i * 2];
    let py = pos_xy[i * 2 + 1];
    let dw = size_wh[i * 2];
    let dh = size_wh[i * 2 + 1];
    let ox = origin_xy[i * 2];
    let oy = origin_xy[i * 2 + 1];
    let rot = rotation_deg[i];
    let u0 = uv_rect[i * 4];
    let v0 = uv_rect[i * 4 + 1];
    let u1 = uv_rect[i * 4 + 2];
    let v1 = uv_rect[i * 4 + 3];
    let r = rgba[i * 4];
    let g = rgba[i * 4 + 1];
    let b = rgba[i * 4 + 2];
    let a = rgba[i * 4 + 3];

    let (cx, cy): ([f32; 4], [f32; 4]) = if rot == 0.0 {
        let x0 = px - ox;
        let y0 = py - oy;
        ([x0, x0, x0 + dw, x0 + dw], [y0, y0 + dh, y0 + dh, y0])
    } else {
        let rad = rot * std::f32::consts::PI / 180.0;
        let (sin_r, cos_r) = rad.sin_cos();
        let lx = [-ox, -ox, -ox + dw, -ox + dw];
        let ly = [-oy, -oy + dh, -oy + dh, -oy];
        (
            [
                lx[0] * cos_r - ly[0] * sin_r + px,
                lx[1] * cos_r - ly[1] * sin_r + px,
                lx[2] * cos_r - ly[2] * sin_r + px,
                lx[3] * cos_r - ly[3] * sin_r + px,
            ],
            [
                lx[0] * sin_r + ly[0] * cos_r + py,
                lx[1] * sin_r + ly[1] * cos_r + py,
                lx[2] * sin_r + ly[2] * cos_r + py,
                lx[3] * sin_r + ly[3] * cos_r + py,
            ],
        )
    };
    let us = [u0, u0, u1, u1];
    let vs = [v0, v1, v1, v0];
    let base = i * 4;
    for c in 0..4 {
        let vi = base + c;
        verts_xyz[vi * 3] = cx[c];
        verts_xyz[vi * 3 + 1] = cy[c];
        verts_xyz[vi * 3 + 2] = 0.0;
        uvs[vi * 2] = us[c];
        uvs[vi * 2 + 1] = vs[c];
        colors[vi * 4] = r;
        colors[vi * 4 + 1] = g;
        colors[vi * 4 + 2] = b;
        colors[vi * 4 + 3] = a;
    }
}

#[pyfunction]
fn set_rlgl(dict: &Bound<'_, PyDict>) -> PyResult<()> {
    let d = RlglDispatch {
        rl_load_vertex_array: fn_opt!(
            parse_fn_ptr(dict, "rl_load_vertex_array", true)?,
            unsafe extern "C" fn() -> c_uint
        ),
        rl_enable_vertex_array: fn_opt!(
            parse_fn_ptr(dict, "rl_enable_vertex_array", true)?,
            unsafe extern "C" fn(c_uint) -> c_int
        ),
        rl_disable_vertex_array: fn_opt!(
            parse_fn_ptr(dict, "rl_disable_vertex_array", true)?,
            unsafe extern "C" fn()
        ),
        rl_unload_vertex_array: fn_opt!(
            parse_fn_ptr(dict, "rl_unload_vertex_array", true)?,
            unsafe extern "C" fn(c_uint)
        ),
        rl_load_vertex_buffer: fn_opt!(
            parse_fn_ptr(dict, "rl_load_vertex_buffer", true)?,
            unsafe extern "C" fn(*const c_void, c_int, c_int) -> c_uint
        ),
        rl_load_vertex_buffer_element: fn_opt!(
            parse_fn_ptr(dict, "rl_load_vertex_buffer_element", true)?,
            unsafe extern "C" fn(*const c_void, c_int, c_int) -> c_uint
        ),
        rl_update_vertex_buffer: fn_opt!(
            parse_fn_ptr(dict, "rl_update_vertex_buffer", true)?,
            unsafe extern "C" fn(c_uint, *const c_void, c_int, c_int)
        ),
        rl_unload_vertex_buffer: fn_opt!(
            parse_fn_ptr(dict, "rl_unload_vertex_buffer", true)?,
            unsafe extern "C" fn(c_uint)
        ),
        rl_set_vertex_attribute: fn_opt!(
            parse_fn_ptr(dict, "rl_set_vertex_attribute", true)?,
            unsafe extern "C" fn(c_uint, c_int, c_int, c_int, c_int, c_int)
        ),
        rl_enable_vertex_attribute: fn_opt!(
            parse_fn_ptr(dict, "rl_enable_vertex_attribute", true)?,
            unsafe extern "C" fn(c_uint)
        ),
        gl_bind_vertex_array: fn_opt!(
            parse_fn_ptr(dict, "gl_bind_vertex_array", true)?,
            unsafe extern "C" fn(c_uint)
        ),
        gl_bind_buffer: fn_opt!(
            parse_fn_ptr(dict, "gl_bind_buffer", true)?,
            unsafe extern "C" fn(c_uint, c_uint)
        ),
        gl_active_texture: fn_opt!(
            parse_fn_ptr(dict, "gl_active_texture", true)?,
            unsafe extern "C" fn(c_uint)
        ),
        gl_bind_texture: fn_opt!(
            parse_fn_ptr(dict, "gl_bind_texture", true)?,
            unsafe extern "C" fn(c_uint, c_uint)
        ),
        gl_draw_elements: fn_opt!(
            parse_fn_ptr(dict, "gl_draw_elements", true)?,
            unsafe extern "C" fn(c_uint, c_int, c_uint, *const c_void)
        ),
        gl_uniform1i: fn_opt!(
            parse_fn_ptr(dict, "gl_uniform1i", false)?,
            unsafe extern "C" fn(c_int, c_int)
        ),
        rl_float: parse_i32(dict, "rl_float")?,
        rl_unsigned_byte: parse_i32(dict, "rl_unsigned_byte")?,
        sampler_uniform_loc: parse_i32(dict, "sampler_uniform_loc")?,
        gl_texture0: parse_u32(dict, "gl_texture0")?,
        gl_texture_2d: parse_u32(dict, "gl_texture_2d")?,
        gl_element_array_buffer: parse_u32(dict, "gl_element_array_buffer")?,
        gl_triangles: parse_u32(dict, "gl_triangles")?,
        gl_unsigned_int: parse_u32(dict, "gl_unsigned_int")?,
    };
    UBR_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        st.has_rlgl = d.is_complete();
        st.rlgl = d;
    });
    Ok(())
}

#[pyfunction]
fn clear_rlgl() {
    UBR_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        st.rlgl = RlglDispatch::default();
        st.has_rlgl = false;
    });
}

#[pyfunction]
fn has_rlgl() -> i32 {
    UBR_STATE.with(|cell| i32::from(cell.borrow().has_rlgl))
}

#[pyfunction]
fn ubr_init(max_sprites: i32) -> PyResult<()> {
    UBR_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        if max_sprites <= 0 {
            return Err(PyRuntimeError::new_err(format!(
                "ubr_init failed code={PLYUNIT_ERR_INVALID_ARG} (bind set_rlgl first; GL context required)"
            )));
        }
        if !st.has_rlgl {
            return Err(PyRuntimeError::new_err(format!(
                "ubr_init failed code={PLYUNIT_ERR_NO_DISPATCH} (bind set_rlgl first; GL context required)"
            )));
        }
        if st.ready {
            shutdown_locked(&mut st);
        }

        let max_s = max_sprites as usize;
        let max_v = max_s * 4;
        let max_i = max_s * 6;
        st.max_sprites = max_s;
        st.verts_xyz = vec![0.0; max_v * 3];
        st.uvs = vec![0.0; max_v * 2];
        st.colors = vec![0; max_v * 4];
        st.ebo_cpu = vec![0; max_i];

        for i in 0..max_s {
            let q = i * 6;
            let base = (i * 4) as u32;
            st.ebo_cpu[q] = base;
            st.ebo_cpu[q + 1] = base + 1;
            st.ebo_cpu[q + 2] = base + 2;
            st.ebo_cpu[q + 3] = base;
            st.ebo_cpu[q + 4] = base + 2;
            st.ebo_cpu[q + 5] = base + 3;
        }

        let d = st.rlgl;
        let pos_bytes = (st.verts_xyz.len() * 4) as c_int;
        let uv_bytes = (st.uvs.len() * 4) as c_int;
        let col_bytes = st.colors.len() as c_int;
        let ebo_bytes = (st.ebo_cpu.len() * 4) as c_int;

        unsafe {
            st.vao = d.rl_load_vertex_array.unwrap()();
            d.rl_enable_vertex_array.unwrap()(st.vao);

            st.vbo_pos = d.rl_load_vertex_buffer.unwrap()(
                st.verts_xyz.as_ptr() as *const c_void,
                pos_bytes,
                1,
            );
            d.rl_set_vertex_attribute.unwrap()(LOC_POSITION, 3, d.rl_float, 0, 0, 0);
            d.rl_enable_vertex_attribute.unwrap()(LOC_POSITION);

            st.vbo_uv = d.rl_load_vertex_buffer.unwrap()(
                st.uvs.as_ptr() as *const c_void,
                uv_bytes,
                1,
            );
            d.rl_set_vertex_attribute.unwrap()(LOC_TEXCOORD, 2, d.rl_float, 0, 0, 0);
            d.rl_enable_vertex_attribute.unwrap()(LOC_TEXCOORD);

            st.vbo_col = d.rl_load_vertex_buffer.unwrap()(
                st.colors.as_ptr() as *const c_void,
                col_bytes,
                1,
            );
            d.rl_set_vertex_attribute.unwrap()(LOC_COLOR, 4, d.rl_unsigned_byte, 1, 0, 0);
            d.rl_enable_vertex_attribute.unwrap()(LOC_COLOR);

            st.ebo = d.rl_load_vertex_buffer_element.unwrap()(
                st.ebo_cpu.as_ptr() as *const c_void,
                ebo_bytes,
                0,
            );
            d.rl_disable_vertex_array.unwrap()();
        }
        st.ready = true;
        Ok(())
    })
}

#[pyfunction]
fn ubr_shutdown() {
    UBR_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        shutdown_locked(&mut st);
    });
}

#[pyfunction]
fn ubr_is_ready() -> i32 {
    UBR_STATE.with(|cell| i32::from(cell.borrow().ready))
}

#[pyfunction]
fn ubr_submit_frame(
    pos: &Bound<'_, PyAny>,
    size: &Bound<'_, PyAny>,
    origin: &Bound<'_, PyAny>,
    rotation: &Bound<'_, PyAny>,
    rgba: &Bound<'_, PyAny>,
    uv: &Bound<'_, PyAny>,
    run_starts: &Bound<'_, PyAny>,
    run_counts: &Bound<'_, PyAny>,
    run_tex_ids: &Bound<'_, PyAny>,
    n_sprites: i32,
    n_runs: i32,
) -> PyResult<i32> {
    if n_sprites < 0 || n_runs < 0 {
        return Err(PyValueError::new_err("n_sprites/n_runs must be >= 0"));
    }
    if n_sprites == 0 {
        return Ok(PLYUNIT_OK);
    }
    let ns = n_sprites as usize;
    let nr = n_runs as usize;

    with_f32_slice(pos, ns * 2, "pos", |pos_f| {
        with_f32_slice(size, ns * 2, "size", |size_f| {
            with_f32_slice(origin, ns * 2, "origin", |orig_f| {
                with_f32_slice(rotation, ns, "rotation", |rot_f| {
                    with_u8_slice(rgba, ns * 4, "rgba", |b_rgba| {
                        with_f32_slice(uv, ns * 4, "uv", |uv_f| {
                            let submit = |starts: &[i32], counts: &[i32], tex_ids: &[u32]| -> PyResult<i32> {
                                UBR_STATE.with(|cell| {
                                    let mut st = cell.borrow_mut();
                                    if !st.ready {
                                        return Err(PyRuntimeError::new_err(format!(
                                            "ubr_submit_frame failed code={PLYUNIT_ERR_NOT_INIT}"
                                        )));
                                    }
                                    if !st.has_rlgl {
                                        return Err(PyRuntimeError::new_err(format!(
                                            "ubr_submit_frame failed code={PLYUNIT_ERR_NO_DISPATCH}"
                                        )));
                                    }
                                    if ns > st.max_sprites {
                                        return Err(PyRuntimeError::new_err(format!(
                                            "ubr_submit_frame failed code={PLYUNIT_ERR_CAPACITY}"
                                        )));
                                    }
                                    for i in 0..ns {
                                        let UbrState {
                                            verts_xyz,
                                            uvs,
                                            colors,
                                            ..
                                        } = &mut *st;
                                        expand_sprite(
                                            i, pos_f, size_f, orig_f, rot_f, b_rgba, uv_f,
                                            verts_xyz, uvs, colors,
                                        );
                                    }
                                    let d = st.rlgl;
                                    let n_verts = ns * 4;
                                    unsafe {
                                        d.rl_update_vertex_buffer.unwrap()(
                                            st.vbo_pos,
                                            st.verts_xyz.as_ptr() as *const c_void,
                                            (n_verts * 3 * 4) as c_int,
                                            0,
                                        );
                                        d.rl_update_vertex_buffer.unwrap()(
                                            st.vbo_uv,
                                            st.uvs.as_ptr() as *const c_void,
                                            (n_verts * 2 * 4) as c_int,
                                            0,
                                        );
                                        d.rl_update_vertex_buffer.unwrap()(
                                            st.vbo_col,
                                            st.colors.as_ptr() as *const c_void,
                                            (n_verts * 4) as c_int,
                                            0,
                                        );

                                        d.gl_bind_vertex_array.unwrap()(st.vao);
                                        d.gl_bind_buffer.unwrap()(d.gl_element_array_buffer, st.ebo);
                                        d.gl_active_texture.unwrap()(d.gl_texture0);

                                        for r in 0..nr {
                                            let start = starts[r];
                                            let count = counts[r];
                                            if count <= 0 {
                                                continue;
                                            }
                                            if start < 0 || start + count > n_sprites {
                                                d.gl_bind_vertex_array.unwrap()(0);
                                                d.gl_bind_texture.unwrap()(d.gl_texture_2d, 0);
                                                return Err(PyRuntimeError::new_err(format!(
                                                    "ubr_submit_frame failed code={PLYUNIT_ERR_INVALID_ARG}"
                                                )));
                                            }
                                            d.gl_bind_texture.unwrap()(d.gl_texture_2d, tex_ids[r]);
                                            if let Some(u1i) = d.gl_uniform1i
                                                && d.sampler_uniform_loc >= 0
                                            {
                                                u1i(d.sampler_uniform_loc, 0);
                                            }
                                            let index_count = count * 6;
                                            let byte_offset = (start as usize) * 6 * 4;
                                            d.gl_draw_elements.unwrap()(
                                                d.gl_triangles,
                                                index_count,
                                                d.gl_unsigned_int,
                                                byte_offset as *const c_void,
                                            );
                                        }

                                        d.gl_bind_vertex_array.unwrap()(0);
                                        d.gl_bind_texture.unwrap()(d.gl_texture_2d, 0);
                                    }
                                    Ok(PLYUNIT_OK)
                                })
                            };

                            if nr > 0 {
                                with_i32_slice(run_starts, nr, "run_starts", |starts| {
                                    with_i32_slice(run_counts, nr, "run_counts", |counts| {
                                        with_u32_slice(run_tex_ids, nr, "run_tex_ids", |tex_ids| {
                                            submit(starts, counts, tex_ids)
                                        })
                                    })
                                })
                            } else {
                                submit(&[], &[], &[])
                            }
                        })
                    })
                })
            })
        })
    })
}

#[pyfunction]
fn version() -> &'static str {
    "0.4.0-ubr"
}

pub fn init_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(set_rlgl, m)?)?;
    m.add_function(wrap_pyfunction!(clear_rlgl, m)?)?;
    m.add_function(wrap_pyfunction!(has_rlgl, m)?)?;
    m.add_function(wrap_pyfunction!(ubr_init, m)?)?;
    m.add_function(wrap_pyfunction!(ubr_shutdown, m)?)?;
    m.add_function(wrap_pyfunction!(ubr_is_ready, m)?)?;
    m.add_function(wrap_pyfunction!(ubr_submit_frame, m)?)?;
    m.add_function(wrap_pyfunction!(version, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn expand_sprite_unrotated_writes_quad_vertices_uvs_and_colors() {
        let pos_xy = [10.0_f32, 20.0];
        let size_wh = [32.0_f32, 16.0];
        let origin_xy = [8.0_f32, 4.0];
        let rotation_deg = [0.0_f32];
        let rgba = [10_u8, 20, 30, 255];
        let uv_rect = [0.0_f32, 0.0, 0.5, 1.0];

        let mut verts = [0.0_f32; 12];
        let mut uvs = [0.0_f32; 8];
        let mut colors = [0_u8; 16];

        expand_sprite(
            0,
            &pos_xy,
            &size_wh,
            &origin_xy,
            &rotation_deg,
            &rgba,
            &uv_rect,
            &mut verts,
            &mut uvs,
            &mut colors,
        );

        // x0 = 10 - 8 = 2, y0 = 20 - 4 = 16
        assert_eq!(verts[0..3], [2.0, 16.0, 0.0]);
        assert_eq!(verts[3..6], [2.0, 32.0, 0.0]);
        assert_eq!(verts[6..9], [34.0, 32.0, 0.0]);
        assert_eq!(verts[9..12], [34.0, 16.0, 0.0]);
        assert_eq!(uvs, [0.0, 0.0, 0.0, 1.0, 0.5, 1.0, 0.5, 0.0]);
        assert_eq!(&colors[0..4], &[10, 20, 30, 255]);
        assert_eq!(&colors[12..16], &[10, 20, 30, 255]);
    }

    #[test]
    fn expand_sprite_rotated_90_degrees_rotates_around_origin() {
        let pos_xy = [100.0_f32, 50.0];
        let size_wh = [20.0_f32, 10.0];
        let origin_xy = [0.0_f32, 0.0];
        let rotation_deg = [90.0_f32];
        let rgba = [255_u8, 0, 0, 128];
        let uv_rect = [0.0_f32, 0.0, 1.0, 1.0];

        let mut verts = [0.0_f32; 12];
        let mut uvs = [0.0_f32; 8];
        let mut colors = [0_u8; 16];

        expand_sprite(
            0,
            &pos_xy,
            &size_wh,
            &origin_xy,
            &rotation_deg,
            &rgba,
            &uv_rect,
            &mut verts,
            &mut uvs,
            &mut colors,
        );

        // Local corner (20, 0) rotated +90 deg around (0, 0) -> (0, 20) + (100, 50)
        assert!((verts[9] - 100.0).abs() < 1e-4);
        assert!((verts[10] - 70.0).abs() < 1e-4);
        // Local corner (0, 10) rotated +90 deg around (0, 0) -> (-10, 0) + (100, 50)
        assert!((verts[3] - 90.0).abs() < 1e-4);
        assert!((verts[4] - 50.0).abs() < 1e-4);
    }
}
