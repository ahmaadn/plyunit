//! `plyunit._native.physics` — Native Rust 2D physics world powered by `rapier2d`.
//!
//! Compiled only when the optional Cargo feature `rapier` is enabled
//! (`./scripts/build_native_wsl.sh --rapier`).

use std::collections::{HashMap, HashSet};
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::sync::Mutex;
use std::time::Instant;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use rapier2d::parry::query::{ShapeCastOptions, intersection_test};
use rapier2d::parry::shape::ConvexPolygon;
use rapier2d::pipeline::ModifiableContacts;
use rapier2d::prelude::*;

use crate::buffer::NativeBuffer;
use crate::transform::NativeTransformStore;

const RAD_TO_DEG: f32 = 180.0 / std::f32::consts::PI;
const DEG_TO_RAD: f32 = std::f32::consts::PI / 180.0;

// Shape kind tags passed from Python
const SHAPE_CIRCLE: u8 = 0;
const SHAPE_BOX: u8 = 1;
const SHAPE_SEGMENT: u8 = 2;
const SHAPE_POLYGON: u8 = 3;

// Body kind tags
const BODY_DYNAMIC: u8 = 0;
const BODY_KINEMATIC: u8 = 1;
const BODY_STATIC: u8 = 2;
const BODY_AREA: u8 = 3;

// Collider user_data bit layout (128 bits):
//   bits   0..32 : owner handle (u32)
//   bits  32..64 : collision layer (u32)
//   bits  64..96 : collision mask (u32)
//   bits  96..112: collision group (u16, 0 = none)
//   bits 112..128: flags (bit 0 = is_one_way, bit 1 = is_static, bit 2 = is_area, bit 3 = is_sensor)
const FLAG_ONE_WAY: u16 = 1 << 0;
const FLAG_STATIC: u16 = 1 << 1;
const FLAG_AREA: u16 = 1 << 2;
const FLAG_SENSOR: u16 = 1 << 3;

const ONE_WAY_ALLOWED_ANGLE: f32 = std::f32::consts::FRAC_PI_3;
const CONTACT_CONFIGURATION_UNKNOWN: u32 = 0;
const CONTACT_CURRENTLY_ALLOWED: u32 = 1;
const CONTACT_CURRENTLY_FORBIDDEN: u32 = 2;

#[inline]
fn require_finite(value: f32, name: &str) -> PyResult<f32> {
    if !value.is_finite() {
        return Err(PyValueError::new_err(format!(
            "{name} must be finite, got {value}"
        )));
    }
    Ok(value)
}

#[inline]
fn require_positive_finite(value: f32, name: &str) -> PyResult<f32> {
    require_finite(value, name)?;
    if value <= 0.0 {
        return Err(PyValueError::new_err(format!(
            "{name} must be > 0, got {value}"
        )));
    }
    Ok(value)
}

#[inline]
fn require_non_negative_finite(value: f32, name: &str) -> PyResult<f32> {
    require_finite(value, name)?;
    if value < 0.0 {
        return Err(PyValueError::new_err(format!(
            "{name} must be >= 0, got {value}"
        )));
    }
    Ok(value)
}

#[inline]
fn require_damping_factor(value: f32, name: &str) -> PyResult<f32> {
    require_finite(value, name)?;
    if !(0.0..=1.0).contains(&value) {
        return Err(PyValueError::new_err(format!(
            "{name} must be in [0, 1], got {value}"
        )));
    }
    Ok(value)
}

#[inline]
fn require_group_u16(group: i32) -> PyResult<u16> {
    if !(0..=u16::MAX as i32).contains(&group) {
        return Err(PyValueError::new_err(format!(
            "CollisionFilter group must be in [0, 65535], got {group}"
        )));
    }
    Ok(group as u16)
}

#[inline]
fn parse_combine_rule(tag: u8, name: &str) -> PyResult<CoefficientCombineRule> {
    match tag {
        0 => Ok(CoefficientCombineRule::Average),
        1 => Ok(CoefficientCombineRule::Min),
        2 => Ok(CoefficientCombineRule::Max),
        3 => Ok(CoefficientCombineRule::Multiply),
        4 => Ok(CoefficientCombineRule::ClampedSum),
        5 => Ok(CoefficientCombineRule::GeometricMean),
        _ => Err(PyValueError::new_err(format!(
            "Unknown {name} combine rule tag: {tag}"
        ))),
    }
}

#[inline]
fn pack_user_data(
    handle: u32,
    layer: u32,
    mask: u32,
    group: u16,
    flags: u16,
) -> u128 {
    (handle as u128)
        | ((layer as u128) << 32)
        | ((mask as u128) << 64)
        | ((group as u128) << 96)
        | ((flags as u128) << 112)
}

#[inline]
fn unpack_handle(ud: u128) -> u32 {
    ud as u32
}

#[inline]
fn unpack_layer(ud: u128) -> u32 {
    (ud >> 32) as u32
}

#[inline]
fn unpack_mask(ud: u128) -> u32 {
    (ud >> 64) as u32
}

#[inline]
fn unpack_group(ud: u128) -> u16 {
    (ud >> 96) as u16
}

#[inline]
fn unpack_flags(ud: u128) -> u16 {
    (ud >> 112) as u16
}

#[inline]
fn filters_can_collide(ud_a: u128, ud_b: u128) -> bool {
    let ga = unpack_group(ud_a);
    let gb = unpack_group(ud_b);
    if ga != 0 && ga == gb {
        return false;
    }
    let la = unpack_layer(ud_a);
    let ma = unpack_mask(ud_a);
    let lb = unpack_layer(ud_b);
    let mb = unpack_mask(ud_b);
    ((la & mb) != 0) || ((lb & ma) != 0)
}

#[inline]
fn query_filter_matches(ud: u128, layer: u32, mask: u32, group: u16) -> bool {
    let cg = unpack_group(ud);
    if group != 0 && group == cg {
        return false;
    }
    let cl = unpack_layer(ud);
    let cm = unpack_mask(ud);
    ((cl & mask) != 0) || ((layer & cm) != 0)
}

#[inline]
fn one_way_contact_allowed(local_n1: Vector, local_n2: Vector, f1: u16, f2: u16) -> bool {
    let cang = ONE_WAY_ALLOWED_ANGLE.cos();
    let up = Vector::new(0.0, -1.0);
    let c1_ok = (f1 & FLAG_ONE_WAY) == 0 || local_n1.dot(up) >= cang;
    let c2_ok = (f2 & FLAG_ONE_WAY) == 0 || local_n2.dot(up) >= cang;
    c1_ok && c2_ok
}

struct PlyunitHooks;

impl PhysicsHooks for PlyunitHooks {
    fn filter_contact_pair(&self, context: &PairFilterContext) -> Option<SolverFlags> {
        let co1 = context.colliders.get(context.collider1)?;
        let co2 = context.colliders.get(context.collider2)?;
        if !filters_can_collide(co1.user_data, co2.user_data) {
            return None;
        }
        Some(SolverFlags::COMPUTE_RIGID_IMPULSES)
    }

    fn filter_intersection_pair(&self, context: &PairFilterContext) -> bool {
        let Some(co1) = context.colliders.get(context.collider1) else {
            return false;
        };
        let Some(co2) = context.colliders.get(context.collider2) else {
            return false;
        };
        filters_can_collide(co1.user_data, co2.user_data)
    }

    fn modify_solver_contacts(&self, context: &mut ContactModificationContext) {
        let Some(co1) = context.colliders.get(context.collider1) else {
            return;
        };
        let Some(co2) = context.colliders.get(context.collider2) else {
            return;
        };
        let f1 = unpack_flags(co1.user_data);
        let f2 = unpack_flags(co2.user_data);
        let c1_ow = (f1 & FLAG_ONE_WAY) != 0;
        let c2_ow = (f2 & FLAG_ONE_WAY) != 0;
        if !c1_ow && !c2_ow {
            return;
        }
        // Only collider1 one-way: delegate directly to Rapier's rotation-aware helper.
        if c1_ow && !c2_ow {
            context.update_as_oneway_platform(Vector::new(0.0, -1.0), ONE_WAY_ALLOWED_ANGLE);
            return;
        }
        // Mirrored 3-state machine for collider2 (or both colliders) one-way in Y-down local space.
        if let ModifiableContacts::Rigid(ref mut rigid) = context.contacts {
            let contact_is_ok =
                one_way_contact_allowed(rigid.manifold.local_n1, rigid.manifold.local_n2, f1, f2);
            match *rigid.user_data {
                CONTACT_CONFIGURATION_UNKNOWN => {
                    if contact_is_ok {
                        *rigid.user_data = CONTACT_CURRENTLY_ALLOWED;
                    } else {
                        rigid.solver_contacts.clear();
                        let n_len_sq = if c2_ow {
                            rigid.manifold.local_n2.length_squared()
                        } else {
                            rigid.manifold.local_n1.length_squared()
                        };
                        if n_len_sq > 0.1 {
                            *rigid.user_data = CONTACT_CURRENTLY_FORBIDDEN;
                        }
                    }
                }
                CONTACT_CURRENTLY_FORBIDDEN => {
                    if contact_is_ok && rigid.solver_contacts.iter().all(|c| c.dist > 0.0) {
                        *rigid.user_data = CONTACT_CURRENTLY_ALLOWED;
                    } else {
                        rigid.solver_contacts.clear();
                    }
                }
                CONTACT_CURRENTLY_ALLOWED => {
                    if rigid.solver_contacts.is_empty() {
                        *rigid.user_data = CONTACT_CONFIGURATION_UNKNOWN;
                    }
                }
                _ => {
                    *rigid.user_data = CONTACT_CONFIGURATION_UNKNOWN;
                }
            }
        }
    }
}

/// Raw collision/overlap event recorded in pure Rust during `PhysicsPipeline::step`.
/// Tuple returned to Python:
/// `(started: bool, is_sensor: bool, handle_a: u32, handle_b: u32, nx: f32, ny: f32, px: f32, py: f32, impulse: f32)`
type RawEvent = (bool, bool, u32, u32, f32, f32, f32, f32, f32);

struct PlyunitEventCollector<'a> {
    collider_meta: &'a HashMap<ColliderHandle, (u32, u16)>,
    suppressed_one_way: &'a Mutex<HashSet<(u32, u32)>>,
    events: Mutex<Vec<RawEvent>>,
}

impl<'a> PlyunitEventCollector<'a> {
    fn new(
        collider_meta: &'a HashMap<ColliderHandle, (u32, u16)>,
        suppressed_one_way: &'a Mutex<HashSet<(u32, u32)>>,
    ) -> Self {
        Self {
            collider_meta,
            suppressed_one_way,
            events: Mutex::new(Vec::new()),
        }
    }

    fn into_events(self) -> Vec<RawEvent> {
        self.events.into_inner().unwrap_or_default()
    }

    fn resolve_meta(&self, colliders: &ColliderSet, h: ColliderHandle) -> Option<(u32, u16)> {
        if let Some(c) = colliders.get(h) {
            return Some((unpack_handle(c.user_data), unpack_flags(c.user_data)));
        }
        self.collider_meta.get(&h).copied()
    }
}

impl EventHandler for PlyunitEventCollector<'_> {
    fn handle_collision_event(
        &self,
        bodies: &RigidBodySet,
        colliders: &ColliderSet,
        event: CollisionEvent,
        contact_pair: Option<&ContactPair>,
    ) {
        let (started, h1, h2, flags) = match event {
            CollisionEvent::Started(h1, h2, flags) => (true, h1, h2, flags),
            CollisionEvent::Stopped(h1, h2, flags) => (false, h1, h2, flags),
        };
        let Some((id_a, flags_a)) = self.resolve_meta(colliders, h1) else {
            return;
        };
        let Some((id_b, flags_b)) = self.resolve_meta(colliders, h2) else {
            return;
        };
        let is_sensor = flags.contains(CollisionEventFlags::SENSOR)
            || (flags_a & FLAG_SENSOR) != 0
            || (flags_b & FLAG_SENSOR) != 0;

        if !is_sensor && ((flags_a | flags_b) & FLAG_ONE_WAY) != 0 {
            let pair_key = (id_a.min(id_b), id_a.max(id_b));
            if started {
                let mut suppress = self
                    .suppressed_one_way
                    .lock()
                    .map(|s| s.contains(&pair_key))
                    .unwrap_or(false);
                if !suppress {
                    if let Some(pair) = contact_pair {
                        let manifolds = pair.manifolds();
                        let all_suppressed = !manifolds.is_empty()
                            && manifolds.iter().all(|m| {
                                m.data.user_data == CONTACT_CURRENTLY_FORBIDDEN
                                    || !one_way_contact_allowed(
                                        m.local_n1, m.local_n2, flags_a, flags_b,
                                    )
                            });
                        if all_suppressed {
                            suppress = true;
                        }
                    }
                }
                if !suppress {
                    if let (Some(c1), Some(c2)) = (colliders.get(h1), colliders.get(h2)) {
                        let v1 = c1
                            .parent()
                            .and_then(|rb_h| bodies.get(rb_h))
                            .map(|rb| rb.linvel())
                            .unwrap_or(Vector::ZERO);
                        let v2 = c2
                            .parent()
                            .and_then(|rb_h| bodies.get(rb_h))
                            .map(|rb| rb.linvel())
                            .unwrap_or(Vector::ZERO);
                        if (flags_a & FLAG_ONE_WAY) != 0 {
                            let up1 = c1.position().rotation * Vector::new(0.0, -1.0);
                            if (v2 - v1).dot(up1) > 1e-3 {
                                suppress = true;
                            }
                        }
                        if !suppress && (flags_b & FLAG_ONE_WAY) != 0 {
                            let up2 = c2.position().rotation * Vector::new(0.0, -1.0);
                            if (v1 - v2).dot(up2) > 1e-3 {
                                suppress = true;
                            }
                        }
                    }
                }
                if suppress {
                    if let Ok(mut sup) = self.suppressed_one_way.lock() {
                        sup.insert(pair_key);
                    }
                    return;
                }
            } else if let Ok(mut sup) = self.suppressed_one_way.lock() {
                if sup.remove(&pair_key) {
                    return;
                }
            }
        }

        let (mut nx, mut ny, mut px, mut py, mut impulse) = (0.0_f32, 0.0_f32, 0.0_f32, 0.0_f32, 0.0_f32);
        if started && !is_sensor {
            if let Some(pair) = contact_pair {
                if let Some(manifold) = pair.manifolds().first() {
                    nx = manifold.data.normal.x;
                    ny = manifold.data.normal.y;
                    if let Some(pt) = manifold.points.first() {
                        if let Some(c1) = colliders.get(h1) {
                            let world_pt = *c1.position() * pt.local_p1;
                            px = world_pt.x;
                            py = world_pt.y;
                        }
                        impulse = pt.data.impulse.abs();
                    }
                }
            }
        }
        if let Ok(mut guard) = self.events.lock() {
            guard.push((started, is_sensor, id_a, id_b, nx, ny, px, py, impulse));
        }
    }

    fn handle_contact_force_event(
        &self,
        _dt: Real,
        _bodies: &RigidBodySet,
        _colliders: &ColliderSet,
        _contact_pair: &ContactPair,
        _total_force_magnitude: Real,
    ) {
    }

    fn handle_soft_body_tear_event(
        &self,
        _soft_bodies: &SoftBodySet,
        _event: &SoftBodyTearEvent,
    ) {
    }
}

struct BodyEntry {
    rb_handle: RigidBodyHandle,
    colliders: Vec<ColliderHandle>,
    kind: u8,
    x: f32,
    y: f32,
    angle_deg: f32,
    prev_x: f32,
    prev_y: f32,
    prev_angle_deg: f32,
}

/// Compact 11-tuple shape specification passed from Python (PyO3 supports tuples up to arity 12).
type ShapeSpec = (
    u8,                              // kind
    (f32, f32),                      // offset (ox, oy)
    (f32, f32, f32, f32, f32),       // params (p0, p1, p2, p3, p4)
    Option<Vec<(f32, f32)>>,         // polygon vertices
    bool,                            // is_sensor
    f32,                             // friction
    f32,                             // elasticity
    (u32, u32, i32),                 // filter (layer, mask, group)
    bool,                            // is_one_way
    u8,                              // friction_combine
    u8,                              // restitution_combine
);

fn segments_intersect_strict(a: Vector, b: Vector, c: Vector, d: Vector) -> bool {
    let orient = |p: Vector, q: Vector, r: Vector| -> f32 {
        (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x)
    };
    let o1 = orient(a, b, c);
    let o2 = orient(a, b, d);
    let o3 = orient(c, d, a);
    let o4 = orient(c, d, b);
    (o1 * o2 < -1e-6) && (o3 * o4 < -1e-6)
}

fn validate_and_normalize_convex_polygon(verts: &[(f32, f32)]) -> PyResult<Vec<Vector>> {
    if verts.len() < 3 {
        return Err(PyValueError::new_err(
            "PolygonShape needs at least 3 vertices",
        ));
    }
    let mut cleaned: Vec<Vector> = Vec::with_capacity(verts.len());
    for &(vx, vy) in verts {
        let fx = require_finite(vx, "PolygonShape vertex x")?;
        let fy = require_finite(vy, "PolygonShape vertex y")?;
        let p = Vector::new(fx, fy);
        if let Some(&prev) = cleaned.last() {
            if (p - prev).length_squared() <= 1e-10 {
                continue;
            }
        }
        cleaned.push(p);
    }
    while cleaned.len() >= 2 {
        if (cleaned[cleaned.len() - 1] - cleaned[0]).length_squared() <= 1e-10 {
            cleaned.pop();
        } else {
            break;
        }
    }
    if cleaned.len() < 3 {
        return Err(PyValueError::new_err(
            "PolygonShape needs at least 3 distinct vertices",
        ));
    }
    // Reject non-adjacent duplicate vertices (figure-8 / pinched polygons).
    for i in 0..cleaned.len() {
        for j in (i + 1)..cleaned.len() {
            if (cleaned[i] - cleaned[j]).length_squared() <= 1e-10 {
                return Err(PyValueError::new_err(
                    "PolygonShape contains duplicate non-adjacent vertices",
                ));
            }
        }
    }

    let n = cleaned.len();
    let mut area2 = 0.0_f32;
    for i in 0..n {
        let a = cleaned[i];
        let b = cleaned[(i + 1) % n];
        area2 += a.x * b.y - b.x * a.y;
    }
    if area2.abs() <= 1e-5 {
        return Err(PyValueError::new_err(
            "PolygonShape vertices are collinear or degenerate",
        ));
    }
    if area2 < 0.0 {
        cleaned.reverse();
    }

    // Check strict convexity and reject self-intersecting rings.
    let mut turn_sum = 0.0_f32;
    for i in 0..n {
        let p0 = cleaned[i];
        let p1 = cleaned[(i + 1) % n];
        let p2 = cleaned[(i + 2) % n];
        let e1 = p1 - p0;
        let e2 = p2 - p1;
        let len1 = e1.length();
        let len2 = e2.length();
        if len1 <= 1e-6 || len2 <= 1e-6 {
            return Err(PyValueError::new_err(
                "PolygonShape contains degenerate edge",
            ));
        }
        let cross = e1.x * e2.y - e1.y * e2.x;
        let dot = e1.x * e2.x + e1.y * e2.y;
        if cross < -1e-4 * len1 * len2 {
            return Err(PyValueError::new_err(
                "PolygonShape must be convex (concave vertex detected); compose separate convex shapes instead",
            ));
        }
        turn_sum += cross.atan2(dot);
    }
    if (turn_sum - std::f32::consts::TAU).abs() > 0.15 {
        return Err(PyValueError::new_err(
            "PolygonShape must be simple and non-self-intersecting",
        ));
    }
    for i in 0..n {
        let a = cleaned[i];
        let b = cleaned[(i + 1) % n];
        for j in (i + 2)..n {
            if i == 0 && j == n - 1 {
                continue;
            }
            let c = cleaned[j];
            let d = cleaned[(j + 1) % n];
            if segments_intersect_strict(a, b, c, d) {
                return Err(PyValueError::new_err(
                    "PolygonShape edges must not self-intersect",
                ));
            }
        }
    }
    Ok(cleaned)
}

fn shape_area(
    kind: u8,
    p0: f32,
    p1: f32,
    p2: f32,
    p3: f32,
    p4: f32,
    vertices: Option<&[(f32, f32)]>,
) -> f32 {
    match kind {
        SHAPE_CIRCLE => std::f32::consts::PI * p0 * p0,
        SHAPE_BOX => (p0 * p1).max(1e-6),
        SHAPE_SEGMENT => {
            let len = (p2 - p0).hypot(p3 - p1);
            if p4 > 0.0 {
                (2.0 * p4 * len + std::f32::consts::PI * p4 * p4).max(1e-6)
            } else {
                len.max(1e-6)
            }
        }
        SHAPE_POLYGON => {
            let Some(verts) = vertices else {
                return 1.0;
            };
            let mut area2 = 0.0_f32;
            let n = verts.len();
            for i in 0..n {
                let (ax, ay) = verts[i];
                let (bx, by) = verts[(i + 1) % n];
                area2 += ax * by - bx * ay;
            }
            (area2.abs() * 0.5).max(1e-6)
        }
        _ => 1.0,
    }
}

fn build_shared_shape(
    kind: u8,
    p0: f32,
    p1: f32,
    p2: f32,
    p3: f32,
    p4: f32,
    vertices: Option<&[(f32, f32)]>,
) -> PyResult<SharedShape> {
    match kind {
        SHAPE_CIRCLE => {
            let radius = require_positive_finite(p0, "CircleShape radius")?;
            Ok(SharedShape::ball(radius))
        }
        SHAPE_BOX => {
            let w = require_positive_finite(p0, "BoxShape width")?;
            let h = require_positive_finite(p1, "BoxShape height")?;
            let r = require_non_negative_finite(p2, "BoxShape radius")?;
            let hw = w * 0.5;
            let hh = h * 0.5;
            let max_r = hw.min(hh);
            if r > max_r + 1e-6 {
                return Err(PyValueError::new_err(format!(
                    "BoxShape radius ({r}) must be <= min(width, height) / 2 ({max_r})"
                )));
            }
            if r <= 0.0 {
                return Ok(SharedShape::cuboid(hw, hh));
            }
            let clamped_r = r.min(max_r);
            let ix = (hw - clamped_r).max(0.0);
            let iy = (hh - clamped_r).max(0.0);
            if ix <= 1e-6 && iy <= 1e-6 {
                Ok(SharedShape::ball(clamped_r))
            } else if ix <= 1e-6 {
                Ok(SharedShape::capsule_y(iy, clamped_r))
            } else if iy <= 1e-6 {
                Ok(SharedShape::capsule_x(ix, clamped_r))
            } else {
                Ok(SharedShape::round_cuboid(ix, iy, clamped_r))
            }
        }
        SHAPE_SEGMENT => {
            let ax = require_finite(p0, "SegmentShape a.x")?;
            let ay = require_finite(p1, "SegmentShape a.y")?;
            let bx = require_finite(p2, "SegmentShape b.x")?;
            let by = require_finite(p3, "SegmentShape b.y")?;
            let radius = require_non_negative_finite(p4, "SegmentShape radius")?;
            if (bx - ax).hypot(by - ay) <= 1e-6 {
                return Err(PyValueError::new_err(
                    "SegmentShape endpoints must not be identical (zero length)",
                ));
            }
            let a = Vector::new(ax, ay);
            let b = Vector::new(bx, by);
            if radius > 0.0 {
                Ok(SharedShape::capsule(a, b, radius))
            } else {
                Ok(SharedShape::segment(a, b))
            }
        }
        SHAPE_POLYGON => {
            let verts = vertices.ok_or_else(|| {
                PyValueError::new_err("PolygonShape requires vertices")
            })?;
            let pts = validate_and_normalize_convex_polygon(verts)?;
            let built = catch_unwind(AssertUnwindSafe(|| {
                ConvexPolygon::from_convex_polyline(pts)
            }))
            .map_err(|_| {
                PyValueError::new_err("PolygonShape vertices failed convex polygon construction")
            })?;
            let poly = built.ok_or_else(|| {
                PyValueError::new_err("PolygonShape vertices could not form a valid convex polygon")
            })?;
            Ok(SharedShape::new(poly))
        }
        _ => Err(PyValueError::new_err(format!("Unknown shape kind: {kind}"))),
    }
}

fn build_collider(
    spec: &ShapeSpec,
    owner_handle: u32,
    body_kind: u8,
    shape_mass: Option<f32>,
) -> PyResult<Collider> {
    let &(
        kind,
        (ox, oy),
        (p0, p1, p2, p3, p4),
        ref vertices,
        is_sensor,
        friction,
        elasticity,
        (layer, mask, group),
        is_one_way,
        friction_combine_tag,
        restitution_combine_tag,
    ) = spec;

    require_finite(ox, "shape offset.x")?;
    require_finite(oy, "shape offset.y")?;
    require_non_negative_finite(friction, "shape friction")?;
    require_non_negative_finite(elasticity, "shape elasticity")?;
    let group_u16 = require_group_u16(group)?;
    let friction_combine = parse_combine_rule(friction_combine_tag, "friction")?;
    let restitution_combine = parse_combine_rule(restitution_combine_tag, "restitution")?;

    let shape = build_shared_shape(kind, p0, p1, p2, p3, p4, vertices.as_deref())?;
    let effective_sensor = is_sensor || body_kind == BODY_AREA;

    let mut flags: u16 = 0;
    if is_one_way {
        flags |= FLAG_ONE_WAY;
    }
    if body_kind == BODY_STATIC {
        flags |= FLAG_STATIC;
    }
    if body_kind == BODY_AREA {
        flags |= FLAG_AREA;
    }
    if effective_sensor {
        flags |= FLAG_SENSOR;
    }

    let mut hooks = ActiveHooks::FILTER_CONTACT_PAIRS | ActiveHooks::FILTER_INTERSECTION_PAIR;
    if is_one_way {
        hooks |= ActiveHooks::MODIFY_SOLVER_CONTACTS;
    }

    let mut builder = ColliderBuilder::new(shape)
        .translation(Vector::new(ox, oy))
        .sensor(effective_sensor)
        .friction(friction)
        .friction_combine_rule(friction_combine)
        .restitution(elasticity)
        .restitution_combine_rule(restitution_combine)
        .collision_groups(InteractionGroups::all())
        .solver_groups(InteractionGroups::all())
        .active_hooks(hooks)
        .active_events(ActiveEvents::COLLISION_EVENTS)
        .active_collision_types(
            ActiveCollisionTypes::default()
                | ActiveCollisionTypes::KINEMATIC_KINEMATIC
                | ActiveCollisionTypes::KINEMATIC_FIXED,
        )
        .user_data(pack_user_data(owner_handle, layer, mask, group_u16, flags));

    if let Some(m) = shape_mass {
        if !effective_sensor {
            builder = builder.mass(m.max(1e-6));
        }
    }
    Ok(builder.build())
}

fn build_colliders_atomic(
    specs: &[ShapeSpec],
    owner_handle: u32,
    body_kind: u8,
    total_mass: f32,
) -> PyResult<Vec<Collider>> {
    let solid_areas: Vec<Option<f32>> = specs
        .iter()
        .map(|s| {
            let effective_sensor = s.4 || body_kind == BODY_AREA;
            if body_kind == BODY_DYNAMIC && !effective_sensor {
                Some(shape_area(
                    s.0,
                    s.2.0,
                    s.2.1,
                    s.2.2,
                    s.2.3,
                    s.2.4,
                    s.3.as_deref(),
                ))
            } else {
                None
            }
        })
        .collect();
    let solid_count = solid_areas.iter().filter(|a| a.is_some()).count();
    let total_area: f32 = solid_areas.iter().filter_map(|&a| a).sum();

    let mut out = Vec::with_capacity(specs.len());
    for (spec, area_opt) in specs.iter().zip(solid_areas.into_iter()) {
        let shape_mass = area_opt.map(|area| {
            if total_area > 1e-8 {
                total_mass * (area / total_area)
            } else {
                total_mass / (solid_count.max(1) as f32)
            }
        });
        out.push(build_collider(spec, owner_handle, body_kind, shape_mass)?);
    }
    Ok(out)
}

struct StoreSyncLists {
    kinematics: Vec<(u32, u32)>,
    kin_index: HashMap<u32, usize>,
    dynamics: Vec<(u32, u32)>,
    dyn_index: HashMap<u32, usize>,
}

impl StoreSyncLists {
    fn new() -> Self {
        Self {
            kinematics: Vec::new(),
            kin_index: HashMap::new(),
            dynamics: Vec::new(),
            dyn_index: HashMap::new(),
        }
    }

    fn insert(&mut self, handle: u32, slot_id: u32, is_dynamic: bool) {
        let (vec, idx_map) = if is_dynamic {
            (&mut self.dynamics, &mut self.dyn_index)
        } else {
            (&mut self.kinematics, &mut self.kin_index)
        };
        if let Some(&pos) = idx_map.get(&handle) {
            vec[pos].1 = slot_id;
        } else {
            idx_map.insert(handle, vec.len());
            vec.push((handle, slot_id));
        }
    }

    fn remove(&mut self, handle: u32, is_dynamic: bool) {
        let (vec, idx_map) = if is_dynamic {
            (&mut self.dynamics, &mut self.dyn_index)
        } else {
            (&mut self.kinematics, &mut self.kin_index)
        };
        let Some(pos) = idx_map.remove(&handle) else {
            return;
        };
        let last = vec.pop().unwrap();
        if pos < vec.len() {
            vec[pos] = last;
            idx_map.insert(last.0, pos);
        }
    }

    fn is_empty(&self) -> bool {
        self.kinematics.is_empty() && self.dynamics.is_empty()
    }
}

#[pyclass(unsendable)]
pub struct NativePhysicsWorld {
    gravity: Vector,
    integration_parameters: IntegrationParameters,
    physics_pipeline: PhysicsPipeline,
    island_manager: IslandManager,
    broad_phase: BroadPhaseBvh,
    narrow_phase: NarrowPhase,
    rigid_body_set: RigidBodySet,
    collider_set: ColliderSet,
    impulse_joint_set: ImpulseJointSet,
    multibody_joint_set: MultibodyJointSet,
    soft_body_set: SoftBodySet,
    ccd_solver: CCDSolver,

    world_damping: f32,
    sleep_enabled: bool,
    sleep_time_threshold: f32,
    idle_speed_threshold: f32,
    pending_query_colliders: Vec<ColliderHandle>,
    pending_query_set: HashSet<ColliderHandle>,
    collider_meta: HashMap<ColliderHandle, (u32, u16)>,
    suppressed_one_way: Mutex<HashSet<(u32, u32)>>,

    entries: HashMap<u32, BodyEntry>,
    joints: HashMap<u32, ImpulseJointHandle>,
    joint_bodies: HashMap<u32, (u32, u32)>,
    body_joints: HashMap<u32, Vec<u32>>,
    next_joint_handle: u32,

    // Persistent handle<->slot bindings grouped by monotonic NativeTransformStore::store_id()
    // and stable per-slot IDs (survives swap-with-last unbind and topological reparenting).
    store_bindings: HashMap<u64, StoreSyncLists>,
    handle_to_store: HashMap<u32, (u64, bool)>,
}

impl NativePhysicsWorld {
    #[inline]
    fn collider_world_pose(co: &Collider, bodies: &RigidBodySet) -> Pose {
        if let (Some(parent), Some(local_pos)) = (
            co.parent().and_then(|rb_h| bodies.get(rb_h)),
            co.position_wrt_parent(),
        ) {
            *parent.position() * *local_pos
        } else {
            *co.position()
        }
    }

    #[inline]
    fn queue_query_collider(&mut self, ch: ColliderHandle) {
        if self.pending_query_set.insert(ch) {
            self.pending_query_colliders.push(ch);
        }
    }

    fn flush_broad_phase(&mut self) {
        if self.pending_query_colliders.is_empty() {
            return;
        }
        // Only update BVH AABBs for spatial queries. NEVER run CollisionPipeline::step
        // here: it clears RigidBody modified flags (preventing newly created dynamic
        // bodies from joining IslandManager) and swallows narrow-phase sensor events.
        for ch in self.pending_query_colliders.drain(..) {
            if let Some(co) = self.collider_set.get(ch) {
                let pose = Self::collider_world_pose(co, &self.rigid_body_set);
                let aabb = co.shape().compute_aabb(&pose);
                self.broad_phase
                    .set_aabb(&self.integration_parameters, ch, aabb);
            }
        }
        self.pending_query_set.clear();
    }

    fn next_joint_id(&mut self) -> PyResult<u32> {
        let start = self.next_joint_handle.max(1);
        let mut candidate = start;
        loop {
            if !self.joints.contains_key(&candidate) {
                self.next_joint_handle = candidate.wrapping_add(1).max(1);
                return Ok(candidate);
            }
            candidate = candidate.wrapping_add(1).max(1);
            if candidate == start {
                return Err(PyValueError::new_err("Exhausted joint handle space"));
            }
        }
    }

    fn detach_body_joints(&mut self, handle: u32) {
        let Some(jids) = self.body_joints.remove(&handle) else {
            return;
        };
        for jid in jids {
            self.joints.remove(&jid);
            if let Some((a, b)) = self.joint_bodies.remove(&jid) {
                let peer = if a == handle { b } else { a };
                if peer != handle {
                    if let Some(list) = self.body_joints.get_mut(&peer) {
                        list.retain(|&id| id != jid);
                        if list.is_empty() {
                            self.body_joints.remove(&peer);
                        }
                    }
                }
            }
        }
    }

    fn apply_sleep_settings_to_body(&self, rb: &mut RigidBody) {
        let act = rb.activation_mut();
        if self.sleep_enabled {
            act.normalized_linear_threshold =
                self.idle_speed_threshold / self.integration_parameters.length_unit.max(1e-4);
            act.angular_threshold = 0.4;
            act.time_until_sleep = self.sleep_time_threshold;
        } else {
            act.normalized_linear_threshold = -1.0;
            act.angular_threshold = -1.0;
        }
    }
}

#[pymethods]
impl NativePhysicsWorld {
    #[new]
    #[pyo3(signature = (
        gravity_x=0.0,
        gravity_y=900.0,
        length_unit=100.0,
        iterations=4,
        damping=1.0,
        sleep_time_threshold=0.5,
        idle_speed_threshold=10.0,
    ))]
    fn new(
        gravity_x: f32,
        gravity_y: f32,
        length_unit: f32,
        iterations: usize,
        damping: f32,
        sleep_time_threshold: f32,
        idle_speed_threshold: f32,
    ) -> PyResult<Self> {
        let gx = require_finite(gravity_x, "gravity_x")?;
        let gy = require_finite(gravity_y, "gravity_y")?;
        let lu = require_positive_finite(length_unit, "length_unit")?;
        let damp = require_damping_factor(damping, "damping")?;
        let sleep_t = require_non_negative_finite(sleep_time_threshold, "sleep_time_threshold")?;
        let idle_v = require_non_negative_finite(idle_speed_threshold, "idle_speed_threshold")?;
        if iterations == 0 {
            return Err(PyValueError::new_err("iterations must be >= 1"));
        }

        let mut params = IntegrationParameters::default();
        params.length_unit = lu;
        params.num_solver_iterations = iterations;
        let sleep_enabled = sleep_t > 0.0;
        Ok(Self {
            gravity: Vector::new(gx, gy),
            integration_parameters: params,
            physics_pipeline: PhysicsPipeline::new(),
            island_manager: IslandManager::new(),
            broad_phase: BroadPhaseBvh::new(),
            narrow_phase: NarrowPhase::new(),
            rigid_body_set: RigidBodySet::new(),
            collider_set: ColliderSet::new(),
            impulse_joint_set: ImpulseJointSet::new(),
            multibody_joint_set: MultibodyJointSet::new(),
            soft_body_set: SoftBodySet::new(),
            ccd_solver: CCDSolver::new(),
            world_damping: damp,
            sleep_enabled,
            sleep_time_threshold: sleep_t,
            idle_speed_threshold: idle_v,
            pending_query_colliders: Vec::new(),
            pending_query_set: HashSet::new(),
            collider_meta: HashMap::new(),
            suppressed_one_way: Mutex::new(HashSet::new()),
            entries: HashMap::new(),
            joints: HashMap::new(),
            joint_bodies: HashMap::new(),
            body_joints: HashMap::new(),
            next_joint_handle: 1,
            store_bindings: HashMap::new(),
            handle_to_store: HashMap::new(),
        })
    }

    #[getter]
    fn gravity(&self) -> (f32, f32) {
        (self.gravity.x, self.gravity.y)
    }

    fn set_gravity(&mut self, gx: f32, gy: f32) -> PyResult<()> {
        let gx = require_finite(gx, "gravity_x")?;
        let gy = require_finite(gy, "gravity_y")?;
        if self.gravity.x == gx && self.gravity.y == gy {
            return Ok(());
        }
        self.gravity = Vector::new(gx, gy);
        for entry in self.entries.values() {
            if entry.kind == BODY_DYNAMIC {
                if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                    if rb.is_sleeping() {
                        rb.wake_up(true);
                    }
                }
            }
        }
        Ok(())
    }

    fn set_iterations(&mut self, iterations: usize) -> PyResult<()> {
        if iterations == 0 {
            return Err(PyValueError::new_err("iterations must be >= 1"));
        }
        self.integration_parameters.num_solver_iterations = iterations;
        Ok(())
    }

    fn set_damping(&mut self, damping: f32) -> PyResult<()> {
        self.world_damping = require_damping_factor(damping, "damping")?;
        Ok(())
    }

    fn set_sleeping(&mut self, enabled: bool, threshold: f32) -> PyResult<()> {
        if enabled {
            let t = require_positive_finite(threshold, "sleep_time_threshold")?;
            self.sleep_enabled = true;
            self.sleep_time_threshold = t;
        } else {
            require_non_negative_finite(threshold, "sleep_time_threshold")?;
            self.sleep_enabled = false;
        }
        for entry in self.entries.values() {
            if entry.kind == BODY_DYNAMIC {
                if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                    let act = rb.activation_mut();
                    if self.sleep_enabled {
                        act.normalized_linear_threshold = self.idle_speed_threshold
                            / self.integration_parameters.length_unit.max(1e-4);
                        act.angular_threshold = 0.4;
                        act.time_until_sleep = self.sleep_time_threshold;
                    } else {
                        act.normalized_linear_threshold = -1.0;
                        act.angular_threshold = -1.0;
                        rb.wake_up(true);
                    }
                }
            }
        }
        Ok(())
    }

    /// Kept as an idempotent no-op: one-way platforms are auto-active per collider.
    fn set_one_way_enabled(&mut self, _enabled: bool) {}

    #[pyo3(signature = (
        handle,
        kind,
        x,
        y,
        rotation_deg,
        mass,
        fixed_rotation,
        gravity_scale,
        linear_damping,
        angular_damping,
        shapes,
    ))]
    fn add_body(
        &mut self,
        handle: u32,
        kind: u8,
        x: f32,
        y: f32,
        rotation_deg: f32,
        mass: f32,
        fixed_rotation: bool,
        gravity_scale: f32,
        linear_damping: f32,
        angular_damping: f32,
        shapes: Vec<ShapeSpec>,
    ) -> PyResult<()> {
        if self.entries.contains_key(&handle) {
            return Err(PyValueError::new_err(format!(
                "Duplicate body handle {handle}"
            )));
        }
        let x = require_finite(x, "x")?;
        let y = require_finite(y, "y")?;
        let rotation_deg = require_finite(rotation_deg, "rotation_deg")?;
        let validated_mass = if kind == BODY_DYNAMIC {
            require_positive_finite(mass, "mass")?
        } else {
            require_non_negative_finite(mass, "mass")?
        };
        let gravity_scale = require_finite(gravity_scale, "gravity_scale")?;
        let linear_damping = require_non_negative_finite(linear_damping, "linear_damping")?;
        let angular_damping = require_non_negative_finite(angular_damping, "angular_damping")?;

        // Build and validate all colliders BEFORE inserting the rigid body (atomic).
        let new_colliders = build_colliders_atomic(&shapes, handle, kind, validated_mass)?;

        let mut rb_builder = match kind {
            BODY_DYNAMIC => RigidBodyBuilder::dynamic(),
            BODY_KINEMATIC | BODY_AREA => RigidBodyBuilder::kinematic_velocity_based(),
            BODY_STATIC => RigidBodyBuilder::fixed(),
            _ => return Err(PyValueError::new_err(format!("Unknown body kind: {kind}"))),
        };
        rb_builder = rb_builder
            .translation(Vector::new(x, y))
            .rotation(rotation_deg * DEG_TO_RAD)
            .gravity_scale(gravity_scale)
            .linear_damping(linear_damping)
            .angular_damping(angular_damping)
            .user_data(handle as u128);
        if fixed_rotation {
            rb_builder = rb_builder.lock_rotations();
        }
        let mut rb = rb_builder.build();
        if kind == BODY_DYNAMIC {
            self.apply_sleep_settings_to_body(&mut rb);
        }
        let rb_handle = self.rigid_body_set.insert(rb);

        let mut col_handles = Vec::with_capacity(new_colliders.len());
        for col in new_colliders {
            let meta = (unpack_handle(col.user_data), unpack_flags(col.user_data));
            let ch = self.collider_set.insert_with_parent(
                col,
                rb_handle,
                &mut self.rigid_body_set,
            );
            self.collider_meta.insert(ch, meta);
            col_handles.push(ch);
            self.queue_query_collider(ch);
        }

        self.entries.insert(
            handle,
            BodyEntry {
                rb_handle,
                colliders: col_handles,
                kind,
                x,
                y,
                angle_deg: rotation_deg,
                prev_x: x,
                prev_y: y,
                prev_angle_deg: rotation_deg,
            },
        );
        Ok(())
    }

    fn unbind_internal(&mut self, handle: u32) {
        if let Some((store_key, is_dynamic)) = self.handle_to_store.remove(&handle) {
            if let Some(lists) = self.store_bindings.get_mut(&store_key) {
                lists.remove(handle, is_dynamic);
                if lists.is_empty() {
                    self.store_bindings.remove(&store_key);
                }
            }
        }
    }

    fn bind_transform_slot(
        &mut self,
        handle: u32,
        store: &NativeTransformStore,
        slot: i32,
        is_dynamic: bool,
    ) {
        self.unbind_internal(handle);
        if slot < 0 {
            return;
        }
        let Some(slot_id) = store.slot_id_at(slot as usize) else {
            return;
        };
        let store_key = store.store_id();
        let lists = self
            .store_bindings
            .entry(store_key)
            .or_insert_with(StoreSyncLists::new);
        lists.insert(handle, slot_id, is_dynamic);
        self.handle_to_store.insert(handle, (store_key, is_dynamic));
    }

    fn unbind_transform_slot(&mut self, handle: u32) {
        self.unbind_internal(handle);
    }

    fn sync_bound_kinematics(&mut self, store: &NativeTransformStore, dt: f32) -> PyResult<()> {
        let dt = require_finite(dt, "dt")?;
        if dt <= 0.0 {
            return Ok(());
        }
        let store_key = store.store_id();
        let Some(lists) = self.store_bindings.get(&store_key) else {
            return Ok(());
        };
        if lists.kinematics.is_empty() {
            return Ok(());
        }
        let two_pi = 2.0 * std::f32::consts::PI;
        let mut stale = Vec::new();
        for &(handle, slot_id) in &lists.kinematics {
            let Some(slot) = store.slot_of_id(slot_id) else {
                stale.push(handle);
                continue;
            };
            let Some((wx, wy, wrot)) = store.read_world_pose(slot) else {
                stale.push(handle);
                continue;
            };
            let Some(entry) = self.entries.get(&handle) else {
                stale.push(handle);
                continue;
            };
            let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) else {
                continue;
            };
            let pos = rb.translation();
            let dx = (wx as f32) - pos.x;
            let dy = (wy as f32) - pos.y;
            if dx.abs() > 1e-4 || dy.abs() > 1e-4 {
                rb.set_linvel(Vector::new(dx / dt, dy / dt), true);
            } else {
                let v = rb.linvel();
                if v.x != 0.0 || v.y != 0.0 {
                    rb.set_linvel(Vector::ZERO, true);
                }
            }
            let target_rad = (wrot as f32) * DEG_TO_RAD;
            let cur_rad = rb.rotation().angle();
            let diff = (target_rad - cur_rad + std::f32::consts::PI).rem_euclid(two_pi)
                - std::f32::consts::PI;
            if diff.abs() > 1e-4 {
                rb.set_angvel(diff / dt, true);
            } else if rb.angvel() != 0.0 {
                rb.set_angvel(0.0, true);
            }
        }
        for h in stale {
            self.unbind_internal(h);
        }
        Ok(())
    }

    fn sync_bound_dynamics(&mut self, store: &mut NativeTransformStore) -> NativeBuffer {
        let store_key = store.store_id();
        let Some(lists) = self.store_bindings.get(&store_key) else {
            return NativeBuffer::from_i32_vec(Vec::new());
        };
        if lists.dynamics.is_empty() {
            return NativeBuffer::from_i32_vec(Vec::new());
        }
        let mut moved = Vec::with_capacity(lists.dynamics.len());
        let mut stale = Vec::new();
        for &(handle, slot_id) in &lists.dynamics {
            let Some(slot) = store.slot_of_id(slot_id) else {
                stale.push(handle);
                continue;
            };
            let Some(entry) = self.entries.get(&handle) else {
                stale.push(handle);
                continue;
            };
            if entry.kind != BODY_DYNAMIC {
                continue;
            }
            if store.apply_physics_world_pose(
                slot,
                entry.x as f64,
                entry.y as f64,
                entry.angle_deg as f64,
                entry.prev_x as f64,
                entry.prev_y as f64,
                entry.prev_angle_deg as f64,
            ) {
                moved.push(slot as i32);
            }
        }
        for h in stale {
            self.unbind_internal(h);
        }
        NativeBuffer::from_i32_vec(moved)
    }

    fn remove_body(&mut self, handle: u32) {
        self.unbind_internal(handle);
        self.detach_body_joints(handle);
        let Some(entry) = self.entries.remove(&handle) else {
            return;
        };
        self.rigid_body_set.remove(
            entry.rb_handle,
            &mut self.island_manager,
            &mut self.collider_set,
            &mut self.impulse_joint_set,
            &mut self.multibody_joint_set,
            &mut self.soft_body_set,
            true,
        );
    }

    #[pyo3(signature = (
        handle,
        mass,
        fixed_rotation,
        shapes,
        gravity_scale=None,
        linear_damping=None,
        angular_damping=None,
    ))]
    fn replace_shapes(
        &mut self,
        handle: u32,
        mass: f32,
        fixed_rotation: bool,
        shapes: Vec<ShapeSpec>,
        gravity_scale: Option<f32>,
        linear_damping: Option<f32>,
        angular_damping: Option<f32>,
    ) -> PyResult<()> {
        let Some((rb_handle, kind)) = self.entries.get(&handle).map(|e| (e.rb_handle, e.kind))
        else {
            return Ok(());
        };
        let validated_mass = if kind == BODY_DYNAMIC {
            require_positive_finite(mass, "mass")?
        } else {
            require_non_negative_finite(mass, "mass")?
        };
        let validated_gs = match gravity_scale {
            Some(v) => Some(require_finite(v, "gravity_scale")?),
            None => None,
        };
        let validated_ld = match linear_damping {
            Some(v) => Some(require_non_negative_finite(v, "linear_damping")?),
            None => None,
        };
        let validated_ad = match angular_damping {
            Some(v) => Some(require_non_negative_finite(v, "angular_damping")?),
            None => None,
        };

        // Pre-validate & construct ALL new colliders before removing old ones (atomic).
        let new_colliders = build_colliders_atomic(&shapes, handle, kind, validated_mass)?;

        let old_colliders = self
            .entries
            .get_mut(&handle)
            .map(|e| std::mem::take(&mut e.colliders))
            .unwrap_or_default();
        for ch in old_colliders {
            self.collider_set.remove(
                ch,
                &mut self.island_manager,
                &mut self.rigid_body_set,
                &mut self.soft_body_set,
                true,
            );
        }
        if let Some(rb) = self.rigid_body_set.get_mut(rb_handle) {
            rb.lock_rotations(fixed_rotation, true);
            if let Some(gs) = validated_gs {
                rb.set_gravity_scale(gs, true);
            }
            if let Some(ld) = validated_ld {
                rb.set_linear_damping(ld);
            }
            if let Some(ad) = validated_ad {
                rb.set_angular_damping(ad);
            }
        }
        let mut inserted = Vec::with_capacity(new_colliders.len());
        for col in new_colliders {
            let meta = (unpack_handle(col.user_data), unpack_flags(col.user_data));
            let ch = self.collider_set.insert_with_parent(
                col,
                rb_handle,
                &mut self.rigid_body_set,
            );
            self.collider_meta.insert(ch, meta);
            inserted.push(ch);
            self.queue_query_collider(ch);
        }
        if let Some(entry) = self.entries.get_mut(&handle) {
            entry.colliders = inserted;
        }
        Ok(())
    }

    fn set_body_active(&mut self, handle: u32, enabled: bool) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.set_enabled(enabled);
                if enabled {
                    for ch in entry.colliders.clone() {
                        self.queue_query_collider(ch);
                    }
                }
            }
        }
    }

    fn clear_statics(&mut self) {
        let static_handles: Vec<u32> = self
            .entries
            .iter()
            .filter_map(|(&h, e)| (e.kind == BODY_STATIC).then_some(h))
            .collect();
        for h in static_handles {
            self.remove_body(h);
        }
    }

    fn apply_force(&mut self, handle: u32, fx: f32, fy: f32) -> PyResult<()> {
        let fx = require_finite(fx, "fx")?;
        let fy = require_finite(fy, "fy")?;
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.add_force(Vector::new(fx, fy), true);
            }
        }
        Ok(())
    }

    fn apply_force_at_point(&mut self, handle: u32, fx: f32, fy: f32, px: f32, py: f32) -> PyResult<()> {
        let fx = require_finite(fx, "fx")?;
        let fy = require_finite(fy, "fy")?;
        let px = require_finite(px, "px")?;
        let py = require_finite(py, "py")?;
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.add_force_at_point(Vector::new(fx, fy), Vector::new(px, py), true);
            }
        }
        Ok(())
    }

    fn apply_impulse(&mut self, handle: u32, ix: f32, iy: f32) -> PyResult<()> {
        let ix = require_finite(ix, "ix")?;
        let iy = require_finite(iy, "iy")?;
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.apply_impulse(Vector::new(ix, iy), true);
            }
        }
        Ok(())
    }

    fn apply_impulse_at_point(&mut self, handle: u32, ix: f32, iy: f32, px: f32, py: f32) -> PyResult<()> {
        let ix = require_finite(ix, "ix")?;
        let iy = require_finite(iy, "iy")?;
        let px = require_finite(px, "px")?;
        let py = require_finite(py, "py")?;
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.apply_impulse_at_point(Vector::new(ix, iy), Vector::new(px, py), true);
            }
        }
        Ok(())
    }

    fn get_velocity(&self, handle: u32) -> (f32, f32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get(entry.rb_handle) {
                let v = rb.linvel();
                return (v.x, v.y);
            }
        }
        (0.0, 0.0)
    }

    fn set_velocity(&mut self, handle: u32, vx: f32, vy: f32) -> PyResult<()> {
        let vx = require_finite(vx, "vx")?;
        let vy = require_finite(vy, "vy")?;
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.set_linvel(Vector::new(vx, vy), true);
            }
        }
        Ok(())
    }

    fn get_angular_velocity(&self, handle: u32) -> f32 {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get(entry.rb_handle) {
                return rb.angvel() * RAD_TO_DEG;
            }
        }
        0.0
    }

    fn set_angular_velocity(&mut self, handle: u32, deg_per_sec: f32) -> PyResult<()> {
        let deg_per_sec = require_finite(deg_per_sec, "deg_per_sec")?;
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.set_angvel(deg_per_sec * DEG_TO_RAD, true);
            }
        }
        Ok(())
    }

    fn is_sleeping(&self, handle: u32) -> bool {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get(entry.rb_handle) {
                return rb.is_sleeping();
            }
        }
        false
    }

    fn wake(&mut self, handle: u32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.wake_up(true);
            }
        }
    }

    fn sleep(&mut self, handle: u32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.sleep();
            }
        }
    }

    fn get_body_state(&self, handle: u32) -> Option<(f32, f32, f32)> {
        self.entries
            .get(&handle)
            .map(|e| (e.x, e.y, e.angle_deg))
    }

    fn get_body_interpolated(&self, handle: u32, alpha: f32) -> Option<(f32, f32, f32)> {
        self.entries.get(&handle).map(|e| {
            let delta = (e.angle_deg - e.prev_angle_deg + 180.0).rem_euclid(360.0) - 180.0;
            (
                e.prev_x + (e.x - e.prev_x) * alpha,
                e.prev_y + (e.y - e.prev_y) * alpha,
                e.prev_angle_deg + delta * alpha,
            )
        })
    }

    #[pyo3(signature = (handle, x=None, y=None, rotation_deg=None, vx=None, vy=None))]
    fn set_body_state(
        &mut self,
        handle: u32,
        x: Option<f32>,
        y: Option<f32>,
        rotation_deg: Option<f32>,
        vx: Option<f32>,
        vy: Option<f32>,
    ) -> PyResult<()> {
        let vx_val = match vx {
            Some(v) => Some(require_finite(v, "vx")?),
            None => None,
        };
        let vy_val = match vy {
            Some(v) => Some(require_finite(v, "vy")?),
            None => None,
        };
        let x_val = match x {
            Some(v) => Some(require_finite(v, "x")?),
            None => None,
        };
        let y_val = match y {
            Some(v) => Some(require_finite(v, "y")?),
            None => None,
        };
        let rot_val = match rotation_deg {
            Some(v) => Some(require_finite(v, "rotation_deg")?),
            None => None,
        };
        let Some((rb_handle, colliders)) = self
            .entries
            .get(&handle)
            .map(|e| (e.rb_handle, e.colliders.clone()))
        else {
            return Ok(());
        };
        let Some(rb) = self.rigid_body_set.get_mut(rb_handle) else {
            return Ok(());
        };
        let mut moved = false;
        if x_val.is_some() || y_val.is_some() {
            let cur = rb.translation();
            let nx = x_val.unwrap_or(cur.x);
            let ny = y_val.unwrap_or(cur.y);
            rb.set_translation(Vector::new(nx, ny), true);
            if let Some(entry) = self.entries.get_mut(&handle) {
                entry.prev_x = nx;
                entry.x = nx;
                entry.prev_y = ny;
                entry.y = ny;
            }
            moved = true;
        }
        if let Some(rot) = rot_val {
            rb.set_rotation(Rotation::from_angle(rot * DEG_TO_RAD), true);
            if let Some(entry) = self.entries.get_mut(&handle) {
                entry.prev_angle_deg = rot;
                entry.angle_deg = rot;
            }
            moved = true;
        }
        if vx_val.is_some() || vy_val.is_some() {
            let cur = rb.linvel();
            let nvx = vx_val.unwrap_or(cur.x);
            let nvy = vy_val.unwrap_or(cur.y);
            rb.set_linvel(Vector::new(nvx, nvy), true);
        }
        if moved {
            for ch in colliders {
                self.queue_query_collider(ch);
            }
        }
        Ok(())
    }

    fn set_kinematic_target(
        &mut self,
        handle: u32,
        tx: f32,
        ty: f32,
        trot_deg: f32,
        dt: f32,
    ) -> PyResult<()> {
        let tx = require_finite(tx, "tx")?;
        let ty = require_finite(ty, "ty")?;
        let trot_deg = require_finite(trot_deg, "trot_deg")?;
        let dt = require_positive_finite(dt, "dt")?;
        let Some(entry) = self.entries.get(&handle) else {
            return Ok(());
        };
        let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) else {
            return Ok(());
        };
        let pos = rb.translation();
        let dx = tx - pos.x;
        let dy = ty - pos.y;
        if dx.abs() > 1e-4 || dy.abs() > 1e-4 {
            rb.set_linvel(Vector::new(dx / dt, dy / dt), true);
        } else {
            let v = rb.linvel();
            if v.x != 0.0 || v.y != 0.0 {
                rb.set_linvel(Vector::ZERO, true);
            }
        }
        let target_rad = trot_deg * DEG_TO_RAD;
        let cur_rad = rb.rotation().angle();
        let two_pi = 2.0 * std::f32::consts::PI;
        let diff = (target_rad - cur_rad + std::f32::consts::PI).rem_euclid(two_pi)
            - std::f32::consts::PI;
        if diff.abs() > 1e-4 {
            rb.set_angvel(diff / dt, true);
        } else if rb.angvel() != 0.0 {
            rb.set_angvel(0.0, true);
        }
        Ok(())
    }

    /// Advance Rapier physics by `dt` seconds with the GIL released (safe for Rayon `parallel`).
    /// Returns `(step_ms, active_body_count, sleeping_body_count, collider_count, events)`.
    fn step(
        &mut self,
        py: Python<'_>,
        dt: f32,
    ) -> PyResult<(f64, usize, usize, usize, Vec<RawEvent>)> {
        let dt = require_finite(dt, "dt")?;
        if dt <= 0.0 {
            let mut active_count = 0usize;
            let mut sleeping_count = 0usize;
            for entry in self.entries.values() {
                if entry.kind == BODY_DYNAMIC || entry.kind == BODY_KINEMATIC {
                    if let Some(rb) = self.rigid_body_set.get(entry.rb_handle) {
                        active_count += 1;
                        if rb.is_sleeping() {
                            sleeping_count += 1;
                        }
                    }
                }
            }
            return Ok((0.0, active_count, sleeping_count, self.collider_set.len(), Vec::new()));
        }
        self.integration_parameters.dt = dt;
        let world_damping = self.world_damping;
        let start = Instant::now();

        let events = py.detach(|| {
            if (world_damping - 1.0).abs() > 1e-6 {
                let factor = world_damping.powf(dt);
                for (_, rb) in self.rigid_body_set.iter_mut() {
                    if rb.is_dynamic() && !rb.is_sleeping() {
                        let v = rb.linvel();
                        rb.set_linvel(Vector::new(v.x * factor, v.y * factor), false);
                        rb.set_angvel(rb.angvel() * factor, false);
                    }
                }
            }

            let hooks = PlyunitHooks;
            let collector =
                PlyunitEventCollector::new(&self.collider_meta, &self.suppressed_one_way);
            self.physics_pipeline.step(
                self.gravity,
                &self.integration_parameters,
                &mut self.island_manager,
                &mut self.broad_phase,
                &mut self.narrow_phase,
                &mut self.rigid_body_set,
                &mut self.collider_set,
                &mut self.impulse_joint_set,
                &mut self.multibody_joint_set,
                &mut self.soft_body_set,
                &mut self.ccd_solver,
                &hooks,
                &collector,
            );
            collector.into_events()
        });

        self.pending_query_colliders.clear();
        self.pending_query_set.clear();
        self.collider_meta
            .retain(|ch, _| self.collider_set.contains(*ch));
        let step_ms = start.elapsed().as_secs_f64() * 1000.0;

        let mut active_count = 0usize;
        let mut sleeping_count = 0usize;
        for entry in self.entries.values_mut() {
            if entry.kind == BODY_STATIC {
                continue;
            }
            if let Some(rb) = self.rigid_body_set.get(entry.rb_handle) {
                let pos = rb.translation();
                let wrapped_rot_deg = rb.rotation().angle() * RAD_TO_DEG;
                let delta_deg =
                    (wrapped_rot_deg - entry.angle_deg + 180.0).rem_euclid(360.0) - 180.0;
                let rot_deg = entry.angle_deg + delta_deg;
                entry.prev_x = entry.x;
                entry.prev_y = entry.y;
                entry.prev_angle_deg = entry.angle_deg;
                entry.x = pos.x;
                entry.y = pos.y;
                entry.angle_deg = rot_deg;
                if entry.kind == BODY_DYNAMIC || entry.kind == BODY_KINEMATIC {
                    active_count += 1;
                    if rb.is_sleeping() {
                        sleeping_count += 1;
                    }
                }
            }
        }
        let collider_count = self.collider_set.len();
        Ok((step_ms, active_count, sleeping_count, collider_count, events))
    }

    fn get_shape_bounds(&mut self, handle: u32) -> Vec<(f32, f32, f32, f32)> {
        self.flush_broad_phase();
        let Some(entry) = self.entries.get(&handle) else {
            return Vec::new();
        };
        let mut out = Vec::with_capacity(entry.colliders.len());
        for &ch in &entry.colliders {
            if let Some(co) = self.collider_set.get(ch) {
                let pose = Self::collider_world_pose(co, &self.rigid_body_set);
                let aabb = co.shape().compute_aabb(&pose);
                out.push((aabb.mins.x, aabb.mins.y, aabb.maxs.x, aabb.maxs.y));
            }
        }
        out
    }

    fn contact_points(&self) -> Vec<(f32, f32)> {
        let mut pts = Vec::new();
        let mut seen: HashSet<(i32, i32)> = HashSet::new();
        for pair in self.narrow_phase.contact_pairs() {
            if !pair.has_any_active_contact() {
                continue;
            }
            let Some(c1) = self.collider_set.get(pair.collider1) else {
                continue;
            };
            let pos1 = Self::collider_world_pose(c1, &self.rigid_body_set);
            for manifold in pair.manifolds() {
                for cp in &manifold.points {
                    if cp.dist <= 0.01 {
                        let wp = pos1 * cp.local_p1;
                        let key = ((wp.x * 100.0).round() as i32, (wp.y * 100.0).round() as i32);
                        if seen.insert(key) {
                            pts.push((wp.x, wp.y));
                        }
                    }
                }
            }
        }
        pts
    }

    // ------------------------------------------------------------------
    // Spatial Queries (using ephemeral BroadPhaseBvh -> QueryPipeline)
    // ------------------------------------------------------------------

    fn point_query(
        &mut self,
        x: f32,
        y: f32,
        max_distance: f32,
        layer: u32,
        mask: u32,
        group: i32,
    ) -> PyResult<Vec<u32>> {
        let x = require_finite(x, "x")?;
        let y = require_finite(y, "y")?;
        let max_distance = require_non_negative_finite(max_distance, "max_distance")?;
        let group_u16 = require_group_u16(group)?;
        self.flush_broad_phase();
        let qp = self.broad_phase.as_query_pipeline(
            self.narrow_phase.query_dispatcher(),
            &self.rigid_body_set,
            &self.collider_set,
            QueryFilter::default(),
        );
        let mut out = Vec::new();
        let mut seen: HashSet<u32> = HashSet::new();
        if max_distance <= 0.0 {
            let pt = Vector::new(x, y);
            for (_, co) in qp.intersect_point(pt) {
                if !query_filter_matches(co.user_data, layer, mask, group_u16) {
                    continue;
                }
                let h = unpack_handle(co.user_data);
                if seen.insert(h) {
                    out.push(h);
                }
            }
        } else {
            let pt = Vector::new(x, y);
            let aabb = Aabb::new(
                Vector::new(x - max_distance, y - max_distance),
                Vector::new(x + max_distance, y + max_distance),
            );
            for (_, co) in qp.intersect_aabb_conservative(aabb) {
                if !query_filter_matches(co.user_data, layer, mask, group_u16) {
                    continue;
                }
                let co_pose = Self::collider_world_pose(co, &self.rigid_body_set);
                if co.shape().distance_to_point(&co_pose, pt, true) <= max_distance {
                    let h = unpack_handle(co.user_data);
                    if seen.insert(h) {
                        out.push(h);
                    }
                }
            }
        }
        Ok(out)
    }

    #[pyo3(signature = (sx, sy, ex, ey, radius, layer, mask, group, exclude_one_way=false))]
    fn ray_cast_detailed(
        &mut self,
        sx: f32,
        sy: f32,
        ex: f32,
        ey: f32,
        radius: f32,
        layer: u32,
        mask: u32,
        group: i32,
        exclude_one_way: bool,
    ) -> PyResult<Vec<(u32, f32, f32, f32, f32, f32)>> {
        let sx = require_finite(sx, "sx")?;
        let sy = require_finite(sy, "sy")?;
        let ex = require_finite(ex, "ex")?;
        let ey = require_finite(ey, "ey")?;
        let radius = require_non_negative_finite(radius, "radius")?;
        let group_u16 = require_group_u16(group)?;
        self.flush_broad_phase();
        let dx = ex - sx;
        let dy = ey - sy;
        let len = (dx * dx + dy * dy).sqrt();
        if len <= 1e-6 {
            return Ok(Vec::new());
        }
        let qp = self.broad_phase.as_query_pipeline(
            self.narrow_phase.query_dispatcher(),
            &self.rigid_body_set,
            &self.collider_set,
            QueryFilter::default(),
        );
        let mut hits: Vec<(u32, f32, f32, f32, f32, f32)> = Vec::new();
        if radius <= 0.0 {
            let ray = Ray::new(Vector::new(sx, sy), Vector::new(dx / len, dy / len));
            for (_, co, inter) in qp.intersect_ray(ray, len, true) {
                if exclude_one_way && (unpack_flags(co.user_data) & FLAG_ONE_WAY) != 0 {
                    continue;
                }
                if !query_filter_matches(co.user_data, layer, mask, group_u16) {
                    continue;
                }
                let alpha = (inter.time_of_impact / len).clamp(0.0, 1.0);
                let pt = ray.point_at(inter.time_of_impact);
                hits.push((
                    unpack_handle(co.user_data),
                    alpha,
                    pt.x,
                    pt.y,
                    inter.normal.x,
                    inter.normal.y,
                ));
            }
        } else {
            let ball = Ball::new(radius);
            let start_pose = Pose::translation(sx, sy);
            let vel = Vector::new(dx, dy);
            let mut opts = ShapeCastOptions::with_max_time_of_impact(1.0);
            opts.stop_at_penetration = true;
            opts.compute_impact_geometry_on_penetration = true;
            let min_x = sx.min(ex) - radius;
            let min_y = sy.min(ey) - radius;
            let max_x = sx.max(ex) + radius;
            let max_y = sy.max(ey) + radius;
            let aabb = Aabb::new(Vector::new(min_x, min_y), Vector::new(max_x, max_y));
            let dispatcher = self.narrow_phase.query_dispatcher();
            for (_, co) in qp.intersect_aabb_conservative(aabb) {
                if exclude_one_way && (unpack_flags(co.user_data) & FLAG_ONE_WAY) != 0 {
                    continue;
                }
                if !query_filter_matches(co.user_data, layer, mask, group_u16) {
                    continue;
                }
                let co_pose = Self::collider_world_pose(co, &self.rigid_body_set);
                let pos12 = co_pose.inv_mul(&start_pose);
                let vel12 = co_pose.rotation.inverse() * vel;
                if let Ok(Some(hit)) =
                    dispatcher.cast_shapes(&pos12, vel12, co.shape(), &ball, opts)
                {
                    let world_pt = co_pose * hit.witness1;
                    let world_normal = co_pose.rotation * hit.normal1;
                    hits.push((
                        unpack_handle(co.user_data),
                        hit.time_of_impact.clamp(0.0, 1.0),
                        world_pt.x,
                        world_pt.y,
                        world_normal.x,
                        world_normal.y,
                    ));
                }
            }
        }
        hits.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
        let mut dedup = Vec::with_capacity(hits.len());
        let mut seen: HashSet<u32> = HashSet::with_capacity(hits.len());
        for hit in hits {
            if seen.insert(hit.0) {
                dedup.push(hit);
            }
        }
        Ok(dedup)
    }

    #[pyo3(signature = (sx, sy, ex, ey, radius, layer, mask, group, exclude_one_way=false))]
    fn ray_cast(
        &mut self,
        sx: f32,
        sy: f32,
        ex: f32,
        ey: f32,
        radius: f32,
        layer: u32,
        mask: u32,
        group: i32,
        exclude_one_way: bool,
    ) -> PyResult<Vec<(u32, f32, f32, f32)>> {
        let detailed = self.ray_cast_detailed(
            sx,
            sy,
            ex,
            ey,
            radius,
            layer,
            mask,
            group,
            exclude_one_way,
        )?;
        Ok(detailed
            .into_iter()
            .map(|(h, alpha, _, _, nx, ny)| (h, alpha, nx, ny))
            .collect())
    }

    /// Swept shape cast (Circle or Box, including rounded Box radius) from `(sx, sy)` to `(ex, ey)`.
    /// Returns list of `(handle, fraction, hit_x, hit_y, normal_x, normal_y)` sorted by fraction.
    #[pyo3(signature = (
        shape_kind,
        p0,
        p1,
        sx,
        sy,
        ex,
        ey,
        rotation_deg,
        layer,
        mask,
        group,
        exclude_handle=0,
        p2=0.0,
        stop_at_penetration=true,
        exclude_one_way=false,
        exclude_sensors=false,
    ))]
    fn shape_cast(
        &mut self,
        shape_kind: u8,
        p0: f32,
        p1: f32,
        sx: f32,
        sy: f32,
        ex: f32,
        ey: f32,
        rotation_deg: f32,
        layer: u32,
        mask: u32,
        group: i32,
        exclude_handle: u32,
        p2: f32,
        stop_at_penetration: bool,
        exclude_one_way: bool,
        exclude_sensors: bool,
    ) -> PyResult<Vec<(u32, f32, f32, f32, f32, f32)>> {
        let sx = require_finite(sx, "sx")?;
        let sy = require_finite(sy, "sy")?;
        let ex = require_finite(ex, "ex")?;
        let ey = require_finite(ey, "ey")?;
        let rotation_deg = require_finite(rotation_deg, "rotation_deg")?;
        let group_u16 = require_group_u16(group)?;
        self.flush_broad_phase();
        let shape = build_shared_shape(shape_kind, p0, p1, p2, 0.0, 0.0, None)?;
        let start_pose = Pose::new(Vector::new(sx, sy), rotation_deg * DEG_TO_RAD);
        let dx = ex - sx;
        let dy = ey - sy;
        let vel = Vector::new(dx, dy);

        let aabb_start = shape.compute_aabb(&start_pose);
        let end_pose = Pose::new(Vector::new(ex, ey), rotation_deg * DEG_TO_RAD);
        let aabb_end = shape.compute_aabb(&end_pose);
        let swept_aabb = aabb_start.merged(&aabb_end);

        let qp = self.broad_phase.as_query_pipeline(
            self.narrow_phase.query_dispatcher(),
            &self.rigid_body_set,
            &self.collider_set,
            QueryFilter::default(),
        );
        let dispatcher = self.narrow_phase.query_dispatcher();
        let mut opts = ShapeCastOptions::with_max_time_of_impact(1.0);
        opts.stop_at_penetration = stop_at_penetration;
        opts.compute_impact_geometry_on_penetration = true;
        let mut hits: Vec<(u32, f32, f32, f32, f32, f32)> = Vec::new();

        for (_, co) in qp.intersect_aabb_conservative(swept_aabb) {
            let h = unpack_handle(co.user_data);
            if exclude_handle != 0 && h == exclude_handle {
                continue;
            }
            let cflags = unpack_flags(co.user_data);
            if exclude_one_way && (cflags & FLAG_ONE_WAY) != 0 {
                continue;
            }
            if exclude_sensors && ((cflags & FLAG_SENSOR) != 0 || co.is_sensor()) {
                continue;
            }
            if !query_filter_matches(co.user_data, layer, mask, group_u16) {
                continue;
            }
            let co_pose = Self::collider_world_pose(co, &self.rigid_body_set);
            let pos12 = co_pose.inv_mul(&start_pose);
            let vel12 = co_pose.rotation.inverse() * vel;
            if let Ok(Some(hit)) =
                dispatcher.cast_shapes(&pos12, vel12, co.shape(), shape.as_ref(), opts)
            {
                let world_pt = co_pose * hit.witness1;
                let world_normal = co_pose.rotation * hit.normal1;
                hits.push((
                    h,
                    hit.time_of_impact.clamp(0.0, 1.0),
                    world_pt.x,
                    world_pt.y,
                    world_normal.x,
                    world_normal.y,
                ));
            }
        }
        hits.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
        let mut dedup = Vec::with_capacity(hits.len());
        let mut seen: HashSet<u32> = HashSet::with_capacity(hits.len());
        for hit in hits {
            if seen.insert(hit.0) {
                dedup.push(hit);
            }
        }
        Ok(dedup)
    }

    fn area_query(
        &mut self,
        min_x: f32,
        min_y: f32,
        max_x: f32,
        max_y: f32,
        layer: u32,
        mask: u32,
        group: i32,
    ) -> PyResult<Vec<u32>> {
        let min_x = require_finite(min_x, "min_x")?;
        let min_y = require_finite(min_y, "min_y")?;
        let max_x = require_finite(max_x, "max_x")?;
        let max_y = require_finite(max_y, "max_y")?;
        let group_u16 = require_group_u16(group)?;
        if max_x < min_x || max_y < min_y {
            return Ok(Vec::new());
        }
        self.flush_broad_phase();
        let aabb = Aabb::new(Vector::new(min_x, min_y), Vector::new(max_x, max_y));
        let hw = ((max_x - min_x) * 0.5).max(1e-6);
        let hh = ((max_y - min_y) * 0.5).max(1e-6);
        let query_cuboid = Cuboid::new(Vector::new(hw, hh));
        let query_pose = Pose::translation((min_x + max_x) * 0.5, (min_y + max_y) * 0.5);
        let qp = self.broad_phase.as_query_pipeline(
            self.narrow_phase.query_dispatcher(),
            &self.rigid_body_set,
            &self.collider_set,
            QueryFilter::default(),
        );
        let mut out = Vec::new();
        let mut seen: HashSet<u32> = HashSet::new();
        for (_, co) in qp.intersect_aabb_conservative(aabb) {
            if !query_filter_matches(co.user_data, layer, mask, group_u16) {
                continue;
            }
            let h = unpack_handle(co.user_data);
            if seen.contains(&h) {
                continue;
            }
            let co_pose = Self::collider_world_pose(co, &self.rigid_body_set);
            let hit_exact = matches!(
                intersection_test(&query_pose, &query_cuboid, &co_pose, co.shape()),
                Ok(inter) if inter.intersecting
            );
            if hit_exact && seen.insert(h) {
                out.push(h);
            }
        }
        Ok(out)
    }

    fn query_aabb_fast(
        &mut self,
        min_x: f32,
        min_y: f32,
        max_x: f32,
        max_y: f32,
    ) -> PyResult<Vec<u32>> {
        let min_x = require_finite(min_x, "min_x")?;
        let min_y = require_finite(min_y, "min_y")?;
        let max_x = require_finite(max_x, "max_x")?;
        let max_y = require_finite(max_y, "max_y")?;
        if max_x < min_x || max_y < min_y {
            return Ok(Vec::new());
        }
        self.flush_broad_phase();
        let aabb = Aabb::new(Vector::new(min_x, min_y), Vector::new(max_x, max_y));
        let qp = self.broad_phase.as_query_pipeline(
            self.narrow_phase.query_dispatcher(),
            &self.rigid_body_set,
            &self.collider_set,
            QueryFilter::default(),
        );
        let mut out = Vec::new();
        let mut seen: HashSet<u32> = HashSet::new();
        for (_, co) in qp.intersect_aabb_conservative(aabb) {
            let h = unpack_handle(co.user_data);
            if seen.insert(h) {
                out.push(h);
            }
        }
        Ok(out)
    }

    // ------------------------------------------------------------------
    // Basic 2D Joints (Pin / Distance)
    // ------------------------------------------------------------------

    fn add_pin_joint(
        &mut self,
        handle_a: u32,
        handle_b: u32,
        ax: f32,
        ay: f32,
        bx: f32,
        by: f32,
    ) -> PyResult<u32> {
        let ax = require_finite(ax, "ax")?;
        let ay = require_finite(ay, "ay")?;
        let bx = require_finite(bx, "bx")?;
        let by = require_finite(by, "by")?;
        let rb_a = self
            .entries
            .get(&handle_a)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown body handle {handle_a}")))?
            .rb_handle;
        let rb_b = self
            .entries
            .get(&handle_b)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown body handle {handle_b}")))?
            .rb_handle;
        let joint = RevoluteJointBuilder::new()
            .local_anchor1(Vector::new(ax, ay))
            .local_anchor2(Vector::new(bx, by));
        let jh = self.impulse_joint_set.insert(rb_a, rb_b, joint, true);
        let id = self.next_joint_id()?;
        self.joints.insert(id, jh);
        self.joint_bodies.insert(id, (handle_a, handle_b));
        self.body_joints.entry(handle_a).or_default().push(id);
        if handle_b != handle_a {
            self.body_joints.entry(handle_b).or_default().push(id);
        }
        Ok(id)
    }

    fn add_distance_joint(
        &mut self,
        handle_a: u32,
        handle_b: u32,
        ax: f32,
        ay: f32,
        bx: f32,
        by: f32,
        rest_length: f32,
        stiffness: f32,
        damping: f32,
    ) -> PyResult<u32> {
        let ax = require_finite(ax, "ax")?;
        let ay = require_finite(ay, "ay")?;
        let bx = require_finite(bx, "bx")?;
        let by = require_finite(by, "by")?;
        let rest_length = require_non_negative_finite(rest_length, "rest_length")?;
        let stiffness = require_positive_finite(stiffness, "stiffness")?;
        let damping = require_non_negative_finite(damping, "damping")?;
        let rb_a = self
            .entries
            .get(&handle_a)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown body handle {handle_a}")))?
            .rb_handle;
        let rb_b = self
            .entries
            .get(&handle_b)
            .ok_or_else(|| PyValueError::new_err(format!("Unknown body handle {handle_b}")))?
            .rb_handle;
        let joint = SpringJointBuilder::new(rest_length, stiffness, damping)
            .local_anchor1(Vector::new(ax, ay))
            .local_anchor2(Vector::new(bx, by));
        let jh = self.impulse_joint_set.insert(rb_a, rb_b, joint, true);
        let id = self.next_joint_id()?;
        self.joints.insert(id, jh);
        self.joint_bodies.insert(id, (handle_a, handle_b));
        self.body_joints.entry(handle_a).or_default().push(id);
        if handle_b != handle_a {
            self.body_joints.entry(handle_b).or_default().push(id);
        }
        Ok(id)
    }

    fn remove_joint(&mut self, joint_id: u32) {
        if let Some(jh) = self.joints.remove(&joint_id) {
            self.impulse_joint_set.remove(jh, true);
        }
        if let Some((a, b)) = self.joint_bodies.remove(&joint_id) {
            if let Some(list) = self.body_joints.get_mut(&a) {
                list.retain(|&id| id != joint_id);
                if list.is_empty() {
                    self.body_joints.remove(&a);
                }
            }
            if b != a {
                if let Some(list) = self.body_joints.get_mut(&b) {
                    list.retain(|&id| id != joint_id);
                    if list.is_empty() {
                        self.body_joints.remove(&b);
                    }
                }
            }
        }
    }

    fn joint_count(&self) -> usize {
        self.joints.len()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn circle_spec(r: f32, sensor: bool, group: i32, one_way: bool) -> ShapeSpec {
        (0, (0.0, 0.0), (r, 0.0, 0.0, 0.0, 0.0), None, sensor, 0.5, 0.0, (1, 0xFFFF_FFFF, group), one_way, 0, 0)
    }

    #[test]
    fn test_group_u16_validation() {
        assert_eq!(require_group_u16(0).unwrap(), 0);
        assert_eq!(require_group_u16(65535).unwrap(), 65535);
        assert!(require_group_u16(-1).is_err());
        assert!(require_group_u16(65536).is_err());
    }

    #[test]
    fn test_damping_and_finite_guards() {
        assert!(require_damping_factor(0.0, "d").is_ok());
        assert!(require_damping_factor(1.0, "d").is_ok());
        assert!(require_damping_factor(1.5, "d").is_err());
        assert!(require_damping_factor(-0.1, "d").is_err());
        assert!(require_damping_factor(f32::NAN, "d").is_err());
        assert!(require_positive_finite(f32::NAN, "m").is_err());
        assert!(require_positive_finite(0.0, "m").is_err());
        assert!(require_non_negative_finite(f32::INFINITY, "f").is_err());
    }

    #[test]
    fn test_box_and_segment_validation() {
        assert!(build_shared_shape(SHAPE_BOX, 20.0, 20.0, 15.0, 0.0, 0.0, None).is_err());
        assert!(build_shared_shape(SHAPE_BOX, 20.0, 20.0, 10.0, 0.0, 0.0, None).is_ok());
        assert!(build_shared_shape(SHAPE_BOX, -1.0, 10.0, 0.0, 0.0, 0.0, None).is_err());
        assert!(build_shared_shape(SHAPE_SEGMENT, 0.0, 0.0, 0.0, 0.0, 2.0, None).is_err());
        assert!(build_shared_shape(SHAPE_SEGMENT, 0.0, 0.0, 10.0, 0.0, -1.0, None).is_err());
        assert!(build_shared_shape(SHAPE_SEGMENT, 0.0, 0.0, 10.0, 0.0, 0.0, None).is_ok());
    }

    #[test]
    fn test_polygon_validation() {
        let dup = [(0.0, 0.0), (0.0, 0.0), (0.0, 0.0)];
        assert!(build_shared_shape(SHAPE_POLYGON, 0.0, 0.0, 0.0, 0.0, 0.0, Some(&dup)).is_err());
        let collinear = [(0.0, 0.0), (10.0, 0.0), (20.0, 0.0)];
        assert!(build_shared_shape(SHAPE_POLYGON, 0.0, 0.0, 0.0, 0.0, 0.0, Some(&collinear)).is_err());
        let concave = [(0.0, 0.0), (40.0, 0.0), (40.0, 10.0), (10.0, 10.0), (10.0, 40.0), (0.0, 40.0)];
        assert!(build_shared_shape(SHAPE_POLYGON, 0.0, 0.0, 0.0, 0.0, 0.0, Some(&concave)).is_err());
        let bowtie = [(0.0, 0.0), (40.0, 40.0), (40.0, 0.0), (0.0, 40.0)];
        assert!(build_shared_shape(SHAPE_POLYGON, 0.0, 0.0, 0.0, 0.0, 0.0, Some(&bowtie)).is_err());
        let cw_tri = [(0.0, 0.0), (0.0, 10.0), (10.0, 0.0)];
        assert!(build_shared_shape(SHAPE_POLYGON, 0.0, 0.0, 0.0, 0.0, 0.0, Some(&cw_tri)).is_ok());
    }

    #[test]
    fn test_atomic_mass_and_orphan_joints() {
        let mut w = NativePhysicsWorld::new(0.0, 0.0, 100.0, 4, 1.0, 0.5, 10.0).unwrap();
        let specs: Vec<ShapeSpec> = (0..20).map(|_| circle_spec(4.0, false, 0, false)).collect();
        w.add_body(1, BODY_DYNAMIC, 0.0, 0.0, 0.0, 0.01, false, 0.0, 0.0, 0.0, specs).unwrap();
        let rb = w.rigid_body_set.get(w.entries[&1].rb_handle).unwrap();
        assert!((rb.mass() - 0.01).abs() < 1e-4, "expected mass ~0.01, got {}", rb.mass());

        w.add_body(2, BODY_DYNAMIC, 50.0, 0.0, 0.0, 1.0, false, 0.0, 0.0, 0.0, vec![circle_spec(4.0, false, 0, false)]).unwrap();
        assert!(w.add_body(2, BODY_DYNAMIC, 0.0, 0.0, 0.0, 1.0, false, 0.0, 0.0, 0.0, vec![circle_spec(4.0, false, 0, false)]).is_err());
        let _j = w.add_pin_joint(1, 2, 0.0, 0.0, 0.0, 0.0).unwrap();
        assert_eq!(w.joint_count(), 1);
        w.remove_body(1);
        assert_eq!(w.joint_count(), 0);
        assert!(w.joints.is_empty() && w.joint_bodies.is_empty() && w.body_joints.is_empty());
    }

    #[test]
    fn test_query_aabb_fast_includes_zero_filter() {
        let mut w = NativePhysicsWorld::new(0.0, 0.0, 100.0, 4, 1.0, 0.5, 10.0).unwrap();
        let zero_spec: ShapeSpec = (0, (0.0, 0.0), (10.0, 0.0, 0.0, 0.0, 0.0), None, false, 0.5, 0.0, (0, 0, 0), false, 0, 0);
        w.add_body(7, BODY_STATIC, 0.0, 0.0, 0.0, 0.0, true, 0.0, 0.0, 0.0, vec![zero_spec]).unwrap();
        let hits = w.query_aabb_fast(-20.0, -20.0, 20.0, 20.0).unwrap();
        assert_eq!(hits, vec![7]);
    }
}

#[pyfunction]
fn version() -> &'static str {
    "0.4.0-rapier2d-0.36.1"
}

pub fn init_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(version, m)?)?;
    m.add_class::<NativePhysicsWorld>()?;
    Ok(())
}
