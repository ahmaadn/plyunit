//! `plyunit._native.particle` — Native-owned ParticlePool SoA, deterministic
//! `Xoshiro256PlusPlus` RNG, O(1) tilemap grid collision, compaction, animation
//! clips, direct `&mut NativeFrameBuffer` submission, and explicit batch
//! mutators for `ParticleView` (zero Python lists in hot paths).

use std::time::{SystemTime, UNIX_EPOCH};

use pyo3::exceptions::{PyBufferError, PyIndexError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};

use crate::buffer::{DType, NativeArrayView, with_f32_slice, with_u8_slice};
use crate::fb::NativeFrameBuffer;

// ---------------------------------------------------------------------------
// Deterministic RNG (SplitMix64 + Xoshiro256PlusPlus, zero external crates)
// ---------------------------------------------------------------------------

struct FastRng {
    s: [u64; 4],
}

impl FastRng {
    fn from_seed(seed: Option<u64>) -> Self {
        let mut z = seed.unwrap_or_else(|| {
            let nanos = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|d| d.as_nanos() as u64)
                .unwrap_or(0x9E37_79B9_7F4A_7C15);
            let addr = (&nanos as *const u64 as usize) as u64;
            nanos ^ addr.rotate_left(17) ^ 0xBF58_476D_1CE4_E5B9
        });
        let mut splitmix = || -> u64 {
            z = z.wrapping_add(0x9E37_79B9_7F4A_7C15);
            let mut x = z;
            x = (x ^ (x >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            x = (x ^ (x >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
            x ^ (x >> 31)
        };
        let s0 = splitmix();
        let s1 = splitmix();
        let s2 = splitmix();
        let s3 = splitmix();
        Self {
            s: [s0, s1, s2, s3],
        }
    }

    #[inline]
    fn next_u64(&mut self) -> u64 {
        let res = (self.s[0].wrapping_add(self.s[3]))
            .rotate_left(23)
            .wrapping_add(self.s[0]);
        let t = self.s[1] << 17;
        self.s[2] ^= self.s[0];
        self.s[3] ^= self.s[1];
        self.s[1] ^= self.s[2];
        self.s[0] ^= self.s[3];
        self.s[2] ^= t;
        self.s[3] = self.s[3].rotate_left(45);
        res
    }

    #[inline]
    fn next_f64_unit(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / ((1u64 << 53) as f64))
    }

    #[inline]
    fn uniform_f64(&mut self, low: f64, high: f64) -> f64 {
        let (lo, hi) = if low <= high { (low, high) } else { (high, low) };
        lo + (hi - lo) * self.next_f64_unit()
    }

    #[inline]
    fn uniform_f32(&mut self, low: f32, high: f32) -> f32 {
        self.uniform_f64(low as f64, high as f64) as f32
    }

    #[inline]
    fn rand_int(&mut self, low: i64, high: i64) -> i64 {
        if high <= low {
            return low;
        }
        let span = (high as i128 - low as i128) as u64;
        low + (self.next_u64() % span) as i64
    }
}

// ---------------------------------------------------------------------------
// View field IDs
// ---------------------------------------------------------------------------

const P_POS_X: usize = 0;
const P_POS_Y: usize = 1;
const P_VEL_X: usize = 2;
const P_VEL_Y: usize = 3;
const P_AGE: usize = 4;
const P_LIFETIME: usize = 5;
const P_DECAY_RATE: usize = 6;
const P_SIZE: usize = 7;
const P_ROTATION: usize = 8;
const P_ANGULAR_VEL: usize = 9;
const P_TINT: usize = 10;
const P_ACC_X: usize = 11;
const P_ACC_Y: usize = 12;
const P_VEL_CAP_X: usize = 13;
const P_VEL_CAP_Y: usize = 14;
const P_NORM_X: usize = 15;
const P_NORM_Y: usize = 16;
const P_BOUNCE: usize = 17;
const P_COLLIDES: usize = 18;
const P_BEHAVIOR_ID: usize = 19;
const P_HAS_TEXTURE: usize = 20;
const P_SOURCE_RECT: usize = 21;
const P_HAS_SOURCE: usize = 22;
const P_ANIM_ID: usize = 23;
const P_ANIM_FPS: usize = 24;
const P_ANIM_LOOP: usize = 25;
const P_ANIM_PHASE: usize = 26;

#[inline]
fn apply_drag(vel: f32, amount: f32) -> f32 {
    if amount <= 0.0 || vel == 0.0 {
        return vel;
    }
    let mag = vel.abs() - amount;
    if mag <= 0.0 {
        0.0
    } else if vel > 0.0 {
        mag
    } else {
        -mag
    }
}

#[inline]
fn clamp_u8_f32(val: f32) -> u8 {
    if val <= 0.0 {
        0
    } else if val >= 255.0 {
        255
    } else {
        val as u8
    }
}

#[inline]
fn grid_is_solid(
    grid: &[u8],
    origin_gx: i32,
    origin_gy: i32,
    grid_w: i32,
    grid_h: i32,
    inv_ts: f32,
    x: f32,
    y: f32,
) -> Option<(i32, i32)> {
    let gx = (x * inv_ts).floor() as i32;
    let gy = (y * inv_ts).floor() as i32;
    let lx = gx - origin_gx;
    let ly = gy - origin_gy;
    if lx < 0 || ly < 0 || lx >= grid_w || ly >= grid_h {
        return None;
    }
    if grid[(ly * grid_w + lx) as usize] == 0 {
        return None;
    }
    Some((gx, gy))
}

fn parse_tex_meta(meta: &Bound<'_, PyAny>) -> PyResult<(i32, f32, f32, f32, f32, f32, f32)> {
    let tup = meta
        .cast::<PyTuple>()
        .map_err(|_| PyTypeError::new_err("tex meta must be 7-tuple"))?;
    if tup.len() != 7 {
        return Err(PyTypeError::new_err("tex meta must be 7-tuple"));
    }
    Ok((
        tup.get_item(0)?.extract::<i32>()?,
        tup.get_item(1)?.extract::<f32>()?,
        tup.get_item(2)?.extract::<f32>()?,
        tup.get_item(3)?.extract::<f32>()?,
        tup.get_item(4)?.extract::<f32>()?,
        tup.get_item(5)?.extract::<f32>()?,
        tup.get_item(6)?.extract::<f32>()?,
    ))
}

// ---------------------------------------------------------------------------
// NativeParticlePool
// ---------------------------------------------------------------------------

#[pyclass(unsendable)]
pub struct NativeParticlePool {
    capacity: usize,
    max_alive: usize,
    count: usize,
    buffer_exports: usize,
    rng: FastRng,

    pos_x: Vec<f32>,
    pos_y: Vec<f32>,
    vel_x: Vec<f32>,
    vel_y: Vec<f32>,
    age: Vec<f32>,
    lifetime: Vec<f32>,
    decay_rate: Vec<f32>,
    size: Vec<f32>,
    rotation: Vec<f32>,
    angular_velocity: Vec<f32>,
    tint: Vec<u8>, // len cap * 4
    acc_x: Vec<f32>,
    acc_y: Vec<f32>,
    vel_cap_x: Vec<f32>,
    vel_cap_y: Vec<f32>,
    norm_x: Vec<f32>,
    norm_y: Vec<f32>,
    bounce: Vec<f32>,
    collides: Vec<u8>,
    behavior_id: Vec<i32>,
    has_texture: Vec<u8>,
    textures: Vec<Py<PyAny>>,
    source_rect: Vec<f32>, // len cap * 4
    has_source: Vec<u8>,
    anim_id: Vec<i32>,
    anim_fps: Vec<f32>,
    anim_loop: Vec<u8>,
    anim_phase: Vec<f32>,

    // CSR behavior index groups (zero Python list allocations).
    group_bids: Vec<i32>,
    group_offsets: Vec<usize>,
    group_indices: Vec<i32>,
}

fn resolve_particle_view(
    owner: &Py<PyAny>,
    py: Python<'_>,
    field_id: usize,
) -> (*const u8, usize, usize, usize, DType) {
    let Ok(p_ref) = owner.bind(py).cast::<NativeParticlePool>() else {
        return (std::ptr::null(), 0, 1, 1, DType::U8);
    };
    let p = p_ref.borrow();
    let cap = p.capacity;
    match field_id {
        P_POS_X => (p.pos_x.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_POS_Y => (p.pos_y.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_VEL_X => (p.vel_x.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_VEL_Y => (p.vel_y.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_AGE => (p.age.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_LIFETIME => (p.lifetime.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_DECAY_RATE => (p.decay_rate.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_SIZE => (p.size.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_ROTATION => (p.rotation.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_ANGULAR_VEL => (p.angular_velocity.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_TINT => (p.tint.as_ptr(), cap, 4, 2, DType::U8),
        P_ACC_X => (p.acc_x.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_ACC_Y => (p.acc_y.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_VEL_CAP_X => (p.vel_cap_x.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_VEL_CAP_Y => (p.vel_cap_y.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_NORM_X => (p.norm_x.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_NORM_Y => (p.norm_y.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_BOUNCE => (p.bounce.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_COLLIDES => (p.collides.as_ptr(), cap, 1, 1, DType::Bool),
        P_BEHAVIOR_ID => (p.behavior_id.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        P_HAS_TEXTURE => (p.has_texture.as_ptr(), cap, 1, 1, DType::Bool),
        P_SOURCE_RECT => (p.source_rect.as_ptr() as *const u8, cap, 4, 2, DType::F32),
        P_HAS_SOURCE => (p.has_source.as_ptr(), cap, 1, 1, DType::Bool),
        P_ANIM_ID => (p.anim_id.as_ptr() as *const u8, cap, 1, 1, DType::I32),
        P_ANIM_FPS => (p.anim_fps.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        P_ANIM_LOOP => (p.anim_loop.as_ptr(), cap, 1, 1, DType::Bool),
        P_ANIM_PHASE => (p.anim_phase.as_ptr() as *const u8, cap, 1, 1, DType::F32),
        _ => (std::ptr::null(), 0, 1, 1, DType::U8),
    }
}

fn particle_export_delta(owner: &Py<PyAny>, py: Python<'_>, delta: isize) {
    if let Ok(p_ref) = owner.bind(py).cast::<NativeParticlePool>() {
        let mut p = p_ref.borrow_mut();
        if delta > 0 {
            p.buffer_exports += delta as usize;
        } else {
            p.buffer_exports = p.buffer_exports.saturating_sub((-delta) as usize);
        }
    }
}

fn make_view(slf: Py<NativeParticlePool>, field_id: usize) -> NativeArrayView {
    NativeArrayView::new(slf.into_any(), field_id, resolve_particle_view, particle_export_delta)
}

macro_rules! for_target {
    ($self:expr, $tk:expr, $a:expr, $b:expr, $idx:ident => $body:block) => {
        match $tk {
            0 => {
                let $idx = $a;
                if $idx >= $self.capacity {
                    return Err(PyIndexError::new_err(format!(
                        "particle index {} out of range [0, {})",
                        $idx, $self.capacity
                    )));
                }
                $body
            }
            1 => {
                if $a > $b || $b > $self.capacity {
                    return Err(PyValueError::new_err("particle slice out of range"));
                }
                for $idx in $a..$b $body
            }
            2 => {
                if $a + 1 >= $self.group_offsets.len() {
                    return Err(PyIndexError::new_err("behavior group slot out of range"));
                }
                let gs = $self.group_offsets[$a];
                let ge = $self.group_offsets[$a + 1];
                for pos in gs..ge {
                    let $idx = $self.group_indices[pos] as usize;
                    $body
                }
            }
            _ => return Err(PyValueError::new_err("invalid target kind")),
        }
    };
}

impl NativeParticlePool {
    #[inline]
    fn reset_slot(&mut self, py: Python<'_>, i: usize) {
        self.age[i] = 0.0;
        self.lifetime[i] = 1.0;
        self.decay_rate[i] = 1.0;
        self.size[i] = 1.0;
        self.rotation[i] = 0.0;
        self.angular_velocity[i] = 0.0;
        self.tint[i * 4] = 255;
        self.tint[i * 4 + 1] = 255;
        self.tint[i * 4 + 2] = 255;
        self.tint[i * 4 + 3] = 255;
        self.acc_x[i] = 0.0;
        self.acc_y[i] = 0.0;
        self.vel_cap_x[i] = 99999.0;
        self.vel_cap_y[i] = 99999.0;
        self.norm_x[i] = 0.0;
        self.norm_y[i] = 0.0;
        self.bounce[i] = 0.0;
        self.collides[i] = 0;
        self.has_texture[i] = 0;
        self.textures[i] = py.None();
        self.source_rect[i * 4] = 0.0;
        self.source_rect[i * 4 + 1] = 0.0;
        self.source_rect[i * 4 + 2] = 0.0;
        self.source_rect[i * 4 + 3] = 0.0;
        self.has_source[i] = 0;
        self.anim_id[i] = 0;
        self.anim_fps[i] = 0.0;
        self.anim_loop[i] = 0;
        self.anim_phase[i] = 0.0;
    }

    #[inline]
    fn life_progress_raw(&self, i: usize) -> f32 {
        let safe_lt = self.lifetime[i].max(1e-6);
        (self.age[i] / safe_lt).clamp(0.0, 1.0)
    }

    #[inline]
    fn copy_tint_slot(&mut self, dst: usize, src: usize) {
        let r = self.tint[src * 4];
        let g = self.tint[src * 4 + 1];
        let b = self.tint[src * 4 + 2];
        let a = self.tint[src * 4 + 3];
        self.tint[dst * 4] = r;
        self.tint[dst * 4 + 1] = g;
        self.tint[dst * 4 + 2] = b;
        self.tint[dst * 4 + 3] = a;
    }

    #[inline]
    fn copy_slot_all(&mut self, py: Python<'_>, dst: usize, src: usize) {
        self.pos_x[dst] = self.pos_x[src];
        self.pos_y[dst] = self.pos_y[src];
        self.vel_x[dst] = self.vel_x[src];
        self.vel_y[dst] = self.vel_y[src];
        self.age[dst] = self.age[src];
        self.lifetime[dst] = self.lifetime[src];
        self.decay_rate[dst] = self.decay_rate[src];
        self.size[dst] = self.size[src];
        self.rotation[dst] = self.rotation[src];
        self.angular_velocity[dst] = self.angular_velocity[src];
        self.copy_tint_slot(dst, src);
        self.acc_x[dst] = self.acc_x[src];
        self.acc_y[dst] = self.acc_y[src];
        self.vel_cap_x[dst] = self.vel_cap_x[src];
        self.vel_cap_y[dst] = self.vel_cap_y[src];
        self.norm_x[dst] = self.norm_x[src];
        self.norm_y[dst] = self.norm_y[src];
        self.bounce[dst] = self.bounce[src];
        self.collides[dst] = self.collides[src];
        self.behavior_id[dst] = self.behavior_id[src];
        self.has_texture[dst] = self.has_texture[src];
        let s4 = src * 4;
        let d4 = dst * 4;
        let sr0 = self.source_rect[s4];
        let sr1 = self.source_rect[s4 + 1];
        let sr2 = self.source_rect[s4 + 2];
        let sr3 = self.source_rect[s4 + 3];
        self.source_rect[d4] = sr0;
        self.source_rect[d4 + 1] = sr1;
        self.source_rect[d4 + 2] = sr2;
        self.source_rect[d4 + 3] = sr3;
        self.has_source[dst] = self.has_source[src];
        self.anim_id[dst] = self.anim_id[src];
        self.anim_fps[dst] = self.anim_fps[src];
        self.anim_loop[dst] = self.anim_loop[src];
        self.anim_phase[dst] = self.anim_phase[src];
        self.textures[dst] = self.textures[src].clone_ref(py);
    }
}

#[pymethods]
impl NativeParticlePool {
    #[new]
    #[pyo3(signature = (initial_capacity, max_alive, seed=None))]
    fn new(
        py: Python<'_>,
        initial_capacity: usize,
        max_alive: usize,
        seed: Option<u64>,
    ) -> PyResult<Self> {
        if max_alive == 0 {
            return Err(PyValueError::new_err("max_alive must be >= 1"));
        }
        if initial_capacity == 0 {
            return Err(PyValueError::new_err("initial_capacity must be >= 1"));
        }
        let cap = initial_capacity.min(max_alive);
        let mut textures = Vec::with_capacity(cap);
        for _ in 0..cap {
            textures.push(py.None());
        }
        Ok(Self {
            capacity: cap,
            max_alive,
            count: 0,
            buffer_exports: 0,
            rng: FastRng::from_seed(seed),
            pos_x: vec![0.0; cap],
            pos_y: vec![0.0; cap],
            vel_x: vec![0.0; cap],
            vel_y: vec![0.0; cap],
            age: vec![0.0; cap],
            lifetime: vec![1.0; cap],
            decay_rate: vec![1.0; cap],
            size: vec![1.0; cap],
            rotation: vec![0.0; cap],
            angular_velocity: vec![0.0; cap],
            tint: vec![255; cap * 4],
            acc_x: vec![0.0; cap],
            acc_y: vec![0.0; cap],
            vel_cap_x: vec![99999.0; cap],
            vel_cap_y: vec![99999.0; cap],
            norm_x: vec![0.0; cap],
            norm_y: vec![0.0; cap],
            bounce: vec![0.0; cap],
            collides: vec![0; cap],
            behavior_id: vec![0; cap],
            has_texture: vec![0; cap],
            textures,
            source_rect: vec![0.0; cap * 4],
            has_source: vec![0; cap],
            anim_id: vec![0; cap],
            anim_fps: vec![0.0; cap],
            anim_loop: vec![0; cap],
            anim_phase: vec![0.0; cap],
            group_bids: Vec::new(),
            group_offsets: Vec::new(),
            group_indices: Vec::new(),
        })
    }

    #[getter]
    fn count(&self) -> usize { self.count }

    #[getter]
    fn capacity(&self) -> usize { self.capacity }

    #[getter]
    fn max_alive(&self) -> usize { self.max_alive }

    fn clear(&mut self, py: Python<'_>) {
        for i in 0..self.count {
            self.textures[i] = py.None();
        }
        self.count = 0;
    }

    fn grow(&mut self, py: Python<'_>) -> PyResult<bool> {
        if self.capacity >= self.max_alive {
            return Ok(false);
        }
        if self.buffer_exports > 0 {
            return Err(PyBufferError::new_err(
                "cannot grow NativeParticlePool while buffer views are exported",
            ));
        }
        let new_cap = (self.capacity * 2).max(1).min(self.max_alive);
        if new_cap <= self.capacity {
            return Ok(false);
        }
        let extra = new_cap - self.capacity;
        self.pos_x.resize(new_cap, 0.0);
        self.pos_y.resize(new_cap, 0.0);
        self.vel_x.resize(new_cap, 0.0);
        self.vel_y.resize(new_cap, 0.0);
        self.age.resize(new_cap, 0.0);
        self.lifetime.resize(new_cap, 1.0);
        self.decay_rate.resize(new_cap, 1.0);
        self.size.resize(new_cap, 1.0);
        self.rotation.resize(new_cap, 0.0);
        self.angular_velocity.resize(new_cap, 0.0);
        self.tint.resize(new_cap * 4, 255);
        self.acc_x.resize(new_cap, 0.0);
        self.acc_y.resize(new_cap, 0.0);
        self.vel_cap_x.resize(new_cap, 99999.0);
        self.vel_cap_y.resize(new_cap, 99999.0);
        self.norm_x.resize(new_cap, 0.0);
        self.norm_y.resize(new_cap, 0.0);
        self.bounce.resize(new_cap, 0.0);
        self.collides.resize(new_cap, 0);
        self.behavior_id.resize(new_cap, 0);
        self.has_texture.resize(new_cap, 0);
        self.textures.reserve(extra);
        for _ in 0..extra {
            self.textures.push(py.None());
        }
        self.source_rect.resize(new_cap * 4, 0.0);
        self.has_source.resize(new_cap, 0);
        self.anim_id.resize(new_cap, 0);
        self.anim_fps.resize(new_cap, 0.0);
        self.anim_loop.resize(new_cap, 0);
        self.anim_phase.resize(new_cap, 0.0);
        self.capacity = new_cap;
        Ok(true)
    }

    fn alloc_single(
        &mut self,
        py: Python<'_>,
        bid: i32,
        px: f32,
        py_pos: f32,
        vx: f32,
        vy: f32,
        advance: f32,
        decay_rate: f32,
    ) -> PyResult<usize> {
        let i = self.count;
        if i >= self.capacity {
            return Err(PyIndexError::new_err("NativeParticlePool full"));
        }
        self.reset_slot(py, i);
        self.pos_x[i] = px;
        self.pos_y[i] = py_pos;
        self.vel_x[i] = vx;
        self.vel_y[i] = vy;
        self.age[i] = advance;
        self.decay_rate[i] = decay_rate;
        self.behavior_id[i] = bid;
        self.count = i + 1;
        Ok(i)
    }

    fn alloc_burst(
        &mut self,
        py: Python<'_>,
        n_spawn: usize,
        bid: i32,
        px: f32,
        py_pos: f32,
        spd_lo: f32,
        spd_hi: f32,
        ang_lo: f32,
        ang_hi: f32,
        spawn_radius: f32,
        advance: f32,
        decay_rate: f32,
    ) -> PyResult<(usize, usize)> {
        let start = self.count;
        let end = start + n_spawn;
        if end > self.capacity {
            return Err(PyIndexError::new_err("NativeParticlePool full for burst"));
        }
        let (a_lo, a_hi) = if ang_lo <= ang_hi { (ang_lo, ang_hi) } else { (ang_hi, ang_lo) };
        let (s_lo, s_hi) = if spd_lo <= spd_hi { (spd_lo, spd_hi) } else { (spd_hi, spd_lo) };
        for i in start..end {
            self.reset_slot(py, i);
            self.age[i] = advance;
            self.decay_rate[i] = decay_rate;
            self.behavior_id[i] = bid;

            let ang_rad = self.rng.uniform_f32(a_lo, a_hi).to_radians();
            let spd = self.rng.uniform_f32(s_lo, s_hi);
            let (sin_a, cos_a) = ang_rad.sin_cos();
            self.vel_x[i] = cos_a * spd;
            self.vel_y[i] = sin_a * spd;

            if spawn_radius > 0.0 {
                let r = self.rng.uniform_f32(0.0, 1.0).sqrt() * spawn_radius;
                let off_ang = self.rng.uniform_f32(0.0, std::f32::consts::TAU);
                let (so, co) = off_ang.sin_cos();
                self.pos_x[i] = px + co * r;
                self.pos_y[i] = py_pos + so * r;
            } else {
                self.pos_x[i] = px;
                self.pos_y[i] = py_pos;
            }
        }
        self.count = end;
        Ok((start, end))
    }

    fn rollback(&mut self, py: Python<'_>, start_count: usize) {
        if start_count < self.count {
            for i in start_count..self.count {
                self.textures[i] = py.None();
            }
            self.count = start_count;
        }
    }

    /// Packs indices by `behavior_id` into internal CSR buffers.
    /// Returns only `(behavior_id, group_slot)` pairs (no index lists).
    fn prepare_behavior_groups(&mut self, n: usize) -> PyResult<Vec<(i32, usize)>> {
        if n > self.capacity {
            return Err(PyValueError::new_err("n out of bounds"));
        }
        self.group_bids.clear();
        self.group_offsets.clear();
        self.group_indices.clear();
        if n == 0 {
            return Ok(Vec::new());
        }

        for i in 0..n {
            let bid = self.behavior_id[i];
            if !self.group_bids.contains(&bid) {
                self.group_bids.push(bid);
            }
        }
        self.group_bids.sort_unstable();
        let num_groups = self.group_bids.len();
        let mut counts = vec![0usize; num_groups];
        for i in 0..n {
            let bid = self.behavior_id[i];
            if let Ok(slot) = self.group_bids.binary_search(&bid) {
                counts[slot] += 1;
            }
        }
        self.group_offsets.reserve(num_groups + 1);
        let mut acc = 0usize;
        self.group_offsets.push(0);
        for c in &counts {
            acc += *c;
            self.group_offsets.push(acc);
        }
        self.group_indices.resize(n, 0);
        let mut write_pos = self.group_offsets[..num_groups].to_vec();
        for i in 0..n {
            let bid = self.behavior_id[i];
            if let Ok(slot) = self.group_bids.binary_search(&bid) {
                let p = write_pos[slot];
                self.group_indices[p] = i as i32;
                write_pos[slot] = p + 1;
            }
        }
        Ok(self
            .group_bids
            .iter()
            .enumerate()
            .map(|(slot, &bid)| (bid, slot))
            .collect())
    }

    fn step_age_rot(&mut self, n: usize, dt: f32) -> PyResult<()> {
        if n > self.capacity {
            return Err(PyValueError::new_err("n out of bounds"));
        }
        for i in 0..n {
            self.age[i] += dt * self.decay_rate[i];
            self.rotation[i] += self.angular_velocity[i] * dt;
        }
        Ok(())
    }

    #[pyo3(signature = (n, dt, solid_grid=None, origin_gx=0, origin_gy=0, grid_w=0, grid_h=0, tile_size=1.0, eps=0.001, query_cb=None))]
    fn step_physics(
        &mut self,
        py: Python<'_>,
        n: usize,
        dt: f32,
        solid_grid: Option<&Bound<'_, PyAny>>,
        origin_gx: i32,
        origin_gy: i32,
        grid_w: i32,
        grid_h: i32,
        tile_size: f32,
        eps: f32,
        query_cb: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<()> {
        if n > self.capacity {
            return Err(PyValueError::new_err("n out of bounds"));
        }
        if let Some(cb) = query_cb
            && !cb.is_callable()
        {
            return Err(PyTypeError::new_err("query_cb must be callable or None"));
        }

        let inv_ts = if tile_size > 0.0 { 1.0 / tile_size } else { 0.0 };
        let run_loop = |p: &mut NativeParticlePool, grid_opt: Option<&[u8]>| -> PyResult<()> {
            for i in 0..n {
                let mut vx = apply_drag(p.vel_x[i] + p.acc_x[i] * dt, p.norm_x[i] * dt);
                let mut vy = apply_drag(p.vel_y[i] + p.acc_y[i] * dt, p.norm_y[i] * dt);
                let cx = p.vel_cap_x[i].abs();
                let cy = p.vel_cap_y[i].abs();
                if vx > cx {
                    vx = cx;
                } else if vx < -cx {
                    vx = -cx;
                }
                if vy > cy {
                    vy = cy;
                } else if vy < -cy {
                    vy = -cy;
                }
                let dx = vx * dt;
                let dy = vy * dt;
                let mut px = p.pos_x[i] + dx;
                let mut py_pos = p.pos_y[i];

                if p.collides[i] != 0 {
                    if let Some(grid) = grid_opt {
                        if dx != 0.0
                            && let Some((gx, _)) = grid_is_solid(
                                grid, origin_gx, origin_gy, grid_w, grid_h, inv_ts, px, py_pos,
                            )
                        {
                            px = if dx > 0.0 {
                                (gx as f32) * tile_size - eps
                            } else {
                                ((gx + 1) as f32) * tile_size + eps
                            };
                            vx *= -p.bounce[i];
                        }
                        py_pos += dy;
                        if dy != 0.0
                            && let Some((_, gy)) = grid_is_solid(
                                grid, origin_gx, origin_gy, grid_w, grid_h, inv_ts, px, py_pos,
                            )
                        {
                            py_pos = if dy > 0.0 {
                                (gy as f32) * tile_size - eps
                            } else {
                                ((gy + 1) as f32) * tile_size + eps
                            };
                            vy *= -p.bounce[i];
                        }
                    } else if let Some(cb) = query_cb {
                        if dx != 0.0 {
                            let res = cb.call1((px, py_pos))?;
                            if !res.is_none() {
                                let lo = res.get_item(0)?.extract::<f32>()?;
                                let hi = res.get_item(2)?.extract::<f32>()?;
                                px = if dx > 0.0 { lo - eps } else { hi + eps };
                                vx *= -p.bounce[i];
                            }
                        }
                        py_pos += dy;
                        if dy != 0.0 {
                            let res = cb.call1((px, py_pos))?;
                            if !res.is_none() {
                                let lo = res.get_item(1)?.extract::<f32>()?;
                                let hi = res.get_item(3)?.extract::<f32>()?;
                                py_pos = if dy > 0.0 { lo - eps } else { hi + eps };
                                vy *= -p.bounce[i];
                            }
                        }
                    } else {
                        py_pos += dy;
                    }
                } else {
                    py_pos += dy;
                }
                p.pos_x[i] = px;
                p.pos_y[i] = py_pos;
                p.vel_x[i] = vx;
                p.vel_y[i] = vy;
            }
            let _ = py;
            Ok(())
        };

        if let Some(grid_obj) = solid_grid {
            if grid_w <= 0 || grid_h <= 0 || tile_size <= 0.0 {
                return Err(PyValueError::new_err("invalid tile grid dimensions"));
            }
            let min_elems = (grid_w as usize) * (grid_h as usize);
            with_u8_slice(grid_obj, min_elems, "solid_grid", |bytes| {
                run_loop(self, Some(bytes))
            })
        } else {
            run_loop(self, None)
        }
    }

    fn compact(&mut self, py: Python<'_>, n: usize, cur_n: usize) -> PyResult<usize> {
        if cur_n < n || cur_n > self.capacity {
            return Err(PyValueError::new_err("invalid n/cur_n range for compact"));
        }
        let mut write = 0usize;
        for read in 0..n {
            if self.age[read] < self.lifetime[read] {
                if write != read {
                    self.copy_slot_all(py, write, read);
                }
                write += 1;
            }
        }
        for read in n..cur_n {
            if write != read {
                self.copy_slot_all(py, write, read);
            }
            write += 1;
        }
        for k in write..cur_n {
            self.textures[k] = py.None();
        }
        self.count = write;
        Ok(write)
    }

    fn active_anim_ids(&self, start: usize, stop: usize) -> Vec<i32> {
        let mut ids = Vec::new();
        let end = stop.min(self.capacity);
        for i in start..end {
            let aid = self.anim_id[i];
            if aid > 0 && !ids.contains(&aid) {
                ids.push(aid);
            }
        }
        ids
    }

    #[pyo3(signature = (start, stop, aid, clip_rects, frame_count, clip_frames=None))]
    fn update_anim_clip(
        &mut self,
        py: Python<'_>,
        start: usize,
        stop: usize,
        aid: i32,
        clip_rects: &Bound<'_, PyAny>,
        frame_count: usize,
        clip_frames: Option<&Bound<'_, PyTuple>>,
    ) -> PyResult<()> {
        if stop < start || stop > self.capacity || frame_count == 0 {
            return Err(PyValueError::new_err("invalid slice or frame_count"));
        }
        if let Some(frames) = clip_frames
            && frames.len() < frame_count
        {
            return Err(PyValueError::new_err("clip_frames tuple too short"));
        }
        with_f32_slice(clip_rects, frame_count * 4, "clip_rects", |rects| {
            let fc = frame_count as i32;
            for i in start..stop {
                if self.anim_id[i] != aid {
                    continue;
                }
                let fps = self.anim_fps[i];
                let fi: usize = if fps > 0.0 {
                    let raw = (self.age[i] * fps + self.anim_phase[i]).floor() as i32;
                    if self.anim_loop[i] != 0 {
                        (((raw % fc) + fc) % fc) as usize
                    } else {
                        raw.clamp(0, fc - 1) as usize
                    }
                } else {
                    let safe_lt = self.lifetime[i].max(1e-6);
                    let mut progress = self.age[i] / safe_lt + self.anim_phase[i];
                    if self.anim_loop[i] != 0 {
                        progress -= progress.floor();
                    } else {
                        progress = progress.clamp(0.0, 0.999_999);
                    }
                    let idx = (progress * frame_count as f32) as i32;
                    idx.clamp(0, fc - 1) as usize
                };
                let r4 = fi * 4;
                let d4 = i * 4;
                self.source_rect[d4] = rects[r4];
                self.source_rect[d4 + 1] = rects[r4 + 1];
                self.source_rect[d4 + 2] = rects[r4 + 2];
                self.source_rect[d4 + 3] = rects[r4 + 3];
                self.has_source[i] = 1;
                if let Some(frames) = clip_frames {
                    let new_tex = frames.get_item(fi)?;
                    self.textures[i] = new_tex.unbind();
                }
            }
            let _ = py;
            Ok(())
        })
    }

    fn has_circles_and_sprites(&self, n: usize) -> (bool, bool) {
        let mut has_circle = false;
        let mut has_sprite = false;
        let end = n.min(self.capacity);
        for i in 0..end {
            if self.has_texture[i] != 0 {
                has_sprite = true;
            } else {
                has_circle = true;
            }
            if has_circle && has_sprite {
                break;
            }
        }
        (has_circle, has_sprite)
    }

    fn submit_circles_to_fb(
        &self,
        n: usize,
        start_i: usize,
        fb: &mut NativeFrameBuffer,
        circle_tex_id: i32,
        sort_key: f32,
        layer: i32,
        state_id: i32,
        pass_hash: i32,
        submit_index_start: i32,
        depth_sorted: bool,
        screen_space: bool,
    ) -> PyResult<(usize, usize)> {
        if n > self.capacity || start_i > n {
            return Err(PyValueError::new_err("invalid particle slice bounds"));
        }
        let mut dst = fb.count;
        let cap = fb.capacity;
        let mut written = 0usize;
        let depth_u8 = u8::from(depth_sorted);
        let screen_u8 = u8::from(screen_space);
        let mut i = start_i;
        while i < n {
            if self.has_texture[i] != 0 {
                i += 1;
                continue;
            }
            let r = self.size[i];
            if r <= 0.0 || self.tint[i * 4 + 3] == 0 {
                i += 1;
                continue;
            }
            if dst >= cap {
                break;
            }
            let d = r * 2.0;
            fb.pos_xy[dst * 2] = self.pos_x[i];
            fb.pos_xy[dst * 2 + 1] = self.pos_y[i];
            fb.size_wh[dst * 2] = d;
            fb.size_wh[dst * 2 + 1] = d;
            fb.origin_xy[dst * 2] = r;
            fb.origin_xy[dst * 2 + 1] = r;
            fb.rotation_deg[dst] = 0.0;
            fb.rgba[dst * 4..dst * 4 + 4].copy_from_slice(&self.tint[i * 4..i * 4 + 4]);
            fb.uv_rect[dst * 4] = 0.0;
            fb.uv_rect[dst * 4 + 1] = 0.0;
            fb.uv_rect[dst * 4 + 2] = 1.0;
            fb.uv_rect[dst * 4 + 3] = 1.0;
            fb.tex_id[dst] = circle_tex_id;
            fb.sort_key[dst] = sort_key;
            fb.layer[dst] = layer;
            fb.state_id[dst] = state_id;
            fb.pass_hash[dst] = pass_hash;
            fb.submit_index[dst] = submit_index_start + written as i32;
            fb.depth_sorted[dst] = depth_u8;
            fb.screen_space[dst] = screen_u8;
            dst += 1;
            written += 1;
            i += 1;
        }
        fb.count = dst;
        Ok((i, written))
    }

    fn submit_sprites_to_fb(
        &self,
        py: Python<'_>,
        n: usize,
        start_i: usize,
        fb: &mut NativeFrameBuffer,
        tex_meta_dict: &Bound<'_, PyDict>,
        resolve_cb: &Bound<'_, PyAny>,
        center_sprites: bool,
        sort_key: f32,
        layer: i32,
        state_id: i32,
        pass_hash: i32,
        submit_index_start: i32,
        depth_sorted: bool,
        screen_space: bool,
    ) -> PyResult<(usize, usize)> {
        if n > self.capacity || start_i > n {
            return Err(PyValueError::new_err("invalid particle slice bounds"));
        }
        let mut dst = fb.count;
        let cap = fb.capacity;
        let mut written = 0usize;
        let depth_u8 = u8::from(depth_sorted);
        let screen_u8 = u8::from(screen_space);

        let mut last_tex_ptr: *mut pyo3::ffi::PyObject = std::ptr::null_mut();
        let mut c_gpu_id = 0i32;
        let mut c_inv_tw = 1.0f32;
        let mut c_inv_th = 1.0f32;
        let mut c_def_sx = 0.0f32;
        let mut c_def_sy = 0.0f32;
        let mut c_def_sw = 0.0f32;
        let mut c_def_sh = 0.0f32;

        let mut i = start_i;
        while i < n {
            if self.has_texture[i] == 0 {
                i += 1;
                continue;
            }
            let sc = self.size[i];
            if sc <= 0.0 || self.tint[i * 4 + 3] == 0 {
                i += 1;
                continue;
            }
            let tex_ref = self.textures[i].bind(py);
            if tex_ref.is_none() {
                i += 1;
                continue;
            }
            if dst >= cap {
                break;
            }
            let tex_ptr = tex_ref.as_ptr();
            if tex_ptr != last_tex_ptr {
                let meta = match tex_meta_dict.get_item(tex_ref)? {
                    Some(m) => m,
                    None => {
                        let m = resolve_cb.call1((tex_ref,))?;
                        tex_meta_dict.set_item(tex_ref, &m)?;
                        m
                    }
                };
                let (gid, itw, ith, dsx, dsy, dsw, dsh) = parse_tex_meta(&meta)?;
                c_gpu_id = gid;
                c_inv_tw = itw;
                c_inv_th = ith;
                c_def_sx = dsx;
                c_def_sy = dsy;
                c_def_sw = dsw;
                c_def_sh = dsh;
                last_tex_ptr = tex_ptr;
            }

            let (sx, sy, sw, sh) = if self.has_source[i] != 0 {
                let s4 = i * 4;
                (
                    self.source_rect[s4],
                    self.source_rect[s4 + 1],
                    self.source_rect[s4 + 2],
                    self.source_rect[s4 + 3],
                )
            } else {
                (c_def_sx, c_def_sy, c_def_sw, c_def_sh)
            };

            let dw = sw.abs() * sc;
            let dh = sh.abs() * sc;
            fb.pos_xy[dst * 2] = self.pos_x[i];
            fb.pos_xy[dst * 2 + 1] = self.pos_y[i];
            fb.size_wh[dst * 2] = dw;
            fb.size_wh[dst * 2 + 1] = dh;
            fb.origin_xy[dst * 2] = if center_sprites { dw * 0.5 } else { 0.0 };
            fb.origin_xy[dst * 2 + 1] = if center_sprites { dh * 0.5 } else { 0.0 };
            fb.rotation_deg[dst] = self.rotation[i];
            fb.rgba[dst * 4..dst * 4 + 4].copy_from_slice(&self.tint[i * 4..i * 4 + 4]);
            fb.uv_rect[dst * 4] = sx * c_inv_tw;
            fb.uv_rect[dst * 4 + 1] = sy * c_inv_th;
            fb.uv_rect[dst * 4 + 2] = (sx + sw) * c_inv_tw;
            fb.uv_rect[dst * 4 + 3] = (sy + sh) * c_inv_th;
            fb.tex_id[dst] = c_gpu_id;
            fb.sort_key[dst] = sort_key;
            fb.layer[dst] = layer;
            fb.state_id[dst] = state_id;
            fb.pass_hash[dst] = pass_hash;
            fb.submit_index[dst] = submit_index_start + written as i32;
            fb.depth_sorted[dst] = depth_u8;
            fb.screen_space[dst] = screen_u8;
            dst += 1;
            written += 1;
            i += 1;
        }
        fb.count = dst;
        Ok((i, written))
    }

    // -----------------------------------------------------------------------
    // Explicit slot helpers (atlas remap / inspection)
    // -----------------------------------------------------------------------

    fn get_texture(&self, py: Python<'_>, idx: usize) -> PyResult<Py<PyAny>> {
        if idx >= self.capacity {
            return Err(PyIndexError::new_err("particle index out of range"));
        }
        Ok(self.textures[idx].clone_ref(py))
    }

    fn set_texture_at(&mut self, py: Python<'_>, idx: usize, tex: &Bound<'_, PyAny>) -> PyResult<()> {
        if idx >= self.capacity {
            return Err(PyIndexError::new_err("particle index out of range"));
        }
        self.textures[idx] = tex.clone().unbind();
        let _ = py;
        Ok(())
    }

    fn offset_source_rect_at(&mut self, idx: usize, dx: f32, dy: f32) -> PyResult<()> {
        if idx >= self.capacity {
            return Err(PyIndexError::new_err("particle index out of range"));
        }
        self.source_rect[idx * 4] += dx;
        self.source_rect[idx * 4 + 1] += dy;
        Ok(())
    }

    fn set_anim_texture_for_clip(
        &mut self,
        py: Python<'_>,
        n: usize,
        aid: i32,
        tex: &Bound<'_, PyAny>,
    ) {
        let end = n.min(self.capacity);
        for i in 0..end {
            if self.anim_id[i] == aid {
                self.textures[i] = tex.clone().unbind();
            }
        }
        let _ = py;
    }

    fn target_count(&self, tk: u8, a: usize, b: usize) -> PyResult<usize> {
        Ok(match tk {
            0 => 1,
            1 => b.saturating_sub(a),
            2 => {
                if a + 1 >= self.group_offsets.len() {
                    return Err(PyIndexError::new_err("behavior group slot out of range"));
                }
                self.group_offsets[a + 1] - self.group_offsets[a]
            }
            _ => return Err(PyValueError::new_err("invalid target kind")),
        })
    }

    fn first_index(&self, tk: u8, a: usize, b: usize) -> PyResult<Option<usize>> {
        Ok(match tk {
            0 => Some(a),
            1 => (a < b).then_some(a),
            2 => {
                if a + 1 >= self.group_offsets.len() {
                    return Err(PyIndexError::new_err("behavior group slot out of range"));
                }
                let gs = self.group_offsets[a];
                let ge = self.group_offsets[a + 1];
                (gs < ge).then(|| self.group_indices[gs] as usize)
            }
            _ => return Err(PyValueError::new_err("invalid target kind")),
        })
    }

    fn rand_uniform_scalar(&mut self, low: f64, high: f64) -> f64 {
        self.rng.uniform_f64(low, high)
    }

    fn rand_int_scalar(&mut self, low: i64, high: i64) -> i64 {
        self.rng.rand_int(low, high)
    }

    fn life_progress_at(&self, idx: usize) -> PyResult<f32> {
        if idx >= self.capacity {
            return Err(PyIndexError::new_err("particle index out of range"));
        }
        Ok(self.life_progress_raw(idx))
    }

    fn life_ratio_at(&self, idx: usize) -> PyResult<f32> {
        if idx >= self.capacity {
            return Err(PyIndexError::new_err("particle index out of range"));
        }
        Ok(1.0 - self.life_progress_raw(idx))
    }

    // -----------------------------------------------------------------------
    // Explicit batch mutation API for ParticleView
    // -----------------------------------------------------------------------

    fn set_pos(&mut self, tk: u8, a: usize, b: usize, x: f32, y: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.pos_x[i] = x; self.pos_y[i] = y; });
        Ok(())
    }

    fn add_pos(&mut self, tk: u8, a: usize, b: usize, dx: f32, dy: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.pos_x[i] += dx; self.pos_y[i] += dy; });
        Ok(())
    }

    fn set_vel(&mut self, tk: u8, a: usize, b: usize, vx: f32, vy: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_x[i] = vx; self.vel_y[i] = vy; });
        Ok(())
    }

    fn set_vel_x(&mut self, tk: u8, a: usize, b: usize, v: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_x[i] = v; });
        Ok(())
    }

    fn set_vel_y(&mut self, tk: u8, a: usize, b: usize, v: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_y[i] = v; });
        Ok(())
    }

    fn add_vel(&mut self, tk: u8, a: usize, b: usize, dvx: f32, dvy: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_x[i] += dvx; self.vel_y[i] += dvy; });
        Ok(())
    }

    fn add_vel_x(&mut self, tk: u8, a: usize, b: usize, dv: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_x[i] += dv; });
        Ok(())
    }

    fn add_vel_y(&mut self, tk: u8, a: usize, b: usize, dv: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_y[i] += dv; });
        Ok(())
    }

    fn mul_vel(&mut self, tk: u8, a: usize, b: usize, sx: f32, sy: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_x[i] *= sx; self.vel_y[i] *= sy; });
        Ok(())
    }

    fn set_acc(&mut self, tk: u8, a: usize, b: usize, ax: f32, ay: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.acc_x[i] = ax; self.acc_y[i] = ay; });
        Ok(())
    }

    fn set_acc_x(&mut self, tk: u8, a: usize, b: usize, ax: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.acc_x[i] = ax; });
        Ok(())
    }

    fn set_acc_y(&mut self, tk: u8, a: usize, b: usize, ay: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.acc_y[i] = ay; });
        Ok(())
    }

    fn set_vel_cap(&mut self, tk: u8, a: usize, b: usize, cx: f32, cy: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_cap_x[i] = cx; self.vel_cap_y[i] = cy; });
        Ok(())
    }

    fn set_vel_cap_x(&mut self, tk: u8, a: usize, b: usize, cx: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_cap_x[i] = cx; });
        Ok(())
    }

    fn set_vel_cap_y(&mut self, tk: u8, a: usize, b: usize, cy: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_cap_y[i] = cy; });
        Ok(())
    }

    fn set_drag(&mut self, tk: u8, a: usize, b: usize, nx: f32, ny: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.norm_x[i] = nx; self.norm_y[i] = ny; });
        Ok(())
    }

    fn set_norm_x(&mut self, tk: u8, a: usize, b: usize, nx: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.norm_x[i] = nx; });
        Ok(())
    }

    fn set_norm_y(&mut self, tk: u8, a: usize, b: usize, ny: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.norm_y[i] = ny; });
        Ok(())
    }

    fn set_bounce(&mut self, tk: u8, a: usize, b: usize, val: f32) -> PyResult<()> {
        let col = u8::from(val > 0.0);
        for_target!(self, tk, a, b, i => { self.bounce[i] = val; self.collides[i] = col; });
        Ok(())
    }

    fn set_collides(&mut self, tk: u8, a: usize, b: usize, flag: bool) -> PyResult<()> {
        let col = u8::from(flag);
        for_target!(self, tk, a, b, i => { self.collides[i] = col; });
        Ok(())
    }

    fn set_age(&mut self, tk: u8, a: usize, b: usize, val: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.age[i] = val; });
        Ok(())
    }

    fn set_lifetime(&mut self, tk: u8, a: usize, b: usize, val: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.lifetime[i] = val; });
        Ok(())
    }

    fn set_decay_rate(&mut self, tk: u8, a: usize, b: usize, val: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.decay_rate[i] = val; });
        Ok(())
    }

    fn set_size(&mut self, tk: u8, a: usize, b: usize, val: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.size[i] = val; });
        Ok(())
    }

    fn add_size(&mut self, tk: u8, a: usize, b: usize, delta: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.size[i] += delta; });
        Ok(())
    }

    fn mul_size(&mut self, tk: u8, a: usize, b: usize, scale: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.size[i] *= scale; });
        Ok(())
    }

    fn set_rotation(&mut self, tk: u8, a: usize, b: usize, deg: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.rotation[i] = deg; });
        Ok(())
    }

    fn add_rotation(&mut self, tk: u8, a: usize, b: usize, delta: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.rotation[i] += delta; });
        Ok(())
    }

    fn set_angular_velocity(&mut self, tk: u8, a: usize, b: usize, val: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.angular_velocity[i] = val; });
        Ok(())
    }

    fn set_tint(&mut self, tk: u8, a: usize, b: usize, r: f32, g: f32, bl: f32, al: f32) -> PyResult<()> {
        let rc = clamp_u8_f32(r);
        let gc = clamp_u8_f32(g);
        let bc = clamp_u8_f32(bl);
        let ac = clamp_u8_f32(al);
        for_target!(self, tk, a, b, i => {
            let d = i * 4;
            self.tint[d] = rc;
            self.tint[d + 1] = gc;
            self.tint[d + 2] = bc;
            self.tint[d + 3] = ac;
        });
        Ok(())
    }

    fn set_alpha(&mut self, tk: u8, a: usize, b: usize, alpha: f32) -> PyResult<()> {
        let ac = clamp_u8_f32(alpha);
        for_target!(self, tk, a, b, i => { self.tint[i * 4 + 3] = ac; });
        Ok(())
    }

    fn set_size_random(&mut self, tk: u8, a: usize, b: usize, lo: f32, hi: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.size[i] = self.rng.uniform_f32(lo, hi); });
        Ok(())
    }

    fn set_lifetime_random(&mut self, tk: u8, a: usize, b: usize, lo: f32, hi: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.lifetime[i] = self.rng.uniform_f32(lo, hi); });
        Ok(())
    }

    fn set_rotation_random(&mut self, tk: u8, a: usize, b: usize, lo: f32, hi: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.rotation[i] = self.rng.uniform_f32(lo, hi); });
        Ok(())
    }

    fn set_angular_velocity_random(&mut self, tk: u8, a: usize, b: usize, lo: f32, hi: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => {
            self.angular_velocity[i] = self.rng.uniform_f32(lo, hi);
        });
        Ok(())
    }

    fn set_vel_random(
        &mut self,
        tk: u8,
        a: usize,
        b: usize,
        vx_lo: f32,
        vx_hi: f32,
        vy_lo: f32,
        vy_hi: f32,
    ) -> PyResult<()> {
        for_target!(self, tk, a, b, i => {
            self.vel_x[i] = self.rng.uniform_f32(vx_lo, vx_hi);
            self.vel_y[i] = self.rng.uniform_f32(vy_lo, vy_hi);
        });
        Ok(())
    }

    fn add_vel_random(
        &mut self,
        tk: u8,
        a: usize,
        b: usize,
        dvx_lo: f32,
        dvx_hi: f32,
        dvy_lo: f32,
        dvy_hi: f32,
        scale: f32,
    ) -> PyResult<()> {
        for_target!(self, tk, a, b, i => {
            self.vel_x[i] += self.rng.uniform_f32(dvx_lo, dvx_hi) * scale;
            self.vel_y[i] += self.rng.uniform_f32(dvy_lo, dvy_hi) * scale;
        });
        Ok(())
    }

    fn add_vel_x_random(&mut self, tk: u8, a: usize, b: usize, lo: f32, hi: f32, scale: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_x[i] += self.rng.uniform_f32(lo, hi) * scale; });
        Ok(())
    }

    fn add_vel_y_random(&mut self, tk: u8, a: usize, b: usize, lo: f32, hi: f32, scale: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.vel_y[i] += self.rng.uniform_f32(lo, hi) * scale; });
        Ok(())
    }

    fn set_alpha_from_life(&mut self, tk: u8, a: usize, b: usize, max_alpha: f32, invert: bool) -> PyResult<()> {
        for_target!(self, tk, a, b, i => {
            let p = self.life_progress_raw(i);
            let t = if invert { 1.0 - p } else { p };
            self.tint[i * 4 + 3] = clamp_u8_f32(t * max_alpha);
        });
        Ok(())
    }

    fn lerp_size_by_life(&mut self, tk: u8, a: usize, b: usize, start_size: f32, end_size: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => {
            let t = self.life_progress_raw(i);
            self.size[i] = start_size + (end_size - start_size) * t;
        });
        Ok(())
    }

    fn lerp_tint_by_life(
        &mut self,
        tk: u8,
        a: usize,
        b: usize,
        sr: f32,
        sg: f32,
        sb: f32,
        sa: f32,
        er: f32,
        eg: f32,
        eb: f32,
        ea: f32,
    ) -> PyResult<()> {
        for_target!(self, tk, a, b, i => {
            let t = self.life_progress_raw(i);
            let d = i * 4;
            self.tint[d] = clamp_u8_f32(sr + (er - sr) * t);
            self.tint[d + 1] = clamp_u8_f32(sg + (eg - sg) * t);
            self.tint[d + 2] = clamp_u8_f32(sb + (eb - sb) * t);
            self.tint[d + 3] = clamp_u8_f32(sa + (ea - sa) * t);
        });
        Ok(())
    }

    fn set_anim_phase_random(&mut self, tk: u8, a: usize, b: usize, lo: f32, hi: f32) -> PyResult<()> {
        for_target!(self, tk, a, b, i => { self.anim_phase[i] = self.rng.uniform_f32(lo, hi); });
        Ok(())
    }

    fn set_texture(&mut self, py: Python<'_>, tk: u8, a: usize, b: usize, tex: &Bound<'_, PyAny>) -> PyResult<()> {
        let is_none = tex.is_none();
        for_target!(self, tk, a, b, i => {
            self.anim_id[i] = 0;
            if is_none {
                self.textures[i] = py.None();
                self.has_texture[i] = 0;
                self.has_source[i] = 0;
            } else {
                self.textures[i] = tex.clone().unbind();
                self.has_texture[i] = 1;
            }
        });
        Ok(())
    }

    fn set_source_rect(
        &mut self,
        tk: u8,
        a: usize,
        b: usize,
        rect: Option<(f32, f32, f32, f32)>,
    ) -> PyResult<()> {
        for_target!(self, tk, a, b, i => {
            self.anim_id[i] = 0;
            let d = i * 4;
            if let Some((rx, ry, rw, rh)) = rect {
                self.has_source[i] = 1;
                self.source_rect[d] = rx;
                self.source_rect[d + 1] = ry;
                self.source_rect[d + 2] = rw;
                self.source_rect[d + 3] = rh;
            } else {
                self.has_source[i] = 0;
                self.source_rect[d] = 0.0;
                self.source_rect[d + 1] = 0.0;
                self.source_rect[d + 2] = 0.0;
                self.source_rect[d + 3] = 0.0;
            }
        });
        Ok(())
    }

    fn set_asset_handle(&mut self, py: Python<'_>, tk: u8, a: usize, b: usize, tex: &Bound<'_, PyAny>) -> PyResult<()> {
        for_target!(self, tk, a, b, i => {
            self.textures[i] = tex.clone().unbind();
            self.has_texture[i] = 1;
            self.has_source[i] = 0;
            self.anim_id[i] = 0;
        });
        let _ = py;
        Ok(())
    }

    fn bind_animation(
        &mut self,
        py: Python<'_>,
        tk: u8,
        a: usize,
        b: usize,
        first_frame: &Bound<'_, PyAny>,
        clip_id: i32,
        fps: f32,
        loop_anim: bool,
        phase: f32,
        phase_range: Option<(f32, f32)>,
    ) -> PyResult<()> {
        let lp = u8::from(loop_anim);
        for_target!(self, tk, a, b, i => {
            self.textures[i] = first_frame.clone().unbind();
            self.has_texture[i] = 1;
            self.has_source[i] = 1;
            self.anim_id[i] = clip_id;
            self.anim_fps[i] = fps;
            self.anim_loop[i] = lp;
            self.anim_phase[i] = match phase_range {
                Some((lo, hi)) => self.rng.uniform_f32(lo, hi),
                None => phase,
            };
        });
        let _ = py;
        Ok(())
    }

    // Read-only SoA column views
    #[getter]
    fn pos_x(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_POS_X) }
    #[getter]
    fn pos_y(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_POS_Y) }
    #[getter]
    fn vel_x(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_VEL_X) }
    #[getter]
    fn vel_y(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_VEL_Y) }
    #[getter]
    fn age(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_AGE) }
    #[getter]
    fn lifetime(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_LIFETIME) }
    #[getter]
    fn decay_rate(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_DECAY_RATE) }
    #[getter]
    fn size(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_SIZE) }
    #[getter]
    fn rotation(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_ROTATION) }
    #[getter]
    fn angular_velocity(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_ANGULAR_VEL) }
    #[getter]
    fn tint(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_TINT) }
    #[getter]
    fn acc_x(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_ACC_X) }
    #[getter]
    fn acc_y(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_ACC_Y) }
    #[getter]
    fn vel_cap_x(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_VEL_CAP_X) }
    #[getter]
    fn vel_cap_y(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_VEL_CAP_Y) }
    #[getter]
    fn norm_x(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_NORM_X) }
    #[getter]
    fn norm_y(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_NORM_Y) }
    #[getter]
    fn bounce(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_BOUNCE) }
    #[getter]
    fn collides(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_COLLIDES) }
    #[getter]
    fn behavior_id(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_BEHAVIOR_ID) }
    #[getter]
    fn has_texture(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_HAS_TEXTURE) }
    #[getter]
    fn source_rect(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_SOURCE_RECT) }
    #[getter]
    fn has_source(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_HAS_SOURCE) }
    #[getter]
    fn anim_id(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_ANIM_ID) }
    #[getter]
    fn anim_fps(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_ANIM_FPS) }
    #[getter]
    fn anim_loop(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_ANIM_LOOP) }
    #[getter]
    fn anim_phase(slf: Py<Self>) -> NativeArrayView { make_view(slf, P_ANIM_PHASE) }
}

#[pyfunction]
fn version() -> &'static str {
    "1.1.0-particle"
}

pub fn init_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeParticlePool>()?;
    m.add_function(wrap_pyfunction!(version, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn apply_drag_reduces_velocity_without_overshooting_zero() {
        assert_eq!(apply_drag(10.0, 3.0), 7.0);
        assert_eq!(apply_drag(-10.0, 3.0), -7.0);
        assert_eq!(apply_drag(2.0, 5.0), 0.0);
        assert_eq!(apply_drag(-2.0, 5.0), 0.0);
        assert_eq!(apply_drag(4.0, 0.0), 4.0);
        assert_eq!(apply_drag(4.0, -1.0), 4.0);
        assert_eq!(apply_drag(0.0, 5.0), 0.0);
    }

    #[test]
    fn clamp_u8_f32_clamps_bounds() {
        assert_eq!(clamp_u8_f32(-10.0), 0);
        assert_eq!(clamp_u8_f32(0.0), 0);
        assert_eq!(clamp_u8_f32(127.9), 127);
        assert_eq!(clamp_u8_f32(255.0), 255);
        assert_eq!(clamp_u8_f32(999.0), 255);
    }

    #[test]
    fn grid_is_solid_checks_bounds_and_cell_occupancy() {
        // 3x2 grid at origin (1, 2), tile size 16 (inv_ts = 1/16)
        let grid = [0_u8, 1, 0, 1, 0, 1];
        let inv = 1.0_f32 / 16.0;
        assert_eq!(grid_is_solid(&grid, 1, 2, 3, 2, inv, 16.0, 32.0), None);
        assert_eq!(grid_is_solid(&grid, 1, 2, 3, 2, inv, 32.0, 32.0), Some((2, 2)));
        assert_eq!(grid_is_solid(&grid, 1, 2, 3, 2, inv, 16.0, 48.0), Some((1, 3)));
        // Out of bounds
        assert_eq!(grid_is_solid(&grid, 1, 2, 3, 2, inv, 0.0, 32.0), None);
        assert_eq!(grid_is_solid(&grid, 1, 2, 3, 2, inv, 80.0, 32.0), None);
    }
}
