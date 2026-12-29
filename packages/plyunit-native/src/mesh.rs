//! `plyunit._native.mesh` — Arbitrary 2D mesh geometry, polyline/shape
//! tessellation, and native rlgl/OpenGL submission backend (`Mesh2D`, `Line2D`,
//! and `ShapeRenderer`).

use std::cell::RefCell;
use std::f32::consts::{PI, TAU};
use std::os::raw::{c_int, c_uint, c_void};

use pyo3::exceptions::{PyKeyError, PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::buffer::{
    NativeBuffer, with_f32_slice, with_i32_slice, with_u8_slice,
};

const LOC_POSITION: c_uint = 0;
const LOC_TEXCOORD: c_uint = 1;
const LOC_COLOR: c_uint = 3;

const PLYUNIT_OK: i32 = 0;
const PLYUNIT_ERR_INVALID_ARG: i32 = -1;
const PLYUNIT_ERR_NO_DISPATCH: i32 = -2;
const PLYUNIT_ERR_NOT_INIT: i32 = -4;
const PLYUNIT_ERR_CAPACITY: i32 = -5;

const PRIM_TRIANGLES: u8 = 0;
const PRIM_TRIANGLE_STRIP: u8 = 1;

#[derive(Clone, Copy, Default)]
struct RlglDispatch {
    rl_load_vertex_array: Option<unsafe extern "C" fn() -> c_uint>,
    rl_enable_vertex_array: Option<unsafe extern "C" fn(c_uint) -> c_int>,
    rl_disable_vertex_array: Option<unsafe extern "C" fn()>,
    rl_unload_vertex_array: Option<unsafe extern "C" fn(c_uint)>,

    rl_load_vertex_buffer: Option<unsafe extern "C" fn(*const c_void, c_int, c_int) -> c_uint>,
    rl_load_vertex_buffer_element:
        Option<unsafe extern "C" fn(*const c_void, c_int, c_int) -> c_uint>,
    rl_update_vertex_buffer: Option<unsafe extern "C" fn(c_uint, *const c_void, c_int, c_int)>,
    rl_unload_vertex_buffer: Option<unsafe extern "C" fn(c_uint)>,

    rl_set_vertex_attribute:
        Option<unsafe extern "C" fn(c_uint, c_int, c_int, c_int, c_int, c_int)>,
    rl_enable_vertex_attribute: Option<unsafe extern "C" fn(c_uint)>,

    gl_bind_vertex_array: Option<unsafe extern "C" fn(c_uint)>,
    gl_bind_buffer: Option<unsafe extern "C" fn(c_uint, c_uint)>,
    gl_active_texture: Option<unsafe extern "C" fn(c_uint)>,
    gl_bind_texture: Option<unsafe extern "C" fn(c_uint, c_uint)>,
    gl_draw_elements: Option<unsafe extern "C" fn(c_uint, c_int, c_uint, *const c_void)>,
    gl_draw_arrays: Option<unsafe extern "C" fn(c_uint, c_int, c_int)>,
    gl_uniform1i: Option<unsafe extern "C" fn(c_int, c_int)>,

    rl_float: c_int,
    rl_unsigned_byte: c_int,
    sampler_uniform_loc: c_int,
    gl_texture0: c_uint,
    gl_texture_2d: c_uint,
    gl_element_array_buffer: c_uint,
    gl_triangles: c_uint,
    gl_triangle_strip: c_uint,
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
            && self.gl_draw_arrays.is_some()
    }
}

#[derive(Default)]
struct MeshState {
    rlgl: RlglDispatch,
    has_rlgl: bool,
    ready: bool,
    max_vertices: usize,
    max_indices: usize,
    vao: c_uint,
    vbo_pos: c_uint,
    vbo_uv: c_uint,
    vbo_col: c_uint,
    ebo: c_uint,
    verts_xyz: Vec<f32>,
    colors: Vec<u8>,
}

thread_local! {
    static MESH_STATE: RefCell<MeshState> = RefCell::new(MeshState::default());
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

fn shutdown_locked(st: &mut MeshState) {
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
    st.colors.clear();
    st.max_vertices = 0;
    st.max_indices = 0;
    st.ready = false;
}

fn alloc_gpu_buffers(st: &mut MeshState, max_v: usize, max_i: usize) {
    st.max_vertices = max_v;
    st.max_indices = max_i;
    st.verts_xyz = vec![0.0; max_v * 3];
    st.colors = vec![0; max_v * 4];
    let zero_uvs = vec![0.0f32; max_v * 2];
    let zero_ebo = vec![0u32; max_i];

    let d = st.rlgl;
    let pos_bytes = (st.verts_xyz.len() * 4) as c_int;
    let uv_bytes = (zero_uvs.len() * 4) as c_int;
    let col_bytes = st.colors.len() as c_int;
    let ebo_bytes = (zero_ebo.len() * 4) as c_int;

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
            zero_uvs.as_ptr() as *const c_void,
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
            zero_ebo.as_ptr() as *const c_void,
            ebo_bytes,
            1,
        );
        d.rl_disable_vertex_array.unwrap()();
    }
    st.ready = true;
}

fn compute_bounds(positions: &[f32]) -> Option<(f32, f32, f32, f32)> {
    let n = positions.len() / 2;
    if n == 0 {
        return None;
    }
    let mut min_x = positions[0];
    let mut min_y = positions[1];
    let mut max_x = min_x;
    let mut max_y = min_y;
    for i in 1..n {
        let x = positions[i * 2];
        let y = positions[i * 2 + 1];
        if x < min_x {
            min_x = x;
        }
        if x > max_x {
            max_x = x;
        }
        if y < min_y {
            min_y = y;
        }
        if y > max_y {
            max_y = y;
        }
    }
    Some((min_x, min_y, max_x, max_y))
}

#[pyclass(unsendable)]
pub struct NativeMeshGeometry {
    pub(crate) primitive: u8,
    pub(crate) positions: Vec<f32>,
    pub(crate) uvs: Vec<f32>,
    pub(crate) colors: Vec<u8>,
    pub(crate) indices: Vec<u32>,
    pub(crate) bounds: Option<(f32, f32, f32, f32)>,
    pub(crate) revision: u64,
}

impl NativeMeshGeometry {
    fn empty() -> Self {
        Self {
            primitive: PRIM_TRIANGLES,
            positions: Vec::new(),
            uvs: Vec::new(),
            colors: Vec::new(),
            indices: Vec::new(),
            bounds: None,
            revision: 1,
        }
    }

    fn clear_buffers(&mut self) {
        self.primitive = PRIM_TRIANGLES;
        self.positions.clear();
        self.uvs.clear();
        self.colors.clear();
        self.indices.clear();
        self.bounds = None;
    }

    fn finalize_tessellation(&mut self) {
        self.bounds = compute_bounds(&self.positions);
        self.revision = self.revision.wrapping_add(1);
    }

    #[inline]
    fn push_vertex(&mut self, x: f32, y: f32, u: f32, v: f32, rgba: [u8; 4]) -> u32 {
        let idx = (self.positions.len() / 2) as u32;
        self.positions.push(x);
        self.positions.push(y);
        self.uvs.push(u);
        self.uvs.push(v);
        self.colors.extend_from_slice(&rgba);
        idx
    }

    #[inline]
    fn push_tri(&mut self, a: u32, b: u32, c: u32) {
        self.indices.push(a);
        self.indices.push(b);
        self.indices.push(c);
    }

    fn populate_validated(
        &mut self,
        positions: &Bound<'_, PyAny>,
        vertex_count: usize,
        uvs: Option<&Bound<'_, PyAny>>,
        colors: Option<&Bound<'_, PyAny>>,
        indices: Option<&Bound<'_, PyAny>>,
        index_count: usize,
        primitive: i32,
    ) -> PyResult<()> {
        if primitive != 0 && primitive != 1 {
            return Err(PyValueError::new_err(format!(
                "invalid mesh primitive {primitive}; expected 0 (triangles) or 1 (triangle_strip)"
            )));
        }
        let prim_u8 = primitive as u8;

        let new_positions: Vec<f32> = with_f32_slice(positions, 0, "positions", |s| {
            if s.len() != vertex_count * 2 {
                return Err(PyValueError::new_err(format!(
                    "positions length mismatch: got {} floats, expected {} (2 * vertex_count={vertex_count})",
                    s.len(),
                    vertex_count * 2
                )));
            }
            if s.iter().any(|v| !v.is_finite()) {
                return Err(PyValueError::new_err("positions must contain finite floats"));
            }
            Ok(s.to_vec())
        })?;

        let new_uvs: Vec<f32> = if let Some(uv_obj) = uvs {
            with_f32_slice(uv_obj, 0, "uvs", |s| {
                if s.len() != vertex_count * 2 {
                    return Err(PyValueError::new_err(format!(
                        "uvs length mismatch: got {} floats, expected {} (2 * vertex_count={vertex_count})",
                        s.len(),
                        vertex_count * 2
                    )));
                }
                if s.iter().any(|v| !v.is_finite()) {
                    return Err(PyValueError::new_err("uvs must contain finite floats"));
                }
                Ok(s.to_vec())
            })?
        } else {
            vec![0.0; vertex_count * 2]
        };

        let new_colors: Vec<u8> = if let Some(col_obj) = colors {
            with_u8_slice(col_obj, 0, "colors", |s| {
                if s.len() != vertex_count * 4 {
                    return Err(PyValueError::new_err(format!(
                        "colors length mismatch: got {} bytes, expected {} (4 * vertex_count={vertex_count})",
                        s.len(),
                        vertex_count * 4
                    )));
                }
                Ok(s.to_vec())
            })?
        } else {
            vec![255; vertex_count * 4]
        };

        let new_indices: Vec<u32> = if let Some(idx_obj) = indices {
            with_i32_slice(idx_obj, 0, "indices", |s| {
                let expected = if index_count > 0 {
                    if s.len() != index_count {
                        return Err(PyValueError::new_err(format!(
                            "indices length mismatch: got {}, expected index_count={index_count}",
                            s.len()
                        )));
                    }
                    index_count
                } else {
                    s.len()
                };
                if prim_u8 == PRIM_TRIANGLES && !expected.is_multiple_of(3) {
                    return Err(PyValueError::new_err(format!(
                        "triangles primitive requires index count divisible by 3, got {expected}"
                    )));
                }
                let mut out = Vec::with_capacity(expected);
                for &idx in &s[..expected] {
                    if idx < 0 || (idx as usize) >= vertex_count {
                        return Err(PyValueError::new_err(format!(
                            "mesh index {idx} out of range [0, {vertex_count})"
                        )));
                    }
                    out.push(idx as u32);
                }
                Ok(out)
            })?
        } else {
            if prim_u8 == PRIM_TRIANGLES && !vertex_count.is_multiple_of(3) {
                return Err(PyValueError::new_err(format!(
                    "unindexed triangles primitive requires vertex_count divisible by 3, got {vertex_count}"
                )));
            }
            Vec::new()
        };

        self.primitive = prim_u8;
        self.bounds = compute_bounds(&new_positions);
        self.positions = new_positions;
        self.uvs = new_uvs;
        self.colors = new_colors;
        self.indices = new_indices;
        self.revision = self.revision.wrapping_add(1);
        Ok(())
    }
}

#[pymethods]
impl NativeMeshGeometry {
    #[new]
    #[pyo3(signature = (positions, vertex_count, *, uvs=None, colors=None, indices=None, index_count=0, primitive=0))]
    fn new(
        positions: &Bound<'_, PyAny>,
        vertex_count: usize,
        uvs: Option<&Bound<'_, PyAny>>,
        colors: Option<&Bound<'_, PyAny>>,
        indices: Option<&Bound<'_, PyAny>>,
        index_count: usize,
        primitive: i32,
    ) -> PyResult<Self> {
        let mut geom = Self::empty();
        geom.revision = 0;
        geom.populate_validated(
            positions,
            vertex_count,
            uvs,
            colors,
            indices,
            index_count,
            primitive,
        )?;
        Ok(geom)
    }

    #[getter]
    fn vertex_count(&self) -> usize {
        self.positions.len() / 2
    }

    #[getter]
    fn index_count(&self) -> usize {
        self.indices.len()
    }

    #[getter]
    fn primitive(&self) -> i32 {
        i32::from(self.primitive)
    }

    #[getter]
    fn revision(&self) -> u64 {
        self.revision
    }

    #[getter]
    fn bounds(&self) -> Option<(f32, f32, f32, f32)> {
        self.bounds
    }

    #[pyo3(signature = (positions, vertex_count, *, uvs=None, colors=None, indices=None, index_count=0, primitive=0))]
    fn set_mesh(
        &mut self,
        positions: &Bound<'_, PyAny>,
        vertex_count: usize,
        uvs: Option<&Bound<'_, PyAny>>,
        colors: Option<&Bound<'_, PyAny>>,
        indices: Option<&Bound<'_, PyAny>>,
        index_count: usize,
        primitive: i32,
    ) -> PyResult<()> {
        self.populate_validated(
            positions,
            vertex_count,
            uvs,
            colors,
            indices,
            index_count,
            primitive,
        )
    }

    fn update_positions(
        &mut self,
        positions: &Bound<'_, PyAny>,
        vertex_count: usize,
    ) -> PyResult<()> {
        let cur_v = self.positions.len() / 2;
        if vertex_count != cur_v {
            return Err(PyValueError::new_err(format!(
                "update_positions vertex_count {vertex_count} does not match existing vertex_count {cur_v}"
            )));
        }
        with_f32_slice(positions, 0, "positions", |s| {
            if s.len() != vertex_count * 2 {
                return Err(PyValueError::new_err(format!(
                    "positions length mismatch: got {} floats, expected {}",
                    s.len(),
                    vertex_count * 2
                )));
            }
            if s.iter().any(|v| !v.is_finite()) {
                return Err(PyValueError::new_err("positions must contain finite floats"));
            }
            self.positions.clear();
            self.positions.extend_from_slice(s);
            self.bounds = compute_bounds(&self.positions);
            self.revision = self.revision.wrapping_add(1);
            Ok(())
        })
    }

    fn positions_buffer(&self) -> NativeBuffer {
        NativeBuffer::from_f32_vec(self.positions.clone(), self.positions.len() / 2, 2, 2)
    }

    fn uvs_buffer(&self) -> NativeBuffer {
        NativeBuffer::from_f32_vec(self.uvs.clone(), self.uvs.len() / 2, 2, 2)
    }

    fn indices_buffer(&self) -> NativeBuffer {
        NativeBuffer::from_i32_vec(self.indices.iter().map(|&i| i as i32).collect())
    }
}

// ---------------------------------------------------------------------------
// Polyline & Shape Tessellation Helpers
// ---------------------------------------------------------------------------

#[inline]
fn sample_gradient(grad: &[[u8; 4]], t: f32) -> [u8; 4] {
    if grad.is_empty() {
        return [255, 255, 255, 255];
    }
    if grad.len() == 1 {
        return grad[0];
    }
    let scaled = t.clamp(0.0, 1.0) * (grad.len() - 1) as f32;
    let i0 = (scaled.floor() as usize).min(grad.len() - 2);
    let i1 = i0 + 1;
    let f = scaled - i0 as f32;
    let c0 = grad[i0];
    let c1 = grad[i1];
    [
        (c0[0] as f32 + (c1[0] as f32 - c0[0] as f32) * f).round() as u8,
        (c0[1] as f32 + (c1[1] as f32 - c0[1] as f32) * f).round() as u8,
        (c0[2] as f32 + (c1[2] as f32 - c0[2] as f32) * f).round() as u8,
        (c0[3] as f32 + (c1[3] as f32 - c0[3] as f32) * f).round() as u8,
    ]
}

#[allow(clippy::too_many_arguments)]
fn tessellate_polyline_into(
    geom: &mut NativeMeshGeometry,
    raw_pts: &[(f32, f32)],
    width: f32,
    closed: bool,
    joint_mode: i32,
    cap_mode: i32,
    sharp_limit: f32,
    texture_mode: i32,
    grad: &[[u8; 4]],
    antialiased: bool,
) {
    if width <= 0.0 || raw_pts.len() < 2 {
        return;
    }

    let mut pts: Vec<(f32, f32)> = Vec::with_capacity(raw_pts.len());
    for &(x, y) in raw_pts {
        if let Some(&(lx, ly)) = pts.last() {
            let dx = x - lx;
            let dy = y - ly;
            if dx * dx + dy * dy <= 1e-12 {
                continue;
            }
        }
        pts.push((x, y));
    }
    if closed && pts.len() >= 2 {
        let (fx, fy) = pts[0];
        let (lx, ly) = *pts.last().unwrap();
        let dx = fx - lx;
        let dy = fy - ly;
        if dx * dx + dy * dy <= 1e-12 {
            pts.pop();
        }
    }
    if pts.len() < 2 || (closed && pts.len() < 2) {
        return;
    }

    let n_pts = pts.len();
    let n_seg = if closed { n_pts } else { n_pts - 1 };

    let mut dirs: Vec<(f32, f32)> = Vec::with_capacity(n_seg);
    let mut nrms: Vec<(f32, f32)> = Vec::with_capacity(n_seg);
    let mut cum_len: Vec<f32> = Vec::with_capacity(n_seg + 1);
    cum_len.push(0.0);
    let mut total_len = 0.0f32;

    for i in 0..n_seg {
        let p0 = pts[i];
        let p1 = pts[(i + 1) % n_pts];
        let dx = p1.0 - p0.0;
        let dy = p1.1 - p0.1;
        let len = (dx * dx + dy * dy).sqrt().max(1e-6);
        let ux = dx / len;
        let uy = dy / len;
        dirs.push((ux, uy));
        nrms.push((-uy, ux));
        total_len += len;
        cum_len.push(total_len);
    }

    let hw = width * 0.5;
    let miter_limit = sharp_limit.max(1.0);
    let u_at = |dist: f32| -> f32 {
        match texture_mode {
            1 => dist / width.max(1e-6),
            2 => {
                if total_len > 1e-6 {
                    dist / total_len
                } else {
                    0.0
                }
            }
            _ => 0.0,
        }
    };
    let col_at = |dist: f32| -> [u8; 4] {
        let t = if total_len > 1e-6 {
            dist / total_len
        } else {
            0.0
        };
        sample_gradient(grad, t)
    };

    // For each segment s, store start pair (plus_idx, minus_idx) and end pair (plus_idx, minus_idx).
    let mut seg_start_pair = vec![(0u32, 0u32); n_seg];
    let mut seg_end_pair = vec![(0u32, 0u32); n_seg];

    // Also track outer vertices for AA fringe when antialiased=true.
    let mut seg_start_pos = vec![((0.0f32, 0.0f32), (0.0f32, 0.0f32)); n_seg];
    let mut seg_end_pos = vec![((0.0f32, 0.0f32), (0.0f32, 0.0f32)); n_seg];

    // Handle open endpoints (start of seg 0, end of seg n_seg - 1)
    if !closed {
        let p_first = pts[0];
        let d0 = dirs[0];
        let n0 = nrms[0];
        let ext0 = if cap_mode == 1 { hw } else { 0.0 };
        let base0 = (p_first.0 - d0.0 * ext0, p_first.1 - d0.1 * ext0);
        let c0 = col_at(0.0);
        let u0 = u_at(0.0);
        let p_plus = (base0.0 + n0.0 * hw, base0.1 + n0.1 * hw);
        let p_minus = (base0.0 - n0.0 * hw, base0.1 - n0.1 * hw);
        let vp = geom.push_vertex(p_plus.0, p_plus.1, u0, 0.0, c0);
        let vm = geom.push_vertex(p_minus.0, p_minus.1, u0, 1.0, c0);
        seg_start_pair[0] = (vp, vm);
        seg_start_pos[0] = (p_plus, p_minus);

        if cap_mode == 2 {
            // Round start cap: semicircle from +n0 around -d0 to -n0
            let arc_steps = 8usize;
            let center_idx = geom.push_vertex(p_first.0, p_first.1, u0, 0.5, c0);
            let base_ang = n0.1.atan2(n0.0);
            let mut prev_idx = vp;
            for step in 1..arc_steps {
                let ang = base_ang + (PI * step as f32) / arc_steps as f32;
                let (sn, cs) = ang.sin_cos();
                let rx = p_first.0 + cs * hw;
                let ry = p_first.1 + sn * hw;
                let cur_idx = geom.push_vertex(rx, ry, u0, 0.0, c0);
                geom.push_tri(center_idx, prev_idx, cur_idx);
                prev_idx = cur_idx;
            }
            geom.push_tri(center_idx, prev_idx, vm);
        }

        let last_s = n_seg - 1;
        let p_last = pts[n_pts - 1];
        let dl = dirs[last_s];
        let nl = nrms[last_s];
        let extl = if cap_mode == 1 { hw } else { 0.0 };
        let basel = (p_last.0 + dl.0 * extl, p_last.1 + dl.1 * extl);
        let cl = col_at(total_len);
        let ul = u_at(total_len);
        let l_plus = (basel.0 + nl.0 * hw, basel.1 + nl.1 * hw);
        let l_minus = (basel.0 - nl.0 * hw, basel.1 - nl.1 * hw);
        let vlp = geom.push_vertex(l_plus.0, l_plus.1, ul, 0.0, cl);
        let vlm = geom.push_vertex(l_minus.0, l_minus.1, ul, 1.0, cl);
        seg_end_pair[last_s] = (vlp, vlm);
        seg_end_pos[last_s] = (l_plus, l_minus);

        if cap_mode == 2 {
            // Round end cap: semicircle from -nl around +dl to +nl
            let arc_steps = 8usize;
            let center_idx = geom.push_vertex(p_last.0, p_last.1, ul, 0.5, cl);
            let base_ang = (-nl.1).atan2(-nl.0);
            let mut prev_idx = vlm;
            for step in 1..arc_steps {
                let ang = base_ang + (PI * step as f32) / arc_steps as f32;
                let (sn, cs) = ang.sin_cos();
                let rx = p_last.0 + cs * hw;
                let ry = p_last.1 + sn * hw;
                let cur_idx = geom.push_vertex(rx, ry, ul, 1.0, cl);
                geom.push_tri(center_idx, prev_idx, cur_idx);
                prev_idx = cur_idx;
            }
            geom.push_tri(center_idx, prev_idx, vlp);
        }
    }

    // Interior joints (1..n_pts-1 if open, 0..n_pts if closed)
    let joint_start = if closed { 0 } else { 1 };
    let joint_end = if closed { n_pts } else { n_pts - 1 };

    for j in joint_start..joint_end {
        let s_prev = if j == 0 { n_seg - 1 } else { j - 1 };
        let s_next = j;
        let p = pts[j];
        let d0 = dirs[s_prev];
        let d1 = dirs[s_next];
        let n0 = nrms[s_prev];
        let n1 = nrms[s_next];

        let dist_prev = cum_len[s_prev + 1];
        let dist_next = cum_len[s_next];
        let col = col_at(dist_next);
        let u_prev = u_at(dist_prev);
        let u_next = u_at(dist_next);
        let uv_seam = (u_prev - u_next).abs() > 1e-5;

        let cross = d0.0 * d1.1 - d0.1 * d1.0;
        let dot = d0.0 * d1.0 + d0.1 * d1.1;

        let mx_raw = n0.0 + n1.0;
        let my_raw = n0.1 + n1.1;
        let m_len = (mx_raw * mx_raw + my_raw * my_raw).sqrt();
        let (mx, my, miter_ratio) = if m_len > 1e-5 {
            let ux = mx_raw / m_len;
            let uy = my_raw / m_len;
            let denom = (ux * n1.0 + uy * n1.1).abs();
            if denom > 1e-4 {
                (ux, uy, 1.0 / denom)
            } else {
                (n1.0, n1.1, f32::INFINITY)
            }
        } else {
            (n1.0, n1.1, f32::INFINITY)
        };

        let is_collinear = cross.abs() <= 1e-5 && dot > 0.0;
        let use_miter = is_collinear || (joint_mode == 0 && miter_ratio <= miter_limit);

        if use_miter {
            let scale = if is_collinear { hw } else { hw * miter_ratio };
            let nx = if is_collinear { n1.0 } else { mx };
            let ny = if is_collinear { n1.1 } else { my };
            let p_plus = (p.0 + nx * scale, p.1 + ny * scale);
            let p_minus = (p.0 - nx * scale, p.1 - ny * scale);
            if uv_seam {
                let vp0 = geom.push_vertex(p_plus.0, p_plus.1, u_prev, 0.0, col);
                let vm0 = geom.push_vertex(p_minus.0, p_minus.1, u_prev, 1.0, col);
                let vp1 = geom.push_vertex(p_plus.0, p_plus.1, u_next, 0.0, col);
                let vm1 = geom.push_vertex(p_minus.0, p_minus.1, u_next, 1.0, col);
                seg_end_pair[s_prev] = (vp0, vm0);
                seg_start_pair[s_next] = (vp1, vm1);
            } else {
                let vp = geom.push_vertex(p_plus.0, p_plus.1, u_next, 0.0, col);
                let vm = geom.push_vertex(p_minus.0, p_minus.1, u_next, 1.0, col);
                seg_end_pair[s_prev] = (vp, vm);
                seg_start_pair[s_next] = (vp, vm);
            }
            seg_end_pos[s_prev] = (p_plus, p_minus);
            seg_start_pos[s_next] = (p_plus, p_minus);
        } else {
            let p0_plus = (p.0 + n0.0 * hw, p.1 + n0.1 * hw);
            let p0_minus = (p.0 - n0.0 * hw, p.1 - n0.1 * hw);
            let p1_plus = (p.0 + n1.0 * hw, p.1 + n1.1 * hw);
            let p1_minus = (p.0 - n1.0 * hw, p.1 - n1.1 * hw);

            // Clamp the shared inner miter point so sharp hairpins never explode.
            let prev_len = (cum_len[s_prev + 1] - cum_len[s_prev]).max(1e-4);
            let next_len = (cum_len[s_next + 1] - cum_len[s_next]).max(1e-4);
            let inner_cap = (prev_len.min(next_len) / hw.max(1e-4)).max(1.0);
            let inner_scale = if miter_ratio.is_finite() {
                hw * miter_ratio.min(inner_cap)
            } else {
                0.0
            };

            if cross > 0.0 {
                // +n is inner concave side (shared vertex -> zero overdraw/gap);
                // -n is outer convex side (bevel or round fan).
                let p_inner = if miter_ratio.is_finite() && inner_scale > 0.0 {
                    (p.0 + mx * inner_scale, p.1 + my * inner_scale)
                } else {
                    p
                };
                let vp_in0 = geom.push_vertex(p_inner.0, p_inner.1, u_prev, 0.0, col);
                let vp_in1 = if uv_seam {
                    geom.push_vertex(p_inner.0, p_inner.1, u_next, 0.0, col)
                } else {
                    vp_in0
                };
                let vm0 = geom.push_vertex(p0_minus.0, p0_minus.1, u_prev, 1.0, col);
                let vm1 = geom.push_vertex(p1_minus.0, p1_minus.1, u_next, 1.0, col);

                seg_end_pair[s_prev] = (vp_in0, vm0);
                seg_start_pair[s_next] = (vp_in1, vm1);
                seg_end_pos[s_prev] = (p_inner, p0_minus);
                seg_start_pos[s_next] = (p_inner, p1_minus);

                if joint_mode == 2 {
                    let a0 = (-n0.1).atan2(-n0.0);
                    let mut a1 = (-n1.1).atan2(-n1.0);
                    let mut diff = a1 - a0;
                    while diff <= -PI {
                        diff += TAU;
                    }
                    while diff > PI {
                        diff -= TAU;
                    }
                    a1 = a0 + diff;
                    let steps = ((diff.abs() / (PI * 0.125)).ceil() as usize).clamp(2, 12);
                    let mut prev_idx = vm0;
                    for s in 1..steps {
                        let ang = a0 + (a1 - a0) * (s as f32 / steps as f32);
                        let (sn, cs) = ang.sin_cos();
                        let cur_idx =
                            geom.push_vertex(p.0 + cs * hw, p.1 + sn * hw, u_next, 1.0, col);
                        geom.push_tri(vp_in1, prev_idx, cur_idx);
                        prev_idx = cur_idx;
                    }
                    geom.push_tri(vp_in1, prev_idx, vm1);
                } else {
                    geom.push_tri(vp_in1, vm0, vm1);
                }
            } else {
                // -n is inner concave side (shared vertex -> zero overdraw/gap);
                // +n is outer convex side (bevel or round fan).
                let p_inner = if miter_ratio.is_finite() && inner_scale > 0.0 {
                    (p.0 - mx * inner_scale, p.1 - my * inner_scale)
                } else {
                    p
                };
                let vm_in0 = geom.push_vertex(p_inner.0, p_inner.1, u_prev, 1.0, col);
                let vm_in1 = if uv_seam {
                    geom.push_vertex(p_inner.0, p_inner.1, u_next, 1.0, col)
                } else {
                    vm_in0
                };
                let vp0 = geom.push_vertex(p0_plus.0, p0_plus.1, u_prev, 0.0, col);
                let vp1 = geom.push_vertex(p1_plus.0, p1_plus.1, u_next, 0.0, col);

                seg_end_pair[s_prev] = (vp0, vm_in0);
                seg_start_pair[s_next] = (vp1, vm_in1);
                seg_end_pos[s_prev] = (p0_plus, p_inner);
                seg_start_pos[s_next] = (p1_plus, p_inner);

                if joint_mode == 2 {
                    let a0 = n0.1.atan2(n0.0);
                    let mut a1 = n1.1.atan2(n1.0);
                    let mut diff = a1 - a0;
                    while diff <= -PI {
                        diff += TAU;
                    }
                    while diff > PI {
                        diff -= TAU;
                    }
                    a1 = a0 + diff;
                    let steps = ((diff.abs() / (PI * 0.125)).ceil() as usize).clamp(2, 12);
                    let mut prev_idx = vp0;
                    for s in 1..steps {
                        let ang = a0 + (a1 - a0) * (s as f32 / steps as f32);
                        let (sn, cs) = ang.sin_cos();
                        let cur_idx =
                            geom.push_vertex(p.0 + cs * hw, p.1 + sn * hw, u_next, 0.0, col);
                        geom.push_tri(vm_in1, prev_idx, cur_idx);
                        prev_idx = cur_idx;
                    }
                    geom.push_tri(vm_in1, prev_idx, vp1);
                } else {
                    geom.push_tri(vm_in1, vp0, vp1);
                }
            }
        }
    }

    // Emit segment quads (2 triangles per segment)
    for s in 0..n_seg {
        let (sp, sm) = seg_start_pair[s];
        let (ep, em) = seg_end_pair[s];
        geom.push_tri(sp, sm, em);
        geom.push_tri(sp, em, ep);

        if antialiased {
            let n = nrms[s];
            let (s_plus, s_minus) = seg_start_pos[s];
            let (e_plus, e_minus) = seg_end_pos[s];
            let c_start = col_at(cum_len[s]);
            let c_end = col_at(cum_len[s + 1]);
            let c_start_zero = [c_start[0], c_start[1], c_start[2], 0];
            let c_end_zero = [c_end[0], c_end[1], c_end[2], 0];
            let u_s = u_at(cum_len[s]);
            let u_e = u_at(cum_len[s + 1]);

            let fp0 = geom.push_vertex(s_plus.0 + n.0, s_plus.1 + n.1, u_s, 0.0, c_start_zero);
            let fp1 = geom.push_vertex(e_plus.0 + n.0, e_plus.1 + n.1, u_e, 0.0, c_end_zero);
            geom.push_tri(fp0, sp, ep);
            geom.push_tri(fp0, ep, fp1);

            let fm0 =
                geom.push_vertex(s_minus.0 - n.0, s_minus.1 - n.1, u_s, 1.0, c_start_zero);
            let fm1 =
                geom.push_vertex(e_minus.0 - n.0, e_minus.1 - n.1, u_e, 1.0, c_end_zero);
            geom.push_tri(sm, fm0, fm1);
            geom.push_tri(sm, fm1, em);
        }
    }
}

fn signed_polygon_area(pts: &[(f32, f32)]) -> f32 {
    let n = pts.len();
    if n < 3 {
        return 0.0;
    }
    let mut area = 0.0f32;
    for i in 0..n {
        let (x0, y0) = pts[i];
        let (x1, y1) = pts[(i + 1) % n];
        area += x0 * y1 - x1 * y0;
    }
    area * 0.5
}

#[inline]
fn cross2d(a: (f32, f32), b: (f32, f32), c: (f32, f32)) -> f32 {
    (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0)
}

#[inline]
fn point_in_tri(p: (f32, f32), a: (f32, f32), b: (f32, f32), c: (f32, f32)) -> bool {
    let c1 = cross2d(a, b, p);
    let c2 = cross2d(b, c, p);
    let c3 = cross2d(c, a, p);
    c1 >= -1e-6 && c2 >= -1e-6 && c3 >= -1e-6
}

fn ear_clip_polygon_into(geom: &mut NativeMeshGeometry, raw_pts: &[(f32, f32)], rgba: [u8; 4]) {
    let mut pts: Vec<(f32, f32)> = Vec::with_capacity(raw_pts.len());
    for &p in raw_pts {
        if let Some(&last) = pts.last() {
            let dx = p.0 - last.0;
            let dy = p.1 - last.1;
            if dx * dx + dy * dy <= 1e-12 {
                continue;
            }
        }
        pts.push(p);
    }
    if pts.len() >= 2 {
        let dx = pts[0].0 - pts.last().unwrap().0;
        let dy = pts[0].1 - pts.last().unwrap().1;
        if dx * dx + dy * dy <= 1e-12 {
            pts.pop();
        }
    }
    let n = pts.len();
    if n < 3 {
        return;
    }

    // Ensure CCW winding for ear clipping
    if signed_polygon_area(&pts) < 0.0 {
        pts.reverse();
    }

    let base_v = (geom.positions.len() / 2) as u32;
    for &(x, y) in &pts {
        geom.push_vertex(x, y, 0.0, 0.0, rgba);
    }

    let mut avail: Vec<usize> = (0..n).collect();
    let mut guard = 0usize;
    let max_iters = n * n + 8;

    while avail.len() > 3 && guard < max_iters {
        guard += 1;
        let m = avail.len();
        let mut ear_found = false;
        for i in 0..m {
            let i_prev = avail[(i + m - 1) % m];
            let i_curr = avail[i];
            let i_next = avail[(i + 1) % m];
            let a = pts[i_prev];
            let b = pts[i_curr];
            let c = pts[i_next];

            if cross2d(a, b, c) <= 1e-6 {
                continue;
            }
            let mut contains_any = false;
            for &other in &avail {
                if other == i_prev || other == i_curr || other == i_next {
                    continue;
                }
                if point_in_tri(pts[other], a, b, c) {
                    contains_any = true;
                    break;
                }
            }
            if !contains_any {
                geom.push_tri(
                    base_v + i_prev as u32,
                    base_v + i_curr as u32,
                    base_v + i_next as u32,
                );
                avail.remove(i);
                ear_found = true;
                break;
            }
        }
        if !ear_found {
            // Fallback fan for self-intersecting / nearly-degenerate polygons
            for k in 1..(avail.len() - 1) {
                geom.push_tri(
                    base_v + avail[0] as u32,
                    base_v + avail[k] as u32,
                    base_v + avail[k + 1] as u32,
                );
            }
            return;
        }
    }
    if avail.len() == 3 {
        geom.push_tri(
            base_v + avail[0] as u32,
            base_v + avail[1] as u32,
            base_v + avail[2] as u32,
        );
    }
}

fn rounded_rect_contour(w: f32, h: f32, roundness: f32, segments: usize) -> Vec<(f32, f32)> {
    let r = (w.min(h) * 0.5) * roundness.clamp(0.0, 1.0);
    if r <= 1e-4 {
        return vec![(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)];
    }
    let segs = segments.clamp(1, 64);
    let mut pts = Vec::with_capacity(4 * (segs + 1));
    let corners = [
        (w - r, r, -PI * 0.5, 0.0),
        (w - r, h - r, 0.0, PI * 0.5),
        (r, h - r, PI * 0.5, PI),
        (r, r, PI, PI * 1.5),
    ];
    for &(cx, cy, a0, a1) in &corners {
        for s in 0..=segs {
            let ang = a0 + (a1 - a0) * (s as f32 / segs as f32);
            let (sn, cs) = ang.sin_cos();
            pts.push((cx + cs * r, cy + sn * r));
        }
    }
    pts
}

#[pyfunction]
#[pyo3(signature = (
    points,
    point_count,
    width,
    closed,
    joint_mode,
    cap_mode,
    sharp_limit,
    texture_mode,
    gradient_rgba=None,
    gradient_count=0,
    target=None,
    antialiased=false,
))]
#[allow(clippy::too_many_arguments)]
fn build_line_strip<'py>(
    py: Python<'py>,
    points: &Bound<'py, PyAny>,
    point_count: usize,
    width: f32,
    closed: bool,
    joint_mode: i32,
    cap_mode: i32,
    sharp_limit: f32,
    texture_mode: i32,
    gradient_rgba: Option<&Bound<'py, PyAny>>,
    gradient_count: usize,
    target: Option<Py<NativeMeshGeometry>>,
    antialiased: bool,
) -> PyResult<Py<NativeMeshGeometry>> {
    if !(0..=2).contains(&joint_mode) {
        return Err(PyValueError::new_err(format!(
            "invalid joint_mode {joint_mode}; expected 0, 1, or 2"
        )));
    }
    if !(0..=2).contains(&cap_mode) {
        return Err(PyValueError::new_err(format!(
            "invalid cap_mode {cap_mode}; expected 0, 1, or 2"
        )));
    }
    if !(0..=2).contains(&texture_mode) {
        return Err(PyValueError::new_err(format!(
            "invalid texture_mode {texture_mode}; expected 0, 1, or 2"
        )));
    }

    let raw_pts: Vec<(f32, f32)> = if point_count == 0 {
        Vec::new()
    } else {
        with_f32_slice(points, point_count * 2, "points", |s| {
            let mut v = Vec::with_capacity(point_count);
            for i in 0..point_count {
                let x = s[i * 2];
                let y = s[i * 2 + 1];
                if !x.is_finite() || !y.is_finite() {
                    return Err(PyValueError::new_err("line points must be finite"));
                }
                v.push((x, y));
            }
            Ok(v)
        })?
    };

    let grad: Vec<[u8; 4]> = if let Some(g_obj) = gradient_rgba {
        if gradient_count == 0 {
            Vec::new()
        } else {
            with_u8_slice(g_obj, gradient_count * 4, "gradient_rgba", |s| {
                let mut g = Vec::with_capacity(gradient_count);
                for i in 0..gradient_count {
                    g.push([s[i * 4], s[i * 4 + 1], s[i * 4 + 2], s[i * 4 + 3]]);
                }
                Ok(g)
            })?
        }
    } else {
        Vec::new()
    };

    let out_py = match target {
        Some(existing) => existing,
        None => Py::new(py, NativeMeshGeometry::empty())?,
    };
    {
        let mut geom = out_py.bind(py).borrow_mut();
        geom.clear_buffers();
        tessellate_polyline_into(
            &mut geom,
            &raw_pts,
            width,
            closed,
            joint_mode,
            cap_mode,
            sharp_limit,
            texture_mode,
            &grad,
            antialiased,
        );
        geom.finalize_tessellation();
    }
    Ok(out_py)
}

#[pyfunction]
#[pyo3(signature = (
    kind,
    params,
    *,
    points=None,
    point_count=0,
    fill_rgba=None,
    stroke_rgba=None,
    stroke_width=0.0,
    target=None,
))]
#[allow(clippy::too_many_arguments)]
fn build_shape_mesh<'py>(
    py: Python<'py>,
    kind: i32,
    params: (f32, f32, f32, f32, usize),
    points: Option<&Bound<'py, PyAny>>,
    point_count: usize,
    fill_rgba: Option<(u8, u8, u8, u8)>,
    stroke_rgba: Option<(u8, u8, u8, u8)>,
    stroke_width: f32,
    target: Option<Py<NativeMeshGeometry>>,
) -> PyResult<Py<NativeMeshGeometry>> {
    if stroke_width < 0.0 || !stroke_width.is_finite() {
        return Err(PyValueError::new_err("stroke_width must be finite and >= 0"));
    }
    let out_py = match target {
        Some(existing) => existing,
        None => Py::new(py, NativeMeshGeometry::empty())?,
    };

    let fill_col = fill_rgba.map(|(r, g, b, a)| [r, g, b, a]);
    let stroke_col = if stroke_width > 0.0 {
        stroke_rgba.map(|(r, g, b, a)| [r, g, b, a])
    } else {
        None
    };

    let poly_pts: Vec<(f32, f32)> = if kind == 3 {
        let Some(p_obj) = points else {
            return Err(PyValueError::new_err("polygon shape requires points buffer"));
        };
        if point_count < 3 {
            return Err(PyValueError::new_err(
                "polygon shape requires at least 3 points",
            ));
        }
        with_f32_slice(p_obj, point_count * 2, "points", |s| {
            let mut v = Vec::with_capacity(point_count);
            for i in 0..point_count {
                let x = s[i * 2];
                let y = s[i * 2 + 1];
                if !x.is_finite() || !y.is_finite() {
                    return Err(PyValueError::new_err("polygon points must be finite"));
                }
                v.push((x, y));
            }
            Ok(v)
        })?
    } else {
        Vec::new()
    };

    let (p0, p1, p2, p3, segs) = params;
    {
        let mut geom = out_py.bind(py).borrow_mut();
        geom.clear_buffers();

        if fill_col.is_none() && stroke_col.is_none() {
            geom.finalize_tessellation();
            return Ok(out_py);
        }

        match kind {
            // 0: Rect (w, h, roundness, _, segments)
            0 => {
                if p0 > 0.0 && p1 > 0.0 {
                    let contour = rounded_rect_contour(p0, p1, p2, segs.max(1));
                    if let Some(fc) = fill_col {
                        if p2 <= 1e-4 {
                            let v0 = geom.push_vertex(0.0, 0.0, 0.0, 0.0, fc);
                            let v1 = geom.push_vertex(p0, 0.0, 1.0, 0.0, fc);
                            let v2 = geom.push_vertex(p0, p1, 1.0, 1.0, fc);
                            let v3 = geom.push_vertex(0.0, p1, 0.0, 1.0, fc);
                            geom.push_tri(v0, v1, v2);
                            geom.push_tri(v0, v2, v3);
                        } else {
                            let cx = p0 * 0.5;
                            let cy = p1 * 0.5;
                            let center = geom.push_vertex(cx, cy, 0.5, 0.5, fc);
                            let first = geom.push_vertex(contour[0].0, contour[0].1, 0.0, 0.0, fc);
                            let mut prev = first;
                            for &(x, y) in &contour[1..] {
                                let cur = geom.push_vertex(x, y, 0.0, 0.0, fc);
                                geom.push_tri(center, prev, cur);
                                prev = cur;
                            }
                            geom.push_tri(center, prev, first);
                        }
                    }
                    if let Some(sc) = stroke_col {
                        tessellate_polyline_into(
                            &mut geom,
                            &contour,
                            stroke_width,
                            true,
                            0,
                            0,
                            2.0,
                            0,
                            &[sc],
                            false,
                        );
                    }
                }
            }
            // 1: Circle (radius, _, _, _, segments)
            // 2: Ellipse (rx, ry, _, _, segments)
            1 | 2 => {
                let rx = p0;
                let ry = if kind == 1 { p0 } else { p1 };
                if rx > 0.0 && ry > 0.0 {
                    let n = segs.clamp(3, 256);
                    let mut contour = Vec::with_capacity(n);
                    for i in 0..n {
                        let ang = (TAU * i as f32) / n as f32;
                        let (sn, cs) = ang.sin_cos();
                        contour.push((cs * rx, sn * ry));
                    }
                    if let Some(fc) = fill_col {
                        let center = geom.push_vertex(0.0, 0.0, 0.5, 0.5, fc);
                        let first = geom.push_vertex(contour[0].0, contour[0].1, 0.0, 0.0, fc);
                        let mut prev = first;
                        for &(x, y) in &contour[1..] {
                            let cur = geom.push_vertex(x, y, 0.0, 0.0, fc);
                            geom.push_tri(center, prev, cur);
                            prev = cur;
                        }
                        geom.push_tri(center, prev, first);
                    }
                    if let Some(sc) = stroke_col {
                        tessellate_polyline_into(
                            &mut geom,
                            &contour,
                            stroke_width,
                            true,
                            1,
                            0,
                            2.0,
                            0,
                            &[sc],
                            false,
                        );
                    }
                }
            }
            // 3: Polygon (arbitrary simple concave/convex)
            3 => {
                if let Some(fc) = fill_col {
                    ear_clip_polygon_into(&mut geom, &poly_pts, fc);
                }
                if let Some(sc) = stroke_col {
                    tessellate_polyline_into(
                        &mut geom,
                        &poly_pts,
                        stroke_width,
                        true,
                        0,
                        0,
                        2.0,
                        0,
                        &[sc],
                        false,
                    );
                }
            }
            // 4: Ring (inner_r, outer_r, start_deg, end_deg, segments)
            4 => {
                let inner_r = p0.max(0.0);
                let outer_r = p1;
                let span_deg = p3 - p2;
                if outer_r > 0.0 && outer_r >= inner_r && span_deg.abs() > 1e-5 {
                    let n = segs.clamp(3, 256);
                    let a0 = p2 * PI / 180.0;
                    let a1 = p3 * PI / 180.0;
                    let full_circle = (span_deg.abs() - 360.0).abs() <= 1e-3 || span_deg.abs() >= 360.0;

                    if let Some(fc) = fill_col
                        && outer_r > inner_r
                    {
                        let mut prev_in = 0u32;
                        let mut prev_out = 0u32;
                        for i in 0..=n {
                            let ang = a0 + (a1 - a0) * (i as f32 / n as f32);
                            let (sn, cs) = ang.sin_cos();
                            let vi = geom.push_vertex(cs * inner_r, sn * inner_r, 0.0, 0.0, fc);
                            let vo = geom.push_vertex(cs * outer_r, sn * outer_r, 0.0, 1.0, fc);
                            if i > 0 {
                                geom.push_tri(prev_in, vo, prev_out);
                                geom.push_tri(prev_in, vi, vo);
                            }
                            prev_in = vi;
                            prev_out = vo;
                        }
                    }

                    if let Some(sc) = stroke_col {
                        if full_circle {
                            let mut outer_loop = Vec::with_capacity(n);
                            let mut inner_loop = Vec::with_capacity(n);
                            for i in 0..n {
                                let ang = a0 + (TAU * i as f32) / n as f32;
                                let (sn, cs) = ang.sin_cos();
                                outer_loop.push((cs * outer_r, sn * outer_r));
                                if inner_r > 1e-4 {
                                    inner_loop.push((cs * inner_r, sn * inner_r));
                                }
                            }
                            tessellate_polyline_into(
                                &mut geom,
                                &outer_loop,
                                stroke_width,
                                true,
                                1,
                                0,
                                2.0,
                                0,
                                &[sc],
                                false,
                            );
                            if !inner_loop.is_empty() {
                                tessellate_polyline_into(
                                    &mut geom,
                                    &inner_loop,
                                    stroke_width,
                                    true,
                                    1,
                                    0,
                                    2.0,
                                    0,
                                    &[sc],
                                    false,
                                );
                            }
                        } else {
                            let mut contour = Vec::with_capacity((n + 1) * 2);
                            for i in 0..=n {
                                let ang = a0 + (a1 - a0) * (i as f32 / n as f32);
                                let (sn, cs) = ang.sin_cos();
                                contour.push((cs * outer_r, sn * outer_r));
                            }
                            if inner_r > 1e-4 {
                                for i in (0..=n).rev() {
                                    let ang = a0 + (a1 - a0) * (i as f32 / n as f32);
                                    let (sn, cs) = ang.sin_cos();
                                    contour.push((cs * inner_r, sn * inner_r));
                                }
                            } else {
                                contour.push((0.0, 0.0));
                            }
                            tessellate_polyline_into(
                                &mut geom,
                                &contour,
                                stroke_width,
                                true,
                                0,
                                0,
                                2.0,
                                0,
                                &[sc],
                                false,
                            );
                        }
                    }
                }
            }
            // 5: Line (x0, y0, x1, y1, _)
            5 => {
                let col = stroke_col.or(fill_col);
                let w = if stroke_width > 0.0 {
                    stroke_width
                } else {
                    1.0
                };
                if let Some(c) = col {
                    tessellate_polyline_into(
                        &mut geom,
                        &[(p0, p1), (p2, p3)],
                        w,
                        false,
                        0,
                        0,
                        2.0,
                        0,
                        &[c],
                        false,
                    );
                }
            }
            _ => {
                return Err(PyValueError::new_err(format!("unknown shape kind {kind}")));
            }
        }
        geom.finalize_tessellation();
    }
    Ok(out_py)
}

// ---------------------------------------------------------------------------
// Native GL Dispatch & Submission
// ---------------------------------------------------------------------------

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
        gl_draw_arrays: fn_opt!(
            parse_fn_ptr(dict, "gl_draw_arrays", true)?,
            unsafe extern "C" fn(c_uint, c_int, c_int)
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
        gl_triangle_strip: parse_u32(dict, "gl_triangle_strip")?,
        gl_unsigned_int: parse_u32(dict, "gl_unsigned_int")?,
    };
    MESH_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        st.has_rlgl = d.is_complete();
        st.rlgl = d;
    });
    Ok(())
}

#[pyfunction]
fn set_sampler_loc(sampler_uniform_loc: i32) {
    MESH_STATE.with(|cell| {
        cell.borrow_mut().rlgl.sampler_uniform_loc = sampler_uniform_loc;
    });
}

#[pyfunction]
fn clear_rlgl() {
    MESH_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        st.rlgl = RlglDispatch::default();
        st.has_rlgl = false;
    });
}

#[pyfunction]
fn has_rlgl() -> i32 {
    MESH_STATE.with(|cell| i32::from(cell.borrow().has_rlgl))
}

#[pyfunction]
fn mesh_init(max_vertices: i32, max_indices: i32) -> PyResult<()> {
    MESH_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        if max_vertices <= 0 || max_indices <= 0 {
            return Err(PyRuntimeError::new_err(format!(
                "mesh_init failed code={PLYUNIT_ERR_INVALID_ARG}"
            )));
        }
        if !st.has_rlgl {
            return Err(PyRuntimeError::new_err(format!(
                "mesh_init failed code={PLYUNIT_ERR_NO_DISPATCH} (bind set_rlgl first; GL context required)"
            )));
        }
        if st.ready {
            shutdown_locked(&mut st);
        }
        alloc_gpu_buffers(&mut st, max_vertices as usize, max_indices as usize);
        Ok(())
    })
}

#[pyfunction]
fn mesh_resize(max_vertices: i32, max_indices: i32) -> PyResult<()> {
    mesh_init(max_vertices, max_indices)
}

#[pyfunction]
fn mesh_capacity() -> (usize, usize) {
    MESH_STATE.with(|cell| {
        let st = cell.borrow();
        (st.max_vertices, st.max_indices)
    })
}

#[pyfunction]
fn mesh_shutdown() {
    MESH_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        shutdown_locked(&mut st);
    });
}

#[pyfunction]
fn mesh_is_ready() -> i32 {
    MESH_STATE.with(|cell| i32::from(cell.borrow().ready))
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn mesh_submit(
    geometry: &NativeMeshGeometry,
    px: f32,
    py: f32,
    ox: f32,
    oy: f32,
    scale_x: f32,
    scale_y: f32,
    rot_deg: f32,
    r: u8,
    g: u8,
    b: u8,
    a: u8,
    tex_id: i32,
) -> PyResult<i32> {
    if tex_id < 0 {
        return Err(PyValueError::new_err("tex_id must be >= 0"));
    }
    let n_verts = geometry.positions.len() / 2;
    let n_indices = geometry.indices.len();
    if n_verts == 0 || (n_indices == 0 && n_verts < 3) || (!geometry.indices.is_empty() && n_indices < 3) {
        return Ok(PLYUNIT_OK);
    }

    MESH_STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        if !st.ready {
            return Err(PyRuntimeError::new_err(format!(
                "mesh_submit failed code={PLYUNIT_ERR_NOT_INIT}"
            )));
        }
        if !st.has_rlgl {
            return Err(PyRuntimeError::new_err(format!(
                "mesh_submit failed code={PLYUNIT_ERR_NO_DISPATCH}"
            )));
        }
        if n_verts > st.max_vertices || n_indices > st.max_indices {
            return Err(PyRuntimeError::new_err(format!(
                "mesh_submit failed code={PLYUNIT_ERR_CAPACITY} (verts={n_verts}/{}, indices={n_indices}/{})",
                st.max_vertices, st.max_indices
            )));
        }

        let (sin_r, cos_r) = if rot_deg != 0.0 {
            (rot_deg * PI / 180.0).sin_cos()
        } else {
            (0.0, 1.0)
        };

        let tr = u32::from(r);
        let tg = u32::from(g);
        let tb = u32::from(b);
        let ta = u32::from(a);

        {
            let MeshState {
                verts_xyz, colors, ..
            } = &mut *st;
            for i in 0..n_verts {
                let lx = (geometry.positions[i * 2] - ox) * scale_x;
                let ly = (geometry.positions[i * 2 + 1] - oy) * scale_y;
                let (wx, wy) = if rot_deg == 0.0 {
                    (lx + px, ly + py)
                } else {
                    (lx * cos_r - ly * sin_r + px, lx * sin_r + ly * cos_r + py)
                };
                verts_xyz[i * 3] = wx;
                verts_xyz[i * 3 + 1] = wy;
                verts_xyz[i * 3 + 2] = 0.0;

                let cbase = i * 4;
                colors[cbase] = ((u32::from(geometry.colors[cbase]) * tr + 127) / 255) as u8;
                colors[cbase + 1] =
                    ((u32::from(geometry.colors[cbase + 1]) * tg + 127) / 255) as u8;
                colors[cbase + 2] =
                    ((u32::from(geometry.colors[cbase + 2]) * tb + 127) / 255) as u8;
                colors[cbase + 3] =
                    ((u32::from(geometry.colors[cbase + 3]) * ta + 127) / 255) as u8;
            }
        }

        let d = st.rlgl;
        let gl_mode = if geometry.primitive == PRIM_TRIANGLE_STRIP {
            d.gl_triangle_strip
        } else {
            d.gl_triangles
        };

        unsafe {
            d.rl_update_vertex_buffer.unwrap()(
                st.vbo_pos,
                st.verts_xyz.as_ptr() as *const c_void,
                (n_verts * 3 * 4) as c_int,
                0,
            );
            d.rl_update_vertex_buffer.unwrap()(
                st.vbo_uv,
                geometry.uvs.as_ptr() as *const c_void,
                (n_verts * 2 * 4) as c_int,
                0,
            );
            d.rl_update_vertex_buffer.unwrap()(
                st.vbo_col,
                st.colors.as_ptr() as *const c_void,
                (n_verts * 4) as c_int,
                0,
            );
            if n_indices > 0 {
                d.rl_update_vertex_buffer.unwrap()(
                    st.ebo,
                    geometry.indices.as_ptr() as *const c_void,
                    (n_indices * 4) as c_int,
                    0,
                );
            }

            d.gl_bind_vertex_array.unwrap()(st.vao);
            d.gl_active_texture.unwrap()(d.gl_texture0);
            d.gl_bind_texture.unwrap()(d.gl_texture_2d, tex_id as c_uint);
            if let Some(u1i) = d.gl_uniform1i
                && d.sampler_uniform_loc >= 0
            {
                u1i(d.sampler_uniform_loc, 0);
            }

            if n_indices > 0 {
                d.gl_bind_buffer.unwrap()(d.gl_element_array_buffer, st.ebo);
                d.gl_draw_elements.unwrap()(
                    gl_mode,
                    n_indices as c_int,
                    d.gl_unsigned_int,
                    std::ptr::null(),
                );
            } else {
                d.gl_draw_arrays.unwrap()(gl_mode, 0, n_verts as c_int);
            }

            d.gl_bind_vertex_array.unwrap()(0);
            d.gl_bind_texture.unwrap()(d.gl_texture_2d, 0);
        }

        Ok(PLYUNIT_OK)
    })
}

#[pyfunction]
fn version() -> &'static str {
    "1.0.0-mesh"
}

pub fn init_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeMeshGeometry>()?;
    m.add_function(wrap_pyfunction!(build_line_strip, m)?)?;
    m.add_function(wrap_pyfunction!(build_shape_mesh, m)?)?;
    m.add_function(wrap_pyfunction!(set_rlgl, m)?)?;
    m.add_function(wrap_pyfunction!(set_sampler_loc, m)?)?;
    m.add_function(wrap_pyfunction!(clear_rlgl, m)?)?;
    m.add_function(wrap_pyfunction!(has_rlgl, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_init, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_resize, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_capacity, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_shutdown, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_is_ready, m)?)?;
    m.add_function(wrap_pyfunction!(mesh_submit, m)?)?;
    m.add_function(wrap_pyfunction!(version, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn compute_bounds_handles_empty_single_and_multiple_points() {
        assert_eq!(compute_bounds(&[]), None);
        assert_eq!(compute_bounds(&[1.0]), None);
        assert_eq!(compute_bounds(&[3.0, -4.0]), Some((3.0, -4.0, 3.0, -4.0)));
        assert_eq!(
            compute_bounds(&[-2.0, 5.0, 10.0, -3.0, 4.0, 8.0]),
            Some((-2.0, -3.0, 10.0, 8.0))
        );
    }

    #[test]
    fn empty_geometry_starts_with_zero_counts() {
        let geom = NativeMeshGeometry::empty();
        assert_eq!(geom.primitive, PRIM_TRIANGLES);
        assert!(geom.positions.is_empty());
        assert!(geom.uvs.is_empty());
        assert!(geom.colors.is_empty());
        assert!(geom.indices.is_empty());
        assert_eq!(geom.bounds, None);
    }
}
