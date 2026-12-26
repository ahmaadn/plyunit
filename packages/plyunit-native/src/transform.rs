//! `plyunit._native.transform` — Native Rust SoA storage for hierarchical 2D transforms.
//!
//! Native-owned SoA for hierarchical 2D transforms with `parent < child`
//! topological invariant, swap-with-last `unbind`, `sync()` returning a
//! `NativeBuffer("i32", (k,))` (no Python list allocation), and 20 read-only
//! `NativeArrayView` columns implementing the buffer protocol.

use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};

use pyo3::exceptions::{PyBufferError, PyIndexError, PyValueError};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::PyList;

use crate::buffer::{DType, NativeArrayView, NativeBuffer};

const SLOT_NONE: i32 = -1;
const DEFAULT_INITIAL_CAP: usize = 64;
const DEG_TO_RAD: f64 = std::f64::consts::PI / 180.0;

const KIND_LOCAL: i32 = 0;
const KIND_WORLD: i32 = 1;
const KIND_PREV_WORLD: i32 = 2;

const VIEW_LOCAL_X: usize = 0;
const VIEW_LOCAL_Y: usize = 1;
const VIEW_LOCAL_ROT: usize = 2;
const VIEW_LOCAL_SX: usize = 3;
const VIEW_LOCAL_SY: usize = 4;
const VIEW_WORLD_X: usize = 5;
const VIEW_WORLD_Y: usize = 6;
const VIEW_WORLD_ROT: usize = 7;
const VIEW_WORLD_SX: usize = 8;
const VIEW_WORLD_SY: usize = 9;
const VIEW_PREV_WORLD_X: usize = 10;
const VIEW_PREV_WORLD_Y: usize = 11;
const VIEW_PREV_WORLD_ROT: usize = 12;
const VIEW_PREV_WORLD_SX: usize = 13;
const VIEW_PREV_WORLD_SY: usize = 14;
const VIEW_PARENT: usize = 15;
const VIEW_FIRST_CHILD: usize = 16;
const VIEW_NEXT_SIBLING: usize = 17;
const VIEW_DIRTY: usize = 18;
const VIEW_FRESH: usize = 19;

static NEXT_STORE_ID: AtomicU64 = AtomicU64::new(1);

struct SlotSnapshot {
    node: Option<Py<PyAny>>,
    ts: Option<Py<PyAny>>,
    slot_id: u32,
    lx: f64,
    ly: f64,
    lr: f64,
    lsx: f64,
    lsy: f64,
    wx: f64,
    wy: f64,
    wr: f64,
    wsx: f64,
    wsy: f64,
    pwx: f64,
    pwy: f64,
    pwr: f64,
    pwsx: f64,
    pwsy: f64,
    fresh: u8,
}

#[pyclass(unsendable)]
pub struct NativeTransformStore {
    store_id: u64,
    next_slot_id: u32,
    capacity: usize,
    count: usize,
    buffer_exports: usize,
    suppress_topo: bool,
    nodes: Py<PyList>,
    slot_ids: Vec<u32>,
    id_to_slot: HashMap<u32, usize>,

    local_x: Vec<f64>,
    local_y: Vec<f64>,
    local_rot: Vec<f64>,
    local_sx: Vec<f64>,
    local_sy: Vec<f64>,

    world_x: Vec<f64>,
    world_y: Vec<f64>,
    world_rot: Vec<f64>,
    world_sx: Vec<f64>,
    world_sy: Vec<f64>,

    prev_world_x: Vec<f64>,
    prev_world_y: Vec<f64>,
    prev_world_rot: Vec<f64>,
    prev_world_sx: Vec<f64>,
    prev_world_sy: Vec<f64>,

    parent: Vec<i32>,
    first_child: Vec<i32>,
    next_sibling: Vec<i32>,

    dirty: Vec<u8>,
    fresh: Vec<u8>,
    recomputed: Vec<u8>,
    scratch_stack: Vec<i32>,
}

fn resolve_tx_view(
    owner: &Py<PyAny>,
    py: Python<'_>,
    field_id: usize,
) -> (*const u8, usize, usize, usize, DType) {
    let Ok(s_ref) = owner.bind(py).cast::<NativeTransformStore>() else {
        return (std::ptr::null(), 0, 1, 1, DType::U8);
    };
    let s = s_ref.borrow();
    let cap = s.capacity;
    match field_id {
        VIEW_LOCAL_X => (s.local_x.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_LOCAL_Y => (s.local_y.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_LOCAL_ROT => (s.local_rot.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_LOCAL_SX => (s.local_sx.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_LOCAL_SY => (s.local_sy.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_WORLD_X => (s.world_x.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_WORLD_Y => (s.world_y.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_WORLD_ROT => (s.world_rot.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_WORLD_SX => (s.world_sx.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_WORLD_SY => (s.world_sy.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_PREV_WORLD_X => (s.prev_world_x.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_PREV_WORLD_Y => (s.prev_world_y.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_PREV_WORLD_ROT => (s.prev_world_rot.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_PREV_WORLD_SX => (s.prev_world_sx.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_PREV_WORLD_SY => (s.prev_world_sy.as_ptr() as *const u8, cap, 1, 1, DType::F64),
        VIEW_PARENT => (s.parent.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        VIEW_FIRST_CHILD => (s.first_child.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        VIEW_NEXT_SIBLING => (s.next_sibling.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        VIEW_DIRTY => (s.dirty.as_ptr(), cap, 1, 1, DType::Bool),
        VIEW_FRESH => (s.fresh.as_ptr(), cap, 1, 1, DType::Bool),
        _ => (std::ptr::null(), 0, 1, 1, DType::U8),
    }
}

fn tx_export_delta(owner: &Py<PyAny>, py: Python<'_>, delta: isize) {
    if let Ok(s_ref) = owner.bind(py).cast::<NativeTransformStore>() {
        let mut s = s_ref.borrow_mut();
        if delta > 0 {
            s.buffer_exports += delta as usize;
        } else {
            s.buffer_exports = s.buffer_exports.saturating_sub((-delta) as usize);
        }
    }
}

fn make_view(slf: Py<NativeTransformStore>, field_id: usize) -> NativeArrayView {
    NativeArrayView::new(slf.into_any(), field_id, resolve_tx_view, tx_export_delta)
}

fn extract_pair(obj: &Bound<'_, PyAny>) -> PyResult<(f64, f64)> {
    Ok((
        obj.get_item(0)?.extract::<f64>()?,
        obj.get_item(1)?.extract::<f64>()?,
    ))
}

fn extract_transform2d(py: Python<'_>, t2d: &Bound<'_, PyAny>) -> PyResult<(f64, f64, f64, f64, f64)> {
    let pos = t2d.getattr(intern!(py, "position"))?;
    let (x, y) = extract_pair(&pos)?;
    let rot = t2d.getattr(intern!(py, "rotation"))?.extract::<f64>()?;
    let scale = t2d.getattr(intern!(py, "scale"))?;
    let (sx, sy) = extract_pair(&scale)?;
    Ok((x, y, rot, sx, sy))
}

fn write_transform2d(
    py: Python<'_>,
    t2d: &Bound<'_, PyAny>,
    x: f64,
    y: f64,
    rot: f64,
    sx: f64,
    sy: f64,
) -> PyResult<()> {
    t2d.setattr(intern!(py, "position"), (x, y))?;
    t2d.setattr(intern!(py, "rotation"), rot)?;
    t2d.setattr(intern!(py, "scale"), (sx, sy))?;
    Ok(())
}

impl NativeTransformStore {
    fn check_valid_index(&self, idx: isize) -> PyResult<Option<usize>> {
        if idx < 0 {
            return Ok(None);
        }
        let u = idx as usize;
        if u >= self.capacity {
            return Err(PyIndexError::new_err(format!(
                "TransformStore slot index {idx} out of range [0, {})",
                self.capacity
            )));
        }
        Ok(Some(u))
    }

    fn check_required_index(&self, idx: isize) -> PyResult<usize> {
        if idx < 0 || (idx as usize) >= self.capacity {
            return Err(PyIndexError::new_err(format!(
                "TransformStore slot index {idx} out of range [0, {})",
                self.capacity
            )));
        }
        Ok(idx as usize)
    }

    fn grow(&mut self, py: Python<'_>) -> PyResult<()> {
        if self.buffer_exports > 0 {
            return Err(PyBufferError::new_err(
                "Cannot resize TransformStore while buffer views are exported",
            ));
        }
        let new_cap = self.capacity * 2;
        self.local_x.resize(new_cap, 0.0);
        self.local_y.resize(new_cap, 0.0);
        self.local_rot.resize(new_cap, 0.0);
        self.local_sx.resize(new_cap, 1.0);
        self.local_sy.resize(new_cap, 1.0);
        self.world_x.resize(new_cap, 0.0);
        self.world_y.resize(new_cap, 0.0);
        self.world_rot.resize(new_cap, 0.0);
        self.world_sx.resize(new_cap, 1.0);
        self.world_sy.resize(new_cap, 1.0);
        self.prev_world_x.resize(new_cap, 0.0);
        self.prev_world_y.resize(new_cap, 0.0);
        self.prev_world_rot.resize(new_cap, 0.0);
        self.prev_world_sx.resize(new_cap, 1.0);
        self.prev_world_sy.resize(new_cap, 1.0);
        self.parent.resize(new_cap, SLOT_NONE);
        self.first_child.resize(new_cap, SLOT_NONE);
        self.next_sibling.resize(new_cap, SLOT_NONE);
        self.dirty.resize(new_cap, 1);
        self.fresh.resize(new_cap, 0);
        self.recomputed.resize(new_cap, 0);
        self.slot_ids.resize(new_cap, 0);
        let nodes = self.nodes.bind(py);
        let none = py.None();
        for _ in nodes.len()..new_cap {
            nodes.append(none.bind(py))?;
        }
        self.capacity = new_cap;
        Ok(())
    }

    fn link_child(&mut self, parent_idx: i32, child_idx: i32) {
        let pu = parent_idx as usize;
        let cu = child_idx as usize;
        self.parent[cu] = parent_idx;
        self.next_sibling[cu] = self.first_child[pu];
        self.first_child[pu] = child_idx;
    }

    fn unlink_child(&mut self, parent_idx: i32, child_idx: i32) {
        let mut prev = SLOT_NONE;
        let mut cur = self.first_child[parent_idx as usize];
        while cur != SLOT_NONE {
            let nxt = self.next_sibling[cur as usize];
            if cur == child_idx {
                if prev == SLOT_NONE {
                    self.first_child[parent_idx as usize] = nxt;
                } else {
                    self.next_sibling[prev as usize] = nxt;
                }
                self.next_sibling[child_idx as usize] = SLOT_NONE;
                self.parent[child_idx as usize] = SLOT_NONE;
                return;
            }
            prev = cur;
            cur = nxt;
        }
    }

    fn clear_slot(&mut self, py: Python<'_>, index: usize) -> PyResult<()> {
        self.nodes.bind(py).set_item(index, py.None())?;
        self.local_x[index] = 0.0;
        self.local_y[index] = 0.0;
        self.local_rot[index] = 0.0;
        self.local_sx[index] = 1.0;
        self.local_sy[index] = 1.0;
        self.world_x[index] = 0.0;
        self.world_y[index] = 0.0;
        self.world_rot[index] = 0.0;
        self.world_sx[index] = 1.0;
        self.world_sy[index] = 1.0;
        self.prev_world_x[index] = 0.0;
        self.prev_world_y[index] = 0.0;
        self.prev_world_rot[index] = 0.0;
        self.prev_world_sx[index] = 1.0;
        self.prev_world_sy[index] = 1.0;
        self.parent[index] = SLOT_NONE;
        self.first_child[index] = SLOT_NONE;
        self.next_sibling[index] = SLOT_NONE;
        self.dirty[index] = 0;
        self.fresh[index] = 0;
        let old_id = self.slot_ids[index];
        if old_id != 0 {
            if self.id_to_slot.get(&old_id).copied() == Some(index) {
                self.id_to_slot.remove(&old_id);
            }
            self.slot_ids[index] = 0;
        }
        Ok(())
    }

    fn relocate_slot(&mut self, py: Python<'_>, src: usize, dst: usize) -> PyResult<()> {
        if src == dst {
            return Ok(());
        }
        self.local_x[dst] = self.local_x[src];
        self.local_y[dst] = self.local_y[src];
        self.local_rot[dst] = self.local_rot[src];
        self.local_sx[dst] = self.local_sx[src];
        self.local_sy[dst] = self.local_sy[src];
        self.world_x[dst] = self.world_x[src];
        self.world_y[dst] = self.world_y[src];
        self.world_rot[dst] = self.world_rot[src];
        self.world_sx[dst] = self.world_sx[src];
        self.world_sy[dst] = self.world_sy[src];
        self.prev_world_x[dst] = self.prev_world_x[src];
        self.prev_world_y[dst] = self.prev_world_y[src];
        self.prev_world_rot[dst] = self.prev_world_rot[src];
        self.prev_world_sx[dst] = self.prev_world_sx[src];
        self.prev_world_sy[dst] = self.prev_world_sy[src];
        self.parent[dst] = self.parent[src];
        self.first_child[dst] = self.first_child[src];
        self.next_sibling[dst] = self.next_sibling[src];
        self.dirty[dst] = self.dirty[src];
        self.fresh[dst] = self.fresh[src];
        let moved_id = self.slot_ids[src];
        self.slot_ids[dst] = moved_id;
        self.slot_ids[src] = 0;
        if moved_id != 0 {
            self.id_to_slot.insert(moved_id, dst);
        }

        let nodes = self.nodes.bind(py);
        let node = nodes.get_item(src)?;
        nodes.set_item(dst, &node)?;
        nodes.set_item(src, py.None())?;

        if !node.is_none() {
            let dst_i32 = dst as i32;
            node.setattr(intern!(py, "_transform_index"), dst_i32)?;
            let ts = node.getattr(intern!(py, "transform"))?;
            ts.setattr(intern!(py, "_store_index"), dst_i32)?;
        }

        let dst32 = dst as i32;
        let src32 = src as i32;
        let mut child = self.first_child[dst];
        while child != SLOT_NONE {
            self.parent[child as usize] = dst32;
            child = self.next_sibling[child as usize];
        }

        let parent = self.parent[dst];
        if parent != SLOT_NONE {
            let pu = parent as usize;
            if self.first_child[pu] == src32 {
                self.first_child[pu] = dst32;
            } else {
                let mut cur = self.first_child[pu];
                while cur != SLOT_NONE && self.next_sibling[cur as usize] != src32 {
                    cur = self.next_sibling[cur as usize];
                }
                if cur != SLOT_NONE {
                    self.next_sibling[cur as usize] = dst32;
                }
            }
        }
        Ok(())
    }

    fn mark_dirty_subtree_impl(&mut self, root_idx: usize) {
        if root_idx >= self.count {
            return;
        }
        self.scratch_stack.clear();
        self.scratch_stack.push(root_idx as i32);
        while let Some(cur) = self.scratch_stack.pop() {
            let cu = cur as usize;
            self.dirty[cu] = 1;
            let mut child = self.first_child[cu];
            while child != SLOT_NONE {
                self.scratch_stack.push(child);
                child = self.next_sibling[child as usize];
            }
        }
    }

    fn sync_slot_to_ts(&self, py: Python<'_>, idx: usize, ts: &Bound<'_, PyAny>) -> PyResult<()> {
        let local_obj = ts
            .getattr(intern!(py, "_local"))
            .or_else(|_| ts.getattr(intern!(py, "local")))?;
        write_transform2d(
            py,
            &local_obj,
            self.local_x[idx],
            self.local_y[idx],
            self.local_rot[idx],
            self.local_sx[idx],
            self.local_sy[idx],
        )?;
        let world_obj = ts
            .getattr(intern!(py, "_world"))
            .or_else(|_| ts.getattr(intern!(py, "world")))?;
        write_transform2d(
            py,
            &world_obj,
            self.world_x[idx],
            self.world_y[idx],
            self.world_rot[idx],
            self.world_sx[idx],
            self.world_sy[idx],
        )?;
        let prev_obj = ts
            .getattr(intern!(py, "_previous_world"))
            .or_else(|_| ts.getattr(intern!(py, "previous_world")))?;
        write_transform2d(
            py,
            &prev_obj,
            self.prev_world_x[idx],
            self.prev_world_y[idx],
            self.prev_world_rot[idx],
            self.prev_world_sx[idx],
            self.prev_world_sy[idx],
        )?;
        let dirty_bool = self.dirty[idx] != 0;
        if ts.setattr(intern!(py, "_dirty"), dirty_bool).is_err() {
            ts.setattr(intern!(py, "dirty"), dirty_bool)?;
        }
        Ok(())
    }

    fn collect_subtree(&self, root_idx: i32) -> Vec<i32> {
        let mut order = Vec::with_capacity(16);
        let mut stack = Vec::with_capacity(16);
        let mut kids = Vec::new();
        stack.push(root_idx);
        while let Some(cur) = stack.pop() {
            order.push(cur);
            kids.clear();
            let mut child = self.first_child[cur as usize];
            while child != SLOT_NONE {
                kids.push(child);
                child = self.next_sibling[child as usize];
            }
            for &k in kids.iter().rev() {
                stack.push(k);
            }
        }
        order
    }

    fn unbind_internal(
        &mut self,
        py: Python<'_>,
        py_store: &Bound<'_, PyAny>,
        node: &Bound<'_, PyAny>,
        sync_back_to_ts: bool,
    ) -> PyResult<()> {
        let index = node.getattr(intern!(py, "_transform_index"))?.extract::<isize>()?;
        if index < 0 {
            return Ok(());
        }
        let cur_store = node.getattr(intern!(py, "_transform_store"))?;
        if !cur_store.is(py_store) {
            return Ok(());
        }
        let idx = index as usize;
        if idx >= self.count {
            return Err(PyIndexError::new_err(format!(
                "unbind slot {idx} >= count {}",
                self.count
            )));
        }
        let idx32 = idx as i32;
        let parent_idx = self.parent[idx];
        if parent_idx != SLOT_NONE {
            self.unlink_child(parent_idx, idx32);
        }
        let mut child = self.first_child[idx];
        while child != SLOT_NONE {
            let nxt = self.next_sibling[child as usize];
            self.parent[child as usize] = SLOT_NONE;
            self.next_sibling[child as usize] = SLOT_NONE;
            child = nxt;
        }
        self.first_child[idx] = SLOT_NONE;

        let ts = node.getattr(intern!(py, "transform"))?;
        if sync_back_to_ts {
            self.sync_slot_to_ts(py, idx, &ts)?;
        }
        ts.setattr(intern!(py, "_store"), py.None())?;
        ts.setattr(intern!(py, "_store_index"), -1i32)?;
        node.setattr(intern!(py, "_transform_index"), -1i32)?;
        node.setattr(intern!(py, "_transform_store"), py.None())?;

        self.nodes.bind(py).set_item(idx, py.None())?;
        self.parent[idx] = SLOT_NONE;
        self.next_sibling[idx] = SLOT_NONE;
        let removed_id = self.slot_ids[idx];
        if removed_id != 0 {
            self.id_to_slot.remove(&removed_id);
            self.slot_ids[idx] = 0;
        }

        let last = self.count - 1;
        self.count -= 1;
        if idx != last {
            self.relocate_slot(py, last, idx)?;
            self.clear_slot(py, last)?;
            if !self.nodes.bind(py).get_item(idx)?.is_none() {
                self.ensure_topo(py, py_store, idx32)?;
            }
        } else {
            self.clear_slot(py, last)?;
        }
        Ok(())
    }

    fn link_to_bound_parent(
        &mut self,
        py: Python<'_>,
        py_store: &Bound<'_, PyAny>,
        node: &Bound<'_, PyAny>,
        index: i32,
    ) -> PyResult<()> {
        let parent = node.getattr(intern!(py, "parent"))?;
        if parent.is_none() {
            return Ok(());
        }
        let p_store = parent.getattr(intern!(py, "_transform_store"))?;
        if !p_store.is(py_store) {
            return Ok(());
        }
        let pidx = parent.getattr(intern!(py, "_transform_index"))?.extract::<isize>()?;
        if pidx >= 0 {
            self.link_child(pidx as i32, index);
            if (pidx as i32) >= index {
                self.ensure_topo(py, py_store, index)?;
            }
        }
        Ok(())
    }

    fn reassign_subtree_high(
        &mut self,
        py: Python<'_>,
        py_store: &Bound<'_, PyAny>,
        root_idx: i32,
    ) -> PyResult<()> {
        let order = self.collect_subtree(root_idx);
        if order.is_empty() {
            return Ok(());
        }
        let mut snaps = Vec::with_capacity(order.len());
        let mut any_node = false;
        let nodes_ref = self.nodes.bind(py);
        for &slot in &order {
            let i = slot as usize;
            let n_obj = nodes_ref.get_item(i)?;
            let (node, ts) = if !n_obj.is_none() {
                any_node = true;
                let ts_obj = n_obj.getattr(intern!(py, "transform"))?;
                (Some(n_obj.unbind()), Some(ts_obj.unbind()))
            } else {
                (None, None)
            };
            snaps.push(SlotSnapshot {
                node,
                ts,
                slot_id: self.slot_ids[i],
                lx: self.local_x[i],
                ly: self.local_y[i],
                lr: self.local_rot[i],
                lsx: self.local_sx[i],
                lsy: self.local_sy[i],
                wx: self.world_x[i],
                wy: self.world_y[i],
                wr: self.world_rot[i],
                wsx: self.world_sx[i],
                wsy: self.world_sy[i],
                pwx: self.prev_world_x[i],
                pwy: self.prev_world_y[i],
                pwr: self.prev_world_rot[i],
                pwsx: self.prev_world_sx[i],
                pwsy: self.prev_world_sy[i],
                fresh: self.fresh[i],
            });
        }
        if !any_node {
            return Ok(());
        }

        for snap in snaps.iter().rev() {
            if let Some(ref node) = snap.node {
                self.unbind_internal(py, py_store, node.bind(py), false)?;
            }
        }
        for snap in &snaps {
            let (Some(node_py), Some(ts_py)) = (&snap.node, &snap.ts) else {
                continue;
            };
            if self.count >= self.capacity {
                self.grow(py)?;
            }
            let idx = self.count;
            self.count += 1;

            self.local_x[idx] = snap.lx;
            self.local_y[idx] = snap.ly;
            self.local_rot[idx] = snap.lr;
            self.local_sx[idx] = snap.lsx;
            self.local_sy[idx] = snap.lsy;
            self.world_x[idx] = snap.wx;
            self.world_y[idx] = snap.wy;
            self.world_rot[idx] = snap.wr;
            self.world_sx[idx] = snap.wsx;
            self.world_sy[idx] = snap.wsy;
            self.prev_world_x[idx] = snap.pwx;
            self.prev_world_y[idx] = snap.pwy;
            self.prev_world_rot[idx] = snap.pwr;
            self.prev_world_sx[idx] = snap.pwsx;
            self.prev_world_sy[idx] = snap.pwsy;
            self.dirty[idx] = 1;
            self.fresh[idx] = snap.fresh;
            self.first_child[idx] = SLOT_NONE;
            self.next_sibling[idx] = SLOT_NONE;
            self.parent[idx] = SLOT_NONE;
            self.slot_ids[idx] = snap.slot_id;
            if snap.slot_id != 0 {
                self.id_to_slot.insert(snap.slot_id, idx);
            }

            let node = node_py.bind(py);
            let ts = ts_py.bind(py);
            self.nodes.bind(py).set_item(idx, node)?;
            let idx32 = idx as i32;
            node.setattr(intern!(py, "_transform_index"), idx32)?;
            node.setattr(intern!(py, "_transform_store"), py_store)?;
            ts.setattr(intern!(py, "_store"), py_store)?;
            ts.setattr(intern!(py, "_store_index"), idx32)?;
            self.link_to_bound_parent(py, py_store, node, idx32)?;
        }
        Ok(())
    }

    fn ensure_topo(
        &mut self,
        py: Python<'_>,
        py_store: &Bound<'_, PyAny>,
        node_idx: i32,
    ) -> PyResult<()> {
        if self.suppress_topo {
            return Ok(());
        }
        let parent_idx = self.parent[node_idx as usize];
        if parent_idx == SLOT_NONE || parent_idx < node_idx {
            return Ok(());
        }
        self.reassign_subtree_high(py, py_store, node_idx)
    }

    fn resolve_kind(&self, kind: i32) -> PyResult<(&[f64], &[f64], &[f64], &[f64], &[f64])> {
        match kind {
            KIND_LOCAL => Ok((&self.local_x, &self.local_y, &self.local_rot, &self.local_sx, &self.local_sy)),
            KIND_WORLD => Ok((&self.world_x, &self.world_y, &self.world_rot, &self.world_sx, &self.world_sy)),
            KIND_PREV_WORLD => Ok((&self.prev_world_x, &self.prev_world_y, &self.prev_world_rot, &self.prev_world_sx, &self.prev_world_sy)),
            _ => Err(PyValueError::new_err(format!("invalid transform kind: {kind}"))),
        }
    }

    fn resolve_kind_mut(&mut self, kind: i32) -> PyResult<(&mut [f64], &mut [f64], &mut [f64], &mut [f64], &mut [f64])> {
        match kind {
            KIND_LOCAL => Ok((&mut self.local_x, &mut self.local_y, &mut self.local_rot, &mut self.local_sx, &mut self.local_sy)),
            KIND_WORLD => Ok((&mut self.world_x, &mut self.world_y, &mut self.world_rot, &mut self.world_sx, &mut self.world_sy)),
            KIND_PREV_WORLD => Ok((&mut self.prev_world_x, &mut self.prev_world_y, &mut self.prev_world_rot, &mut self.prev_world_sx, &mut self.prev_world_sy)),
            _ => Err(PyValueError::new_err(format!("invalid transform kind: {kind}"))),
        }
    }
}

#[pymethods]
impl NativeTransformStore {
    #[new]
    #[pyo3(signature = (capacity=64))]
    fn new(py: Python<'_>, capacity: isize) -> PyResult<Self> {
        let cap = if capacity < 1 { 1 } else { capacity as usize };
        let init_scratch = cap.max(DEFAULT_INITIAL_CAP);
        let nodes = PyList::empty(py);
        let none = py.None();
        for _ in 0..cap {
            nodes.append(none.bind(py))?;
        }
        Ok(Self {
            store_id: NEXT_STORE_ID.fetch_add(1, Ordering::Relaxed),
            next_slot_id: 1,
            capacity: cap,
            count: 0,
            buffer_exports: 0,
            suppress_topo: false,
            nodes: nodes.unbind(),
            slot_ids: vec![0; cap],
            id_to_slot: HashMap::new(),
            local_x: vec![0.0; cap],
            local_y: vec![0.0; cap],
            local_rot: vec![0.0; cap],
            local_sx: vec![1.0; cap],
            local_sy: vec![1.0; cap],
            world_x: vec![0.0; cap],
            world_y: vec![0.0; cap],
            world_rot: vec![0.0; cap],
            world_sx: vec![1.0; cap],
            world_sy: vec![1.0; cap],
            prev_world_x: vec![0.0; cap],
            prev_world_y: vec![0.0; cap],
            prev_world_rot: vec![0.0; cap],
            prev_world_sx: vec![1.0; cap],
            prev_world_sy: vec![1.0; cap],
            parent: vec![SLOT_NONE; cap],
            first_child: vec![SLOT_NONE; cap],
            next_sibling: vec![SLOT_NONE; cap],
            dirty: vec![1; cap],
            fresh: vec![0; cap],
            recomputed: vec![0; cap],
            scratch_stack: Vec::with_capacity(init_scratch),
        })
    }

    fn bind(&mut self, py: Python<'_>, py_store: &Bound<'_, PyAny>, node: &Bound<'_, PyAny>) -> PyResult<i32> {
        let cur_store = node.getattr(intern!(py, "_transform_store"))?;
        if cur_store.is(py_store) {
            let cur_idx = node.getattr(intern!(py, "_transform_index"))?.extract::<isize>()?;
            if cur_idx >= 0 {
                return Ok(cur_idx as i32);
            }
        }
        let ts = node.getattr(intern!(py, "transform"))?;
        let (lx, ly, lr, lsx, lsy) = extract_transform2d(py, &ts.getattr(intern!(py, "local"))?)?;
        let (wx, wy, wr, wsx, wsy) = extract_transform2d(py, &ts.getattr(intern!(py, "world"))?)?;
        let (pwx, pwy, pwr, pwsx, pwsy) =
            extract_transform2d(py, &ts.getattr(intern!(py, "previous_world"))?)?;

        if self.count >= self.capacity {
            self.grow(py)?;
        }
        let idx = self.count;
        self.count += 1;

        self.local_x[idx] = lx;
        self.local_y[idx] = ly;
        self.local_rot[idx] = lr;
        self.local_sx[idx] = lsx;
        self.local_sy[idx] = lsy;
        self.world_x[idx] = wx;
        self.world_y[idx] = wy;
        self.world_rot[idx] = wr;
        self.world_sx[idx] = wsx;
        self.world_sy[idx] = wsy;
        self.prev_world_x[idx] = pwx;
        self.prev_world_y[idx] = pwy;
        self.prev_world_rot[idx] = pwr;
        self.prev_world_sx[idx] = pwsx;
        self.prev_world_sy[idx] = pwsy;
        self.dirty[idx] = 1;
        self.fresh[idx] = 1;
        self.first_child[idx] = SLOT_NONE;
        self.next_sibling[idx] = SLOT_NONE;
        self.parent[idx] = SLOT_NONE;
        let slot_id = self.next_slot_id;
        self.next_slot_id = self.next_slot_id.wrapping_add(1).max(1);
        self.slot_ids[idx] = slot_id;
        self.id_to_slot.insert(slot_id, idx);

        self.nodes.bind(py).set_item(idx, node)?;
        let idx32 = idx as i32;
        node.setattr(intern!(py, "_transform_index"), idx32)?;
        node.setattr(intern!(py, "_transform_store"), py_store)?;
        ts.setattr(intern!(py, "_store"), py_store)?;
        ts.setattr(intern!(py, "_store_index"), idx32)?;

        self.link_to_bound_parent(py, py_store, node, idx32)?;
        node.getattr(intern!(py, "_transform_index"))?.extract::<i32>()
    }

    fn unbind(&mut self, py: Python<'_>, py_store: &Bound<'_, PyAny>, node: &Bound<'_, PyAny>) -> PyResult<()> {
        self.unbind_internal(py, py_store, node, true)
    }

    fn reparent(
        &mut self,
        py: Python<'_>,
        py_store: &Bound<'_, PyAny>,
        node: &Bound<'_, PyAny>,
        new_parent: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        let index = node.getattr(intern!(py, "_transform_index"))?.extract::<isize>()?;
        if index < 0 {
            return Ok(());
        }
        let cur_store = node.getattr(intern!(py, "_transform_store"))?;
        if !cur_store.is(py_store) {
            return Ok(());
        }
        let idx = index as usize;
        if idx >= self.count {
            return Err(PyIndexError::new_err(format!(
                "reparent slot {idx} >= count {}",
                self.count
            )));
        }
        let idx32 = idx as i32;
        let old_parent = self.parent[idx];
        if old_parent != SLOT_NONE {
            self.unlink_child(old_parent, idx32);
        }
        self.parent[idx] = SLOT_NONE;
        self.next_sibling[idx] = SLOT_NONE;

        if !new_parent.is_none() {
            let np_store = new_parent.getattr(intern!(py, "_transform_store"))?;
            if np_store.is(py_store) {
                let pidx = new_parent
                    .getattr(intern!(py, "_transform_index"))?
                    .extract::<isize>()?;
                if pidx >= 0 {
                    self.link_child(pidx as i32, idx32);
                    if pidx >= index {
                        self.ensure_topo(py, py_store, idx32)?;
                    }
                }
            }
        }
        let cur_idx = node.getattr(intern!(py, "_transform_index"))?.extract::<isize>()?;
        if cur_idx >= 0 && (cur_idx as usize) < self.count {
            self.mark_dirty_subtree_impl(cur_idx as usize);
        }
        Ok(())
    }

    fn begin_suppress_topo(&mut self) {
        self.suppress_topo = true;
    }

    fn end_suppress_topo(&mut self) {
        self.suppress_topo = false;
    }

    fn write_local(
        &mut self,
        index: isize,
        x: Option<f64>,
        y: Option<f64>,
        rot: Option<f64>,
        sx: Option<f64>,
        sy: Option<f64>,
    ) -> PyResult<()> {
        let Some(idx) = self.check_valid_index(index)? else {
            return Ok(());
        };
        if let Some(v) = x {
            self.local_x[idx] = v;
        }
        if let Some(v) = y {
            self.local_y[idx] = v;
        }
        if let Some(v) = rot {
            self.local_rot[idx] = v;
        }
        if let Some(v) = sx {
            self.local_sx[idx] = v;
        }
        if let Some(v) = sy {
            self.local_sy[idx] = v;
        }
        self.dirty[idx] = 1;
        Ok(())
    }

    fn mark_dirty_subtree(&mut self, index: isize) -> PyResult<()> {
        if let Some(idx) = self.check_valid_index(index)? {
            self.mark_dirty_subtree_impl(idx);
        }
        Ok(())
    }

    fn apply_physics_state(
        &mut self,
        index: isize,
        local_pos: (f64, f64),
        local_rot: f64,
        world_pos: (f64, f64),
        world_rot: f64,
        previous_world_pos: (f64, f64),
        previous_world_rot: f64,
        previous_world_scale: Option<(f64, f64)>,
        world_scale: Option<(f64, f64)>,
    ) -> PyResult<()> {
        let Some(idx) = self.check_valid_index(index)? else {
            return Ok(());
        };
        self.local_x[idx] = local_pos.0;
        self.local_y[idx] = local_pos.1;
        self.local_rot[idx] = local_rot;
        self.world_x[idx] = world_pos.0;
        self.world_y[idx] = world_pos.1;
        self.world_rot[idx] = world_rot;
        if let Some((wsx, wsy)) = world_scale {
            self.world_sx[idx] = wsx;
            self.world_sy[idx] = wsy;
        }
        self.prev_world_x[idx] = previous_world_pos.0;
        self.prev_world_y[idx] = previous_world_pos.1;
        self.prev_world_rot[idx] = previous_world_rot;
        if let Some((psx, psy)) = previous_world_scale {
            self.prev_world_sx[idx] = psx;
            self.prev_world_sy[idx] = psy;
        } else {
            self.prev_world_sx[idx] = self.world_sx[idx];
            self.prev_world_sy[idx] = self.world_sy[idx];
        }
        self.dirty[idx] = 0;
        self.fresh[idx] = 0;
        let mut child = self.first_child[idx];
        while child != SLOT_NONE {
            self.dirty[child as usize] = 1;
            child = self.next_sibling[child as usize];
        }
        Ok(())
    }

    fn reset_interpolation(&mut self, index: isize) -> PyResult<()> {
        let Some(idx) = self.check_valid_index(index)? else {
            return Ok(());
        };
        self.prev_world_x[idx] = self.world_x[idx];
        self.prev_world_y[idx] = self.world_y[idx];
        self.prev_world_rot[idx] = self.world_rot[idx];
        self.prev_world_sx[idx] = self.world_sx[idx];
        self.prev_world_sy[idx] = self.world_sy[idx];
        self.fresh[idx] = 0;
        Ok(())
    }

    /// Linear topological dirty sync; returns `NativeBuffer("i32", (k,))` (no Python list).
    fn sync(&mut self, py: Python<'_>) -> PyResult<NativeBuffer> {
        let count = self.count;
        if count == 0 {
            return Ok(NativeBuffer::from_i32_vec(Vec::new()));
        }
        self.recomputed[..count].fill(0);
        let mut out = Vec::new();
        let nodes = self.nodes.bind(py);
        for i in 0..count {
            if nodes.get_item(i)?.is_none() {
                continue;
            }
            let parent_idx = self.parent[i];
            let mut need = self.dirty[i] != 0;
            if !need && parent_idx != SLOT_NONE && parent_idx >= 0 && (parent_idx as usize) < count
                && self.recomputed[parent_idx as usize] != 0
            {
                need = true;
            }
            if !need {
                self.prev_world_x[i] = self.world_x[i];
                self.prev_world_y[i] = self.world_y[i];
                self.prev_world_rot[i] = self.world_rot[i];
                self.prev_world_sx[i] = self.world_sx[i];
                self.prev_world_sy[i] = self.world_sy[i];
                self.fresh[i] = 0;
                continue;
            }

            self.prev_world_x[i] = self.world_x[i];
            self.prev_world_y[i] = self.world_y[i];
            self.prev_world_rot[i] = self.world_rot[i];
            self.prev_world_sx[i] = self.world_sx[i];
            self.prev_world_sy[i] = self.world_sy[i];

            let ilx = self.local_x[i];
            let ily = self.local_y[i];
            let ilr = self.local_rot[i];
            let ilsx = self.local_sx[i];
            let ilsy = self.local_sy[i];

            let (iwx, iwy, iwr, iwsx, iwsy) = if parent_idx == SLOT_NONE {
                (ilx, ily, ilr, ilsx, ilsy)
            } else {
                let p = parent_idx as usize;
                let pwx = self.world_x[p];
                let pwy = self.world_y[p];
                let pwr = self.world_rot[p];
                let pwsx = self.world_sx[p];
                let pwsy = self.world_sy[p];
                let sx = ilx * pwsx;
                let sy = ily * pwsy;
                let (sin_r, cos_r) = (pwr * DEG_TO_RAD).sin_cos();
                (
                    pwx + (sx * cos_r - sy * sin_r),
                    pwy + (sx * sin_r + sy * cos_r),
                    pwr + ilr,
                    pwsx * ilsx,
                    pwsy * ilsy,
                )
            };

            self.world_x[i] = iwx;
            self.world_y[i] = iwy;
            self.world_rot[i] = iwr;
            self.world_sx[i] = iwsx;
            self.world_sy[i] = iwsy;
            self.dirty[i] = 0;
            self.recomputed[i] = 1;

            if self.fresh[i] != 0 {
                self.prev_world_x[i] = iwx;
                self.prev_world_y[i] = iwy;
                self.prev_world_rot[i] = iwr;
                self.prev_world_sx[i] = iwsx;
                self.prev_world_sy[i] = iwsy;
                self.fresh[i] = 0;
            }
            out.push(i as i32);
        }
        Ok(NativeBuffer::from_i32_vec(out))
    }

    fn lerp_world(&self, index: isize, alpha: f64) -> PyResult<((f64, f64), f64, (f64, f64))> {
        let idx = self.check_required_index(index)?;
        if alpha >= 1.0 {
            return Ok((
                (self.world_x[idx], self.world_y[idx]),
                self.world_rot[idx],
                (self.world_sx[idx], self.world_sy[idx]),
            ));
        }
        if alpha <= 0.0 {
            return Ok((
                (self.prev_world_x[idx], self.prev_world_y[idx]),
                self.prev_world_rot[idx],
                (self.prev_world_sx[idx], self.prev_world_sy[idx]),
            ));
        }
        let rot_delta =
            (self.world_rot[idx] - self.prev_world_rot[idx] + 180.0).rem_euclid(360.0) - 180.0;
        Ok((
            (
                self.prev_world_x[idx] + (self.world_x[idx] - self.prev_world_x[idx]) * alpha,
                self.prev_world_y[idx] + (self.world_y[idx] - self.prev_world_y[idx]) * alpha,
            ),
            self.prev_world_rot[idx] + rot_delta * alpha,
            (
                self.prev_world_sx[idx] + (self.world_sx[idx] - self.prev_world_sx[idx]) * alpha,
                self.prev_world_sy[idx] + (self.world_sy[idx] - self.prev_world_sy[idx]) * alpha,
            ),
        ))
    }

    fn get_slot_transform(&self, index: isize, kind: i32) -> PyResult<((f64, f64), f64, (f64, f64))> {
        let idx = self.check_required_index(index)?;
        let (ax, ay, ar, asx, asy) = self.resolve_kind(kind)?;
        Ok(((ax[idx], ay[idx]), ar[idx], (asx[idx], asy[idx])))
    }

    fn get_slot_pos(&self, index: isize, kind: i32) -> PyResult<(f64, f64)> {
        let idx = self.check_required_index(index)?;
        let (ax, ay, _, _, _) = self.resolve_kind(kind)?;
        Ok((ax[idx], ay[idx]))
    }

    fn get_slot_rot(&self, index: isize, kind: i32) -> PyResult<f64> {
        let idx = self.check_required_index(index)?;
        let (_, _, ar, _, _) = self.resolve_kind(kind)?;
        Ok(ar[idx])
    }

    fn get_slot_scale(&self, index: isize, kind: i32) -> PyResult<(f64, f64)> {
        let idx = self.check_required_index(index)?;
        let (_, _, _, asx, asy) = self.resolve_kind(kind)?;
        Ok((asx[idx], asy[idx]))
    }

    fn set_slot_transform(
        &mut self,
        index: isize,
        kind: i32,
        x: f64,
        y: f64,
        rot: f64,
        sx: f64,
        sy: f64,
    ) -> PyResult<()> {
        let idx = self.check_required_index(index)?;
        let (ax, ay, ar, asx, asy) = self.resolve_kind_mut(kind)?;
        ax[idx] = x;
        ay[idx] = y;
        ar[idx] = rot;
        asx[idx] = sx;
        asy[idx] = sy;
        if kind == KIND_LOCAL {
            self.dirty[idx] = 1;
        }
        Ok(())
    }

    fn set_slot_pos(&mut self, index: isize, kind: i32, x: f64, y: f64) -> PyResult<()> {
        let idx = self.check_required_index(index)?;
        let (ax, ay, _, _, _) = self.resolve_kind_mut(kind)?;
        ax[idx] = x;
        ay[idx] = y;
        if kind == KIND_LOCAL {
            self.dirty[idx] = 1;
        }
        Ok(())
    }

    fn set_slot_rot(&mut self, index: isize, kind: i32, rot: f64) -> PyResult<()> {
        let idx = self.check_required_index(index)?;
        let (_, _, ar, _, _) = self.resolve_kind_mut(kind)?;
        ar[idx] = rot;
        if kind == KIND_LOCAL {
            self.dirty[idx] = 1;
        }
        Ok(())
    }

    fn set_slot_scale(&mut self, index: isize, kind: i32, sx: f64, sy: f64) -> PyResult<()> {
        let idx = self.check_required_index(index)?;
        let (_, _, _, asx, asy) = self.resolve_kind_mut(kind)?;
        asx[idx] = sx;
        asy[idx] = sy;
        if kind == KIND_LOCAL {
            self.dirty[idx] = 1;
        }
        Ok(())
    }

    fn get_dirty(&self, index: isize) -> PyResult<bool> {
        let idx = self.check_required_index(index)?;
        Ok(self.dirty[idx] != 0)
    }

    fn set_dirty(&mut self, index: isize, value: bool) -> PyResult<()> {
        let idx = self.check_required_index(index)?;
        self.dirty[idx] = u8::from(value);
        Ok(())
    }

    #[getter]
    fn count(&self) -> usize { self.count }

    #[getter]
    fn capacity(&self) -> usize { self.capacity }

    #[getter]
    fn nodes(&self, py: Python<'_>) -> Py<PyList> {
        self.nodes.clone_ref(py)
    }

    #[getter]
    fn local_x(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_LOCAL_X) }
    #[getter]
    fn local_y(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_LOCAL_Y) }
    #[getter]
    fn local_rot(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_LOCAL_ROT) }
    #[getter]
    fn local_sx(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_LOCAL_SX) }
    #[getter]
    fn local_sy(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_LOCAL_SY) }
    #[getter]
    fn world_x(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_WORLD_X) }
    #[getter]
    fn world_y(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_WORLD_Y) }
    #[getter]
    fn world_rot(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_WORLD_ROT) }
    #[getter]
    fn world_sx(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_WORLD_SX) }
    #[getter]
    fn world_sy(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_WORLD_SY) }
    #[getter]
    fn prev_world_x(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_PREV_WORLD_X) }
    #[getter]
    fn prev_world_y(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_PREV_WORLD_Y) }
    #[getter]
    fn prev_world_rot(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_PREV_WORLD_ROT) }
    #[getter]
    fn prev_world_sx(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_PREV_WORLD_SX) }
    #[getter]
    fn prev_world_sy(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_PREV_WORLD_SY) }
    #[getter]
    fn parent(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_PARENT) }
    #[getter]
    fn first_child(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_FIRST_CHILD) }
    #[getter]
    fn next_sibling(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_NEXT_SIBLING) }
    #[getter(dirty)]
    fn dirty_view(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_DIRTY) }
    #[getter]
    fn fresh(slf: Py<Self>) -> NativeArrayView { make_view(slf, VIEW_FRESH) }
}

#[pyfunction]
fn version() -> &'static str {
    "0.4.0-transform"
}

pub fn init_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeTransformStore>()?;
    m.add_function(wrap_pyfunction!(version, m)?)?;
    Ok(())
}

#[cfg(feature = "rapier")]
impl NativeTransformStore {
    #[inline]
    pub(crate) fn store_id(&self) -> u64 {
        self.store_id
    }

    #[inline]
    pub(crate) fn slot_id_at(&self, slot: usize) -> Option<u32> {
        if slot >= self.count {
            return None;
        }
        let id = self.slot_ids[slot];
        (id != 0).then_some(id)
    }

    #[inline]
    pub(crate) fn slot_of_id(&self, slot_id: u32) -> Option<usize> {
        if slot_id == 0 {
            return None;
        }
        let &slot = self.id_to_slot.get(&slot_id)?;
        (slot < self.count && self.slot_ids[slot] == slot_id).then_some(slot)
    }

    #[inline]
    pub(crate) fn read_world_pose(&self, slot: usize) -> Option<(f64, f64, f64)> {
        if slot >= self.count {
            return None;
        }
        Some((self.world_x[slot], self.world_y[slot], self.world_rot[slot]))
    }

    #[inline]
    pub(crate) fn apply_physics_world_pose(
        &mut self,
        slot: usize,
        wx: f64,
        wy: f64,
        wrot_deg: f64,
        prev_wx: f64,
        prev_wy: f64,
        prev_wrot_deg: f64,
    ) -> bool {
        if slot >= self.count {
            return false;
        }
        let parent_idx = self.parent[slot];
        let (lx, ly, lrot) = if parent_idx >= 0 && (parent_idx as usize) < self.count {
            let pidx = parent_idx as usize;
            let dx = wx - self.world_x[pidx];
            let dy = wy - self.world_y[pidx];
            let parent_rad = -self.world_rot[pidx] * DEG_TO_RAD;
            let cos_r = parent_rad.cos();
            let sin_r = parent_rad.sin();
            let sx = if self.world_sx[pidx] != 0.0 {
                self.world_sx[pidx]
            } else {
                1e-6
            };
            let sy = if self.world_sy[pidx] != 0.0 {
                self.world_sy[pidx]
            } else {
                1e-6
            };
            (
                (dx * cos_r - dy * sin_r) / sx,
                (dx * sin_r + dy * cos_r) / sy,
                wrot_deg - self.world_rot[pidx],
            )
        } else {
            (wx, wy, wrot_deg)
        };

        self.local_x[slot] = lx;
        self.local_y[slot] = ly;
        self.local_rot[slot] = lrot;
        self.world_x[slot] = wx;
        self.world_y[slot] = wy;
        self.world_rot[slot] = wrot_deg;
        self.prev_world_x[slot] = prev_wx;
        self.prev_world_y[slot] = prev_wy;
        self.prev_world_rot[slot] = prev_wrot_deg;
        self.prev_world_sx[slot] = self.world_sx[slot];
        self.prev_world_sy[slot] = self.world_sy[slot];
        self.dirty[slot] = 0;
        self.fresh[slot] = 0;
        let mut child = self.first_child[slot];
        while child != SLOT_NONE {
            self.dirty[child as usize] = 1;
            child = self.next_sibling[child as usize];
        }
        true
    }
}
