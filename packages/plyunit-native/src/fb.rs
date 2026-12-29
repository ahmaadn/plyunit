//! `plyunit._native.fb` — Native-owned FrameBuffer SoA, pass filtering,
//! topological/depth sorting, gather staging, and consecutive texture runs.
//!
//! No Python `list[int]` of sprite indices is ever allocated in hot paths:
//! `filtered_indices` and `ordered_indices` live inside `NativeFrameBuffer`.

use std::cmp::Ordering;

use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;

use crate::buffer::{
    DType, NativeArrayView, NativeBuffer, with_f32_slice, with_i32_slice,
};

const F_POS: usize = 0;
const F_SIZE: usize = 1;
const F_ORIGIN: usize = 2;
const F_ROT: usize = 3;
const F_RGBA: usize = 4;
const F_UV: usize = 5;
const F_TEX: usize = 6;
const F_SORT: usize = 7;
const F_LAYER: usize = 8;
const F_STATE: usize = 9;
const F_PASS: usize = 10;
const F_SUBMIT: usize = 11;
const F_DEPTH: usize = 12;
const F_SCREEN: usize = 13;
const F_G_POS: usize = 14;
const F_G_SIZE: usize = 15;
const F_G_ORIGIN: usize = 16;
const F_G_ROT: usize = 17;
const F_G_RGBA: usize = 18;
const F_G_UV: usize = 19;
const F_G_TEX: usize = 20;
const F_G_RUN_STARTS: usize = 21;
const F_G_RUN_COUNTS: usize = 22;
const F_G_RUN_TEX: usize = 23;

#[inline]
fn f32_cmp(a: f32, b: f32) -> Ordering {
    a.total_cmp(&b)
}

#[pyclass(unsendable)]
pub struct NativeFrameBuffer {
    pub(crate) capacity: usize,
    pub(crate) count: usize,
    pub(crate) buffer_exports: usize,

    pub(crate) pos_xy: Vec<f32>,
    pub(crate) size_wh: Vec<f32>,
    pub(crate) origin_xy: Vec<f32>,
    pub(crate) rotation_deg: Vec<f32>,
    pub(crate) rgba: Vec<u8>,
    pub(crate) uv_rect: Vec<f32>,
    pub(crate) tex_id: Vec<i32>,
    pub(crate) sort_key: Vec<f32>,
    pub(crate) layer: Vec<i32>,
    pub(crate) state_id: Vec<i32>,
    pub(crate) pass_hash: Vec<i32>,
    pub(crate) submit_index: Vec<i32>,
    pub(crate) depth_sorted: Vec<u8>,
    pub(crate) screen_space: Vec<u8>,

    // Preallocated gather scratch buffers for UBR submit.
    pub(crate) g_pos: Vec<f32>,
    pub(crate) g_size: Vec<f32>,
    pub(crate) g_origin: Vec<f32>,
    pub(crate) g_rot: Vec<f32>,
    pub(crate) g_rgba: Vec<u8>,
    pub(crate) g_uv: Vec<f32>,
    pub(crate) g_tex: Vec<i32>,
    pub(crate) g_run_starts: Vec<i32>,
    pub(crate) g_run_counts: Vec<i32>,
    pub(crate) g_run_tex: Vec<u32>,

    // Internal pass/dispatch index buffers (zero Python list allocations).
    filtered_indices: Vec<i32>,
    ordered_indices: Vec<i32>,
    opaque_scratch: Vec<i32>,
    depth_scratch: Vec<i32>,
    flush_order: Vec<i32>,
}

fn resolve_fb_view(
    owner: &Py<PyAny>,
    py: Python<'_>,
    field_id: usize,
) -> (*const u8, usize, usize, usize, DType) {
    let Ok(fb_ref) = owner.bind(py).cast::<NativeFrameBuffer>() else {
        return (std::ptr::null(), 0, 1, 1, DType::U8);
    };
    let fb = fb_ref.borrow();
    let cap = fb.capacity;
    match field_id {
        F_POS => (fb.pos_xy.as_ptr() as *const u8, cap, 2, 2, DType::F32),
        F_SIZE => (fb.size_wh.as_ptr() as *const u8, cap, 2, 2, DType::F32),
        F_ORIGIN => (fb.origin_xy.as_ptr() as *const u8, cap, 2, 2, DType::F32),
        F_ROT => (fb.rotation_deg.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        F_RGBA => (fb.rgba.as_ptr(), cap, 4, 2, DType::U8),
        F_UV => (fb.uv_rect.as_ptr() as *const u8, cap, 4, 2, DType::F32),
        F_TEX => (fb.tex_id.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        F_SORT => (fb.sort_key.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        F_LAYER => (fb.layer.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        F_STATE => (fb.state_id.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        F_PASS => (fb.pass_hash.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        F_SUBMIT => (fb.submit_index.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        F_DEPTH => (fb.depth_sorted.as_ptr(), cap, 1, 1, DType::Bool),
        F_SCREEN => (fb.screen_space.as_ptr(), cap, 1, 1, DType::Bool),
        F_G_POS => (fb.g_pos.as_ptr() as *const u8, cap, 2, 2, DType::F32),
        F_G_SIZE => (fb.g_size.as_ptr() as *const u8, cap, 2, 2, DType::F32),
        F_G_ORIGIN => (fb.g_origin.as_ptr() as *const u8, cap, 2, 2, DType::F32),
        F_G_ROT => (fb.g_rot.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        F_G_RGBA => (fb.g_rgba.as_ptr(), cap, 4, 2, DType::U8),
        F_G_UV => (fb.g_uv.as_ptr() as *const u8, cap, 4, 2, DType::F32),
        F_G_TEX => (fb.g_tex.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        F_G_RUN_STARTS => (fb.g_run_starts.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        F_G_RUN_COUNTS => (fb.g_run_counts.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        F_G_RUN_TEX => (fb.g_run_tex.as_ptr() as *const u8, cap, 1, 1, DType::U32),
        _ => (std::ptr::null(), 0, 1, 1, DType::U8),
    }
}

fn fb_export_delta(owner: &Py<PyAny>, py: Python<'_>, delta: isize) {
    if let Ok(fb_ref) = owner.bind(py).cast::<NativeFrameBuffer>() {
        let mut fb = fb_ref.borrow_mut();
        if delta > 0 {
            fb.buffer_exports += delta as usize;
        } else {
            fb.buffer_exports = fb.buffer_exports.saturating_sub((-delta) as usize);
        }
    }
}

fn make_view(slf: Py<NativeFrameBuffer>, field_id: usize) -> NativeArrayView {
    NativeArrayView::new(slf.into_any(), field_id, resolve_fb_view, fb_export_delta)
}

impl NativeFrameBuffer {
    fn prepare_flush_from_slice(&mut self, indices: &[i32]) -> (bool, usize, usize) {
        let n_idx = indices.len();
        if n_idx == 0 {
            return (false, 0, 0);
        }

        // Zero-copy hot path: full opaque buffer in submit order, single texture.
        if n_idx == self.count
            && indices[0] == 0
            && indices[n_idx - 1] == (n_idx as i32) - 1
            && (n_idx <= 2 || indices[1] == 1)
        {
            let first_tex = self.tex_id[0];
            let mut fast_ok = true;
            for i in 0..n_idx {
                if self.depth_sorted[i] != 0 || self.tex_id[i] != first_tex {
                    fast_ok = false;
                    break;
                }
            }
            if fast_ok {
                self.g_run_starts[0] = 0;
                self.g_run_counts[0] = n_idx as i32;
                self.g_run_tex[0] = first_tex as u32;
                return (true, n_idx, 1);
            }
        }

        self.opaque_scratch.clear();
        self.depth_scratch.clear();
        for &idx in indices {
            if self.depth_sorted[idx as usize] != 0 {
                self.depth_scratch.push(idx);
            } else {
                self.opaque_scratch.push(idx);
            }
        }

        self.flush_order.clear();
        if !self.opaque_scratch.is_empty() {
            let tex_id = &self.tex_id;
            self.opaque_scratch
                .sort_by_key(|&idx| tex_id[idx as usize]);
            self.flush_order.extend_from_slice(&self.opaque_scratch);
        }
        if !self.depth_scratch.is_empty() {
            let sort_key = &self.sort_key;
            self.depth_scratch
                .sort_by(|&a, &b| f32_cmp(sort_key[a as usize], sort_key[b as usize]));
            self.flush_order.extend_from_slice(&self.depth_scratch);
        }

        let n = self.flush_order.len();
        for dst in 0..n {
            let src = self.flush_order[dst] as usize;
            self.g_pos[dst * 2] = self.pos_xy[src * 2];
            self.g_pos[dst * 2 + 1] = self.pos_xy[src * 2 + 1];
            self.g_size[dst * 2] = self.size_wh[src * 2];
            self.g_size[dst * 2 + 1] = self.size_wh[src * 2 + 1];
            self.g_origin[dst * 2] = self.origin_xy[src * 2];
            self.g_origin[dst * 2 + 1] = self.origin_xy[src * 2 + 1];
            self.g_rot[dst] = self.rotation_deg[src];
            self.g_rgba[dst * 4] = self.rgba[src * 4];
            self.g_rgba[dst * 4 + 1] = self.rgba[src * 4 + 1];
            self.g_rgba[dst * 4 + 2] = self.rgba[src * 4 + 2];
            self.g_rgba[dst * 4 + 3] = self.rgba[src * 4 + 3];
            self.g_uv[dst * 4] = self.uv_rect[src * 4];
            self.g_uv[dst * 4 + 1] = self.uv_rect[src * 4 + 1];
            self.g_uv[dst * 4 + 2] = self.uv_rect[src * 4 + 2];
            self.g_uv[dst * 4 + 3] = self.uv_rect[src * 4 + 3];
            self.g_tex[dst] = self.tex_id[src];
        }

        let mut n_runs = 0usize;
        if n > 0 {
            let mut run_start = 0usize;
            let mut run_tex = self.g_tex[0];
            for i in 1..n {
                let t = self.g_tex[i];
                if t != run_tex {
                    self.g_run_starts[n_runs] = run_start as i32;
                    self.g_run_counts[n_runs] = (i - run_start) as i32;
                    self.g_run_tex[n_runs] = run_tex as u32;
                    n_runs += 1;
                    run_start = i;
                    run_tex = t;
                }
            }
            self.g_run_starts[n_runs] = run_start as i32;
            self.g_run_counts[n_runs] = (n - run_start) as i32;
            self.g_run_tex[n_runs] = run_tex as u32;
            n_runs += 1;
        }

        (false, n, n_runs)
    }
}

#[pymethods]
impl NativeFrameBuffer {
    #[new]
    fn new(capacity: usize) -> PyResult<Self> {
        if capacity == 0 {
            return Err(PyValueError::new_err("capacity must be > 0"));
        }
        Ok(Self {
            capacity,
            count: 0,
            buffer_exports: 0,
            pos_xy: vec![0.0; capacity * 2],
            size_wh: vec![0.0; capacity * 2],
            origin_xy: vec![0.0; capacity * 2],
            rotation_deg: vec![0.0; capacity],
            rgba: vec![0; capacity * 4],
            uv_rect: vec![0.0; capacity * 4],
            tex_id: vec![0; capacity],
            sort_key: vec![0.0; capacity],
            layer: vec![0; capacity],
            state_id: vec![0; capacity],
            pass_hash: vec![0; capacity],
            submit_index: vec![0; capacity],
            depth_sorted: vec![0; capacity],
            screen_space: vec![0; capacity],
            g_pos: vec![0.0; capacity * 2],
            g_size: vec![0.0; capacity * 2],
            g_origin: vec![0.0; capacity * 2],
            g_rot: vec![0.0; capacity],
            g_rgba: vec![0; capacity * 4],
            g_uv: vec![0.0; capacity * 4],
            g_tex: vec![0; capacity],
            g_run_starts: vec![0; capacity],
            g_run_counts: vec![0; capacity],
            g_run_tex: vec![0; capacity],
            filtered_indices: Vec::with_capacity(capacity),
            ordered_indices: Vec::with_capacity(capacity),
            opaque_scratch: Vec::with_capacity(capacity),
            depth_scratch: Vec::with_capacity(capacity),
            flush_order: Vec::with_capacity(capacity),
        })
    }

    #[getter]
    fn capacity(&self) -> usize {
        self.capacity
    }

    #[getter]
    fn count(&self) -> usize {
        self.count
    }

    #[setter]
    fn set_count(&mut self, value: usize) -> PyResult<()> {
        if value > self.capacity {
            return Err(PyValueError::new_err(format!(
                "count {value} exceeds capacity {}",
                self.capacity
            )));
        }
        self.count = value;
        Ok(())
    }

    fn reset(&mut self) {
        self.count = 0;
    }

    fn remaining(&self) -> usize {
        self.capacity - self.count
    }

    fn append(
        &mut self,
        px: f32,
        py: f32,
        sw: f32,
        sh: f32,
        ox: f32,
        oy: f32,
        rot: f32,
        r: u8,
        g: u8,
        b: u8,
        a: u8,
        u0: f32,
        v0: f32,
        u1: f32,
        v1: f32,
        tex_id: i32,
        sort_key: f32,
        layer: i32,
        state_id: i32,
        pass_hash: i32,
        submit_index: i32,
        depth_sorted: bool,
        screen_space: bool,
    ) -> PyResult<usize> {
        let i = self.count;
        if i >= self.capacity {
            return Err(PyIndexError::new_err("NativeFrameBuffer full"));
        }
        self.pos_xy[i * 2] = px;
        self.pos_xy[i * 2 + 1] = py;
        self.size_wh[i * 2] = sw;
        self.size_wh[i * 2 + 1] = sh;
        self.origin_xy[i * 2] = ox;
        self.origin_xy[i * 2 + 1] = oy;
        self.rotation_deg[i] = rot;
        self.rgba[i * 4] = r;
        self.rgba[i * 4 + 1] = g;
        self.rgba[i * 4 + 2] = b;
        self.rgba[i * 4 + 3] = a;
        self.uv_rect[i * 4] = u0;
        self.uv_rect[i * 4 + 1] = v0;
        self.uv_rect[i * 4 + 2] = u1;
        self.uv_rect[i * 4 + 3] = v1;
        self.tex_id[i] = tex_id;
        self.sort_key[i] = sort_key;
        self.layer[i] = layer;
        self.state_id[i] = state_id;
        self.pass_hash[i] = pass_hash;
        self.submit_index[i] = submit_index;
        self.depth_sorted[i] = u8::from(depth_sorted);
        self.screen_space[i] = u8::from(screen_space);
        self.count = i + 1;
        Ok(i)
    }

    fn append_batch(
        &mut self,
        pos_xy: &Bound<'_, PyAny>,
        pos_offset: usize,
        n_write: usize,
        size_wh_buf: Option<&Bound<'_, PyAny>>,
        size_w: f32,
        size_h: f32,
        ox: f32,
        oy: f32,
        rot: f32,
        r: u8,
        g: u8,
        b: u8,
        a: u8,
        u0: f32,
        v0: f32,
        u1: f32,
        v1: f32,
        tex_id: i32,
        sort_key: f32,
        layer: i32,
        state_id: i32,
        pass_hash: i32,
        submit_index_start: i32,
        depth_sorted: bool,
        screen_space: bool,
    ) -> PyResult<usize> {
        if n_write == 0 {
            return Ok(0);
        }
        let avail = self.capacity - self.count;
        let n = n_write.min(avail);
        if n == 0 {
            return Ok(0);
        }
        let min_pos_elems = (pos_offset + n) * 2;
        let i0 = self.count;
        let depth_u8 = u8::from(depth_sorted);
        let screen_u8 = u8::from(screen_space);

        with_f32_slice(pos_xy, min_pos_elems, "pos_xy", |pos_f| {
            let write_common = |fb: &mut NativeFrameBuffer, sw_slice: Option<&[f32]>| {
                for k in 0..n {
                    let dst = i0 + k;
                    let src = (pos_offset + k) * 2;
                    fb.pos_xy[dst * 2] = pos_f[src];
                    fb.pos_xy[dst * 2 + 1] = pos_f[src + 1];
                    if let Some(sw) = sw_slice {
                        fb.size_wh[dst * 2] = sw[src];
                        fb.size_wh[dst * 2 + 1] = sw[src + 1];
                    } else {
                        fb.size_wh[dst * 2] = size_w;
                        fb.size_wh[dst * 2 + 1] = size_h;
                    }
                    fb.origin_xy[dst * 2] = ox;
                    fb.origin_xy[dst * 2 + 1] = oy;
                    fb.rotation_deg[dst] = rot;
                    fb.rgba[dst * 4] = r;
                    fb.rgba[dst * 4 + 1] = g;
                    fb.rgba[dst * 4 + 2] = b;
                    fb.rgba[dst * 4 + 3] = a;
                    fb.uv_rect[dst * 4] = u0;
                    fb.uv_rect[dst * 4 + 1] = v0;
                    fb.uv_rect[dst * 4 + 2] = u1;
                    fb.uv_rect[dst * 4 + 3] = v1;
                    fb.tex_id[dst] = tex_id;
                    fb.sort_key[dst] = sort_key;
                    fb.layer[dst] = layer;
                    fb.state_id[dst] = state_id;
                    fb.pass_hash[dst] = pass_hash;
                    fb.submit_index[dst] = submit_index_start + k as i32;
                    fb.depth_sorted[dst] = depth_u8;
                    fb.screen_space[dst] = screen_u8;
                }
                fb.count = i0 + n;
            };
            if let Some(sw_obj) = size_wh_buf {
                with_f32_slice(sw_obj, min_pos_elems, "size_wh", |sw_f| {
                    write_common(self, Some(sw_f));
                    Ok(n)
                })
            } else {
                write_common(self, None);
                Ok(n)
            }
        })
    }

    fn append_shaped_text(
        &mut self,
        offsets_xy: &Bound<'_, PyAny>,
        sizes_wh: &Bound<'_, PyAny>,
        uv_rects: &Bound<'_, PyAny>,
        src_offset: usize,
        n_write: usize,
        px: f32,
        py: f32,
        ox: f32,
        oy: f32,
        rot: f32,
        r: u8,
        g: u8,
        b: u8,
        a: u8,
        tex_id: i32,
        sort_key: f32,
        layer: i32,
        state_id: i32,
        pass_hash: i32,
        submit_index_start: i32,
        depth_sorted: bool,
        screen_space: bool,
    ) -> PyResult<usize> {
        if n_write == 0 {
            return Ok(0);
        }
        let n = n_write.min(self.capacity - self.count);
        if n == 0 {
            return Ok(0);
        }
        let min_xy = (src_offset + n) * 2;
        let min_uv = (src_offset + n) * 4;
        let i0 = self.count;
        let depth_u8 = u8::from(depth_sorted);
        let screen_u8 = u8::from(screen_space);
        let (sin_r, cos_r) = if rot != 0.0 {
            (rot * std::f32::consts::PI / 180.0).sin_cos()
        } else {
            (0.0, 1.0)
        };

        with_f32_slice(offsets_xy, min_xy, "offsets_xy", |offs| {
            with_f32_slice(sizes_wh, min_xy, "sizes_wh", |sizes| {
                with_f32_slice(uv_rects, min_uv, "uv_rects", |uvs| {
                    for k in 0..n {
                        let dst = i0 + k;
                        let s2 = (src_offset + k) * 2;
                        let s4 = (src_offset + k) * 4;
                        let lx = offs[s2] - ox;
                        let ly = offs[s2 + 1] - oy;
                        let (wx, wy) = if rot == 0.0 {
                            (lx + px, ly + py)
                        } else {
                            (lx * cos_r - ly * sin_r + px, lx * sin_r + ly * cos_r + py)
                        };
                        self.pos_xy[dst * 2] = wx;
                        self.pos_xy[dst * 2 + 1] = wy;
                        self.size_wh[dst * 2] = sizes[s2];
                        self.size_wh[dst * 2 + 1] = sizes[s2 + 1];
                        self.origin_xy[dst * 2] = 0.0;
                        self.origin_xy[dst * 2 + 1] = 0.0;
                        self.rotation_deg[dst] = rot;
                        self.rgba[dst * 4] = r;
                        self.rgba[dst * 4 + 1] = g;
                        self.rgba[dst * 4 + 2] = b;
                        self.rgba[dst * 4 + 3] = a;
                        self.uv_rect[dst * 4] = uvs[s4];
                        self.uv_rect[dst * 4 + 1] = uvs[s4 + 1];
                        self.uv_rect[dst * 4 + 2] = uvs[s4 + 2];
                        self.uv_rect[dst * 4 + 3] = uvs[s4 + 3];
                        self.tex_id[dst] = tex_id;
                        self.sort_key[dst] = sort_key;
                        self.layer[dst] = layer;
                        self.state_id[dst] = state_id;
                        self.pass_hash[dst] = pass_hash;
                        self.submit_index[dst] = submit_index_start + k as i32;
                        self.depth_sorted[dst] = depth_u8;
                        self.screen_space[dst] = screen_u8;
                    }
                    self.count = i0 + n;
                    Ok(n)
                })
            })
        })
    }

    #[allow(clippy::too_many_arguments)]
    fn append_nine_patch(
        &mut self,
        px: f32,
        py: f32,
        dest_w: f32,
        dest_h: f32,
        ox: f32,
        oy: f32,
        rot: f32,
        u0: f32,
        v0: f32,
        u1: f32,
        v1: f32,
        tex_w: f32,
        tex_h: f32,
        left_px: f32,
        top_px: f32,
        right_px: f32,
        bottom_px: f32,
        layout_code: u8,
        r: u8,
        g: u8,
        b: u8,
        a: u8,
        tex_id: i32,
        sort_key: f32,
        layer: i32,
        state_id: i32,
        pass_hash: i32,
        submit_index_start: i32,
        depth_sorted: bool,
        screen_space: bool,
    ) -> PyResult<usize> {
        if layout_code > 2 {
            return Err(PyValueError::new_err(format!(
                "invalid nine-patch layout_code {layout_code}; expected 0, 1, or 2"
            )));
        }
        if dest_w <= 0.0 || dest_h <= 0.0 || tex_w <= 0.0 || tex_h <= 0.0 {
            return Ok(0);
        }

        let src_w_px = (u1 - u0).abs() * tex_w;
        let src_h_px = (v1 - v0).abs() * tex_h;

        let l_raw = left_px.max(0.0);
        let r_raw = right_px.max(0.0);
        let t_raw = top_px.max(0.0);
        let b_raw = bottom_px.max(0.0);

        let (sl, sr) = if l_raw + r_raw > src_w_px && (l_raw + r_raw) > 0.0 {
            let scale = src_w_px / (l_raw + r_raw);
            (l_raw * scale, r_raw * scale)
        } else {
            (l_raw, r_raw)
        };
        let (st, sb) = if t_raw + b_raw > src_h_px && (t_raw + b_raw) > 0.0 {
            let scale = src_h_px / (t_raw + b_raw);
            (t_raw * scale, b_raw * scale)
        } else {
            (t_raw, b_raw)
        };

        let (dl, dr) = if sl + sr > dest_w && (sl + sr) > 0.0 {
            let scale = dest_w / (sl + sr);
            (sl * scale, sr * scale)
        } else {
            (sl, sr)
        };
        let (dt, db) = if st + sb > dest_h && (st + sb) > 0.0 {
            let scale = dest_h / (st + sb);
            (st * scale, sb * scale)
        } else {
            (st, sb)
        };

        let dc_w = (dest_w - dl - dr).max(0.0);
        let dc_h = (dest_h - dt - db).max(0.0);

        let u_sign = if u1 >= u0 { 1.0 } else { -1.0 };
        let v_sign = if v1 >= v0 { 1.0 } else { -1.0 };
        let du_l = (sl / tex_w) * u_sign;
        let du_r = (sr / tex_w) * u_sign;
        let dv_t = (st / tex_h) * v_sign;
        let dv_b = (sb / tex_h) * v_sign;

        let mut x_cuts = [0.0f32; 4];
        let mut y_cuts = [0.0f32; 4];
        let mut u_cuts = [0.0f32; 4];
        let mut v_cuts = [0.0f32; 4];
        let (cols, rows) = match layout_code {
            0 => {
                x_cuts = [0.0, dl, dl + dc_w, dest_w];
                y_cuts = [0.0, dt, dt + dc_h, dest_h];
                u_cuts = [u0, u0 + du_l, u1 - du_r, u1];
                v_cuts = [v0, v0 + dv_t, v1 - dv_b, v1];
                (3usize, 3usize)
            }
            1 => {
                x_cuts[0] = 0.0;
                x_cuts[1] = dest_w;
                y_cuts = [0.0, dt, dt + dc_h, dest_h];
                u_cuts[0] = u0;
                u_cuts[1] = u1;
                v_cuts = [v0, v0 + dv_t, v1 - dv_b, v1];
                (1usize, 3usize)
            }
            _ => {
                x_cuts = [0.0, dl, dl + dc_w, dest_w];
                y_cuts[0] = 0.0;
                y_cuts[1] = dest_h;
                u_cuts = [u0, u0 + du_l, u1 - du_r, u1];
                v_cuts[0] = v0;
                v_cuts[1] = v1;
                (3usize, 1usize)
            }
        };

        let mut slices = [(0.0f32, 0.0f32, 0.0f32, 0.0f32, 0.0f32, 0.0f32, 0.0f32, 0.0f32); 9];
        let mut n_slices = 0usize;
        for ry in 0..rows {
            let y_off = y_cuts[ry];
            let sh = y_cuts[ry + 1] - y_off;
            if sh <= 1e-6 {
                continue;
            }
            let sv0 = v_cuts[ry];
            let sv1 = v_cuts[ry + 1];
            for cx in 0..cols {
                let x_off = x_cuts[cx];
                let sw = x_cuts[cx + 1] - x_off;
                if sw <= 1e-6 {
                    continue;
                }
                slices[n_slices] = (x_off, y_off, sw, sh, u_cuts[cx], sv0, u_cuts[cx + 1], sv1);
                n_slices += 1;
            }
        }

        if n_slices == 0 {
            return Ok(0);
        }
        if self.capacity - self.count < n_slices {
            return Err(PyIndexError::new_err("NativeFrameBuffer full"));
        }

        let (sin_r, cos_r) = if rot != 0.0 {
            (rot * std::f32::consts::PI / 180.0).sin_cos()
        } else {
            (0.0, 1.0)
        };
        let depth_u8 = u8::from(depth_sorted);
        let screen_u8 = u8::from(screen_space);
        let i0 = self.count;

        for (k, &(x_off, y_off, sw, sh, su0, sv0, su1, sv1)) in
            slices.iter().take(n_slices).enumerate()
        {
            let dst = i0 + k;
            let lx = x_off - ox;
            let ly = y_off - oy;
            let (wx, wy) = if rot == 0.0 {
                (lx + px, ly + py)
            } else {
                (lx * cos_r - ly * sin_r + px, lx * sin_r + ly * cos_r + py)
            };
            self.pos_xy[dst * 2] = wx;
            self.pos_xy[dst * 2 + 1] = wy;
            self.size_wh[dst * 2] = sw;
            self.size_wh[dst * 2 + 1] = sh;
            self.origin_xy[dst * 2] = 0.0;
            self.origin_xy[dst * 2 + 1] = 0.0;
            self.rotation_deg[dst] = rot;
            self.rgba[dst * 4] = r;
            self.rgba[dst * 4 + 1] = g;
            self.rgba[dst * 4 + 2] = b;
            self.rgba[dst * 4 + 3] = a;
            self.uv_rect[dst * 4] = su0;
            self.uv_rect[dst * 4 + 1] = sv0;
            self.uv_rect[dst * 4 + 2] = su1;
            self.uv_rect[dst * 4 + 3] = sv1;
            self.tex_id[dst] = tex_id;
            self.sort_key[dst] = sort_key;
            self.layer[dst] = layer;
            self.state_id[dst] = state_id;
            self.pass_hash[dst] = pass_hash;
            self.submit_index[dst] = submit_index_start + k as i32;
            self.depth_sorted[dst] = depth_u8;
            self.screen_space[dst] = screen_u8;
        }
        self.count = i0 + n_slices;
        Ok(n_slices)
    }

    #[pyo3(signature = (pass_hashes=None, min_layer=None, max_layer=None))]
    fn filter_pass(
        &mut self,
        pass_hashes: Option<Vec<i32>>,
        min_layer: Option<i32>,
        max_layer: Option<i32>,
    ) -> usize {
        self.filtered_indices.clear();
        let n = self.count;
        for i in 0..n {
            if let Some(ref hashes) = pass_hashes
                && !hashes.contains(&self.pass_hash[i])
            {
                continue;
            }
            let l = self.layer[i];
            if let Some(mn) = min_layer
                && l < mn
            {
                continue;
            }
            if let Some(mx) = max_layer
                && l > mx
            {
                continue;
            }
            self.filtered_indices.push(i as i32);
        }
        self.filtered_indices.len()
    }

    fn plan_fast_dispatch(&mut self) -> Vec<(i32, usize, usize)> {
        let n = self.filtered_indices.len();
        if n == 0 {
            self.ordered_indices.clear();
            return Vec::new();
        }
        self.ordered_indices.clear();
        self.ordered_indices.extend_from_slice(&self.filtered_indices);

        let layer = &self.layer;
        let sort_key = &self.sort_key;
        let state_id = &self.state_id;
        let submit_idx = &self.submit_index;
        self.ordered_indices.sort_by(|&a, &b| {
            let ai = a as usize;
            let bi = b as usize;
            layer[ai]
                .cmp(&layer[bi])
                .then_with(|| f32_cmp(sort_key[ai], sort_key[bi]))
                .then_with(|| state_id[ai].cmp(&state_id[bi]))
                .then_with(|| submit_idx[ai].cmp(&submit_idx[bi]))
        });

        let mut groups = Vec::new();
        let mut start = 0usize;
        let mut cur_layer = self.layer[self.ordered_indices[0] as usize];
        let mut cur_state = self.state_id[self.ordered_indices[0] as usize];
        for i in 1..n {
            let idx = self.ordered_indices[i] as usize;
            let l = self.layer[idx];
            let s = self.state_id[idx];
            if l != cur_layer || s != cur_state {
                groups.push((cur_state, start, i));
                start = i;
                cur_layer = l;
                cur_state = s;
            }
        }
        groups.push((cur_state, start, n));
        groups
    }

    fn merged_sprite_records(&self) -> Vec<(i32, f32, i32, i32, usize)> {
        let mut out = Vec::with_capacity(self.filtered_indices.len());
        for &idx in &self.filtered_indices {
            let i = idx as usize;
            out.push((
                self.layer[i],
                self.sort_key[i],
                self.state_id[i],
                self.submit_index[i],
                i,
            ));
        }
        out
    }

    fn prepare_flush_ordered_range(
        &mut self,
        start: usize,
        end: usize,
    ) -> PyResult<(bool, usize, usize)> {
        if start > end || end > self.ordered_indices.len() {
            return Err(PyValueError::new_err("ordered range out of bounds"));
        }
        let slice = std::mem::take(&mut self.ordered_indices);
        let res = self.prepare_flush_from_slice(&slice[start..end]);
        self.ordered_indices = slice;
        Ok(res)
    }

    fn prepare_flush_all(&mut self) -> (bool, usize, usize) {
        let n = self.count;
        if n == 0 {
            return (false, 0, 0);
        }
        let mut tmp = std::mem::take(&mut self.filtered_indices);
        tmp.clear();
        for i in 0..n {
            tmp.push(i as i32);
        }
        let res = self.prepare_flush_from_slice(&tmp);
        self.filtered_indices = tmp;
        res
    }

    fn prepare_flush_indices(
        &mut self,
        indices_buf: &Bound<'_, PyAny>,
        count: usize,
    ) -> PyResult<(bool, usize, usize)> {
        if count == 0 {
            return Ok((false, 0, 0));
        }
        with_i32_slice(indices_buf, count, "indices", |idxs| {
            for &idx in &idxs[..count] {
                if idx < 0 || (idx as usize) >= self.capacity {
                    return Err(PyIndexError::new_err(format!(
                        "sprite index {idx} out of bounds [0, {})",
                        self.capacity
                    )));
                }
            }
            Ok(self.prepare_flush_from_slice(&idxs[..count]))
        })
    }

    // Read-only SoA column views
    #[getter]
    fn pos_xy(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_POS) }
    #[getter]
    fn size_wh(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_SIZE) }
    #[getter]
    fn origin_xy(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_ORIGIN) }
    #[getter]
    fn rotation_deg(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_ROT) }
    #[getter]
    fn rgba(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_RGBA) }
    #[getter]
    fn uv_rect(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_UV) }
    #[getter]
    fn tex_id(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_TEX) }
    #[getter]
    fn sort_key(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_SORT) }
    #[getter]
    fn layer(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_LAYER) }
    #[getter]
    fn state_id(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_STATE) }
    #[getter]
    fn pass_hash(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_PASS) }
    #[getter]
    fn submit_index(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_SUBMIT) }
    #[getter]
    fn depth_sorted(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_DEPTH) }
    #[getter]
    fn screen_space(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_SCREEN) }

    // Preallocated gather scratch views
    #[getter]
    fn g_pos(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_POS) }
    #[getter]
    fn g_size(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_SIZE) }
    #[getter]
    fn g_origin(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_ORIGIN) }
    #[getter]
    fn g_rot(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_ROT) }
    #[getter]
    fn g_rgba(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_RGBA) }
    #[getter]
    fn g_uv(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_UV) }
    #[getter]
    fn g_tex(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_TEX) }
    #[getter]
    fn g_run_starts(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_RUN_STARTS) }
    #[getter]
    fn g_run_counts(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_RUN_COUNTS) }
    #[getter]
    fn g_run_tex(slf: Py<Self>) -> NativeArrayView { make_view(slf, F_G_RUN_TEX) }
}

fn runs_from_i32_slice(tex: &[i32]) -> NativeBuffer {
    let count = tex.len();
    if count == 0 {
        return NativeBuffer::from_i32_2d(Vec::new(), 0, 3);
    }
    let mut out = Vec::with_capacity(3 * 16);
    let mut start = 0usize;
    let mut cur = tex[0];
    for i in 1..count {
        if tex[i] != cur {
            out.push(start as i32);
            out.push((i - start) as i32);
            out.push(cur);
            start = i;
            cur = tex[i];
        }
    }
    out.push(start as i32);
    out.push((count - start) as i32);
    out.push(cur);
    let rows = out.len() / 3;
    NativeBuffer::from_i32_2d(out, rows, 3)
}

#[pyfunction]
fn runs_from_ordered(tex_id: &Bound<'_, PyAny>, count: usize) -> PyResult<NativeBuffer> {
    if count == 0 {
        return Ok(NativeBuffer::from_i32_2d(Vec::new(), 0, 3));
    }
    with_i32_slice(tex_id, count, "tex_id", |tex| {
        Ok(runs_from_i32_slice(&tex[..count]))
    })
}

#[pyfunction]
fn build_runs(
    tex_id: &Bound<'_, PyAny>,
    count: usize,
) -> PyResult<(NativeBuffer, NativeBuffer)> {
    if count == 0 {
        return Ok((
            NativeBuffer::from_i32_vec(Vec::new()),
            NativeBuffer::from_i32_2d(Vec::new(), 0, 3),
        ));
    }
    with_i32_slice(tex_id, count, "tex_id", |tex| {
        let mut order: Vec<i32> = (0..count as i32).collect();
        order.sort_by_key(|&i| tex[i as usize]);
        let ordered_tex: Vec<i32> = order.iter().map(|&i| tex[i as usize]).collect();
        let runs = runs_from_i32_slice(&ordered_tex);
        Ok((NativeBuffer::from_i32_vec(order), runs))
    })
}

#[pyfunction]
fn build_depth_runs(
    tex_id: &Bound<'_, PyAny>,
    sort_key: &Bound<'_, PyAny>,
    count: usize,
) -> PyResult<(NativeBuffer, NativeBuffer)> {
    if count == 0 {
        return Ok((
            NativeBuffer::from_i32_vec(Vec::new()),
            NativeBuffer::from_i32_2d(Vec::new(), 0, 3),
        ));
    }
    with_i32_slice(tex_id, count, "tex_id", |tex| {
        with_f32_slice(sort_key, count, "sort_key", |sk| {
            let mut order: Vec<i32> = (0..count as i32).collect();
            order.sort_by(|&a, &b| f32_cmp(sk[a as usize], sk[b as usize]));
            let ordered_tex: Vec<i32> = order.iter().map(|&i| tex[i as usize]).collect();
            let runs = runs_from_i32_slice(&ordered_tex);
            Ok((NativeBuffer::from_i32_vec(order), runs))
        })
    })
}

#[pyfunction]
fn version() -> &'static str {
    "1.0.0-fb"
}

pub fn init_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeFrameBuffer>()?;
    m.add_function(wrap_pyfunction!(runs_from_ordered, m)?)?;
    m.add_function(wrap_pyfunction!(build_runs, m)?)?;
    m.add_function(wrap_pyfunction!(build_depth_runs, m)?)?;
    m.add_function(wrap_pyfunction!(version, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn f32_cmp_orders_regular_and_special_values_deterministically() {
        assert_eq!(f32_cmp(1.0, 2.0), Ordering::Less);
        assert_eq!(f32_cmp(2.0, 1.0), Ordering::Greater);
        assert_eq!(f32_cmp(3.5, 3.5), Ordering::Equal);
        assert_eq!(f32_cmp(-0.0, 0.0), Ordering::Less);
        assert_eq!(f32_cmp(f32::INFINITY, f32::NAN), Ordering::Less);
        assert_eq!(f32_cmp(f32::NAN, f32::NAN), Ordering::Equal);
    }
}
