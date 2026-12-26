//! `plyunit._native.physics` — Native Rust 2D physics world powered by `rapier2d`.
//!
//! Compiled only when the optional Cargo feature `rapier` is enabled
//! (`./scripts/build_native_wsl.sh --rapier`).

use std::collections::HashMap;
use std::sync::Mutex;
use std::time::Instant;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use rapier2d::parry::query::ShapeCastOptions;
use rapier2d::pipeline::ModifiableContacts;
use rapier2d::prelude::*;

use crate::buffer::{NativeBuffer, with_i32_slice, with_u32_slice};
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

#[inline]
fn pack_user_data(
    handle: u32,
    layer: u32,
    mask: u32,
    group: i32,
    flags: u16,
) -> u128 {
    let g = (group as u16) as u128;
    (handle as u128)
        | ((layer as u128) << 32)
        | ((mask as u128) << 64)
        | (g << 96)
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
fn query_filter_matches(ud: u128, layer: u32, mask: u32, group: i32) -> bool {
    let g = group as u16;
    let cg = unpack_group(ud);
    if g != 0 && g == cg {
        return false;
    }
    let cl = unpack_layer(ud);
    let cm = unpack_mask(ud);
    ((cl & mask) != 0) || ((layer & cm) != 0)
}

struct PlyunitHooks {
    one_way_enabled: bool,
}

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
        if !self.one_way_enabled {
            return;
        }
        let Some(co1) = context.colliders.get(context.collider1) else {
            return;
        };
        let Some(co2) = context.colliders.get(context.collider2) else {
            return;
        };
        let f1 = unpack_flags(co1.user_data);
        let f2 = unpack_flags(co2.user_data);
        let direction = if (f1 & FLAG_ONE_WAY) != 0 {
            1.0_f32
        } else if (f2 & FLAG_ONE_WAY) != 0 {
            -1.0_f32
        } else {
            return;
        };
        // In a Y-down world, allow contact only when the body approaches from above.
        if let ModifiableContacts::Rigid(ref mut rigid) = context.contacts {
            if rigid.normal.y * direction > -0.5 {
                rigid.solver_contacts.clear();
            }
        }
    }
}

/// Raw collision/overlap event recorded in pure Rust during `PhysicsPipeline::step`.
/// Tuple returned to Python:
/// `(started: bool, is_sensor: bool, handle_a: u32, handle_b: u32, nx: f32, ny: f32, px: f32, py: f32, impulse: f32)`
type RawEvent = (bool, bool, u32, u32, f32, f32, f32, f32, f32);

struct PlyunitEventCollector {
    events: Mutex<Vec<RawEvent>>,
}

impl PlyunitEventCollector {
    fn new() -> Self {
        Self {
            events: Mutex::new(Vec::new()),
        }
    }

    fn into_events(self) -> Vec<RawEvent> {
        self.events.into_inner().unwrap_or_default()
    }
}

impl EventHandler for PlyunitEventCollector {
    fn handle_collision_event(
        &self,
        _bodies: &RigidBodySet,
        colliders: &ColliderSet,
        event: CollisionEvent,
        contact_pair: Option<&ContactPair>,
    ) {
        let (started, h1, h2, flags) = match event {
            CollisionEvent::Started(h1, h2, flags) => (true, h1, h2, flags),
            CollisionEvent::Stopped(h1, h2, flags) => (false, h1, h2, flags),
        };
        let Some(c1) = colliders.get(h1) else {
            return;
        };
        let Some(c2) = colliders.get(h2) else {
            return;
        };
        let id_a = unpack_handle(c1.user_data);
        let id_b = unpack_handle(c2.user_data);
        let is_sensor = flags.contains(CollisionEventFlags::SENSOR)
            || (unpack_flags(c1.user_data) & FLAG_SENSOR) != 0
            || (unpack_flags(c2.user_data) & FLAG_SENSOR) != 0;

        let (mut nx, mut ny, mut px, mut py, mut impulse) = (0.0_f32, 0.0_f32, 0.0_f32, 0.0_f32, 0.0_f32);
        if started && !is_sensor {
            if let Some(pair) = contact_pair {
                if let Some(manifold) = pair.manifolds().first() {
                    nx = manifold.data.normal.x;
                    ny = manifold.data.normal.y;
                    if let Some(pt) = manifold.points.first() {
                        let world_pt = *c1.position() * pt.local_p1;
                        px = world_pt.x;
                        py = world_pt.y;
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

/// Compact 9-tuple shape specification passed from Python (PyO3 supports tuples up to arity 12).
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
);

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
            if p0 <= 0.0 {
                return Err(PyValueError::new_err("CircleShape radius must be > 0"));
            }
            Ok(SharedShape::ball(p0))
        }
        SHAPE_BOX => {
            let hw = (p0 * 0.5).max(1e-4);
            let hh = (p1 * 0.5).max(1e-4);
            if p2 > 0.0 {
                Ok(SharedShape::round_cuboid(
                    (hw - p2).max(1e-4),
                    (hh - p2).max(1e-4),
                    p2,
                ))
            } else {
                Ok(SharedShape::cuboid(hw, hh))
            }
        }
        SHAPE_SEGMENT => {
            let a = Vector::new(p0, p1);
            let b = Vector::new(p2, p3);
            if p4 > 0.0 {
                Ok(SharedShape::capsule(a, b, p4))
            } else {
                Ok(SharedShape::segment(a, b))
            }
        }
        SHAPE_POLYGON => {
            let verts = vertices.ok_or_else(|| {
                PyValueError::new_err("PolygonShape requires vertices")
            })?;
            if verts.len() < 3 {
                return Err(PyValueError::new_err(
                    "PolygonShape needs at least 3 vertices",
                ));
            }
            let pts: Vec<Vector> = verts.iter().map(|&(vx, vy)| Vector::new(vx, vy)).collect();
            SharedShape::convex_hull(&pts).ok_or_else(|| {
                PyValueError::new_err("PolygonShape vertices could not form a convex hull")
            })
        }
        _ => Err(PyValueError::new_err(format!("Unknown shape kind: {kind}"))),
    }
}

fn build_collider(
    spec: &ShapeSpec,
    owner_handle: u32,
    body_kind: u8,
    mass_per_shape: Option<f32>,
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
    ) = spec;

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
        .friction_combine_rule(CoefficientCombineRule::Multiply)
        .restitution(elasticity)
        .restitution_combine_rule(CoefficientCombineRule::Multiply)
        .collision_groups(InteractionGroups::all())
        .solver_groups(InteractionGroups::all())
        .active_hooks(hooks)
        .active_events(ActiveEvents::COLLISION_EVENTS)
        .active_collision_types(
            ActiveCollisionTypes::default()
                | ActiveCollisionTypes::KINEMATIC_KINEMATIC
                | ActiveCollisionTypes::KINEMATIC_FIXED,
        )
        .user_data(pack_user_data(owner_handle, layer, mask, group, flags));

    if let Some(m) = mass_per_shape {
        if !effective_sensor {
            builder = builder.mass(m.max(0.001));
        }
    }
    Ok(builder.build())
}

struct StoreSyncLists {
    kinematics: Vec<(u32, i32)>,
    kin_index: HashMap<u32, usize>,
    dynamics: Vec<(u32, i32)>,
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

    fn insert(&mut self, handle: u32, slot: i32, is_dynamic: bool) {
        let (vec, idx_map) = if is_dynamic {
            (&mut self.dynamics, &mut self.dyn_index)
        } else {
            (&mut self.kinematics, &mut self.kin_index)
        };
        if let Some(&pos) = idx_map.get(&handle) {
            vec[pos].1 = slot;
        } else {
            idx_map.insert(handle, vec.len());
            vec.push((handle, slot));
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
    one_way_enabled: bool,
    pending_query_colliders: Vec<ColliderHandle>,

    entries: HashMap<u32, BodyEntry>,
    joints: HashMap<u32, ImpulseJointHandle>,
    next_joint_handle: u32,

    // Persistent handle<->slot bindings grouped by opaque NativeTransformStore address
    // (never dereferenced; callers always pass `&NativeTransformStore` / `&mut`).
    store_bindings: HashMap<usize, StoreSyncLists>,
    handle_to_store: HashMap<u32, (usize, bool)>,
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
    ) -> Self {
        let mut params = IntegrationParameters::default();
        params.length_unit = length_unit.max(1e-3);
        params.num_solver_iterations = iterations.max(1);
        let sleep_enabled = sleep_time_threshold > 0.0 && sleep_time_threshold.is_finite();
        Self {
            gravity: Vector::new(gravity_x, gravity_y),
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
            world_damping: damping.max(0.0),
            sleep_enabled,
            sleep_time_threshold: sleep_time_threshold.max(0.0),
            idle_speed_threshold: idle_speed_threshold.max(0.0),
            one_way_enabled: false,
            pending_query_colliders: Vec::new(),
            entries: HashMap::new(),
            joints: HashMap::new(),
            next_joint_handle: 1,
            store_bindings: HashMap::new(),
            handle_to_store: HashMap::new(),
        }
    }

    #[getter]
    fn gravity(&self) -> (f32, f32) {
        (self.gravity.x, self.gravity.y)
    }

    fn set_gravity(&mut self, gx: f32, gy: f32) {
        if self.gravity.x == gx && self.gravity.y == gy {
            return;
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
    }

    fn set_iterations(&mut self, iterations: usize) {
        self.integration_parameters.num_solver_iterations = iterations.max(1);
    }

    fn set_damping(&mut self, damping: f32) {
        self.world_damping = damping.max(0.0);
    }

    fn set_sleeping(&mut self, enabled: bool, threshold: f32) {
        self.sleep_enabled = enabled && threshold > 0.0 && threshold.is_finite();
        if self.sleep_enabled {
            self.sleep_time_threshold = threshold;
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
    }

    fn set_one_way_enabled(&mut self, enabled: bool) {
        self.one_way_enabled = enabled;
    }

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
            .linear_damping(linear_damping.max(0.0))
            .angular_damping(angular_damping.max(0.0))
            .user_data(handle as u128);
        if fixed_rotation {
            rb_builder = rb_builder.lock_rotations();
        }
        let mut rb = rb_builder.build();
        if kind == BODY_DYNAMIC {
            self.apply_sleep_settings_to_body(&mut rb);
        }
        let rb_handle = self.rigid_body_set.insert(rb);

        let solid_count = shapes.iter().filter(|s| !s.4).count();
        let mass_per_shape = if kind == BODY_DYNAMIC && solid_count > 0 {
            Some(mass.max(0.01) / (solid_count as f32))
        } else {
            None
        };

        let mut col_handles = Vec::with_capacity(shapes.len());
        for spec in &shapes {
            match build_collider(spec, handle, kind, mass_per_shape) {
                Ok(col) => {
                    let ch = self.collider_set.insert_with_parent(
                        col,
                        rb_handle,
                        &mut self.rigid_body_set,
                    );
                    col_handles.push(ch);
                }
                Err(e) => {
                    self.rigid_body_set.remove(
                        rb_handle,
                        &mut self.island_manager,
                        &mut self.collider_set,
                        &mut self.impulse_joint_set,
                        &mut self.multibody_joint_set,
                        &mut self.soft_body_set,
                        true,
                    );
                    return Err(e);
                }
            }
        }

        self.pending_query_colliders.extend_from_slice(&col_handles);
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
        let store_key = store as *const NativeTransformStore as usize;
        let lists = self
            .store_bindings
            .entry(store_key)
            .or_insert_with(StoreSyncLists::new);
        lists.insert(handle, slot, is_dynamic);
        self.handle_to_store.insert(handle, (store_key, is_dynamic));
    }

    fn unbind_transform_slot(&mut self, handle: u32) {
        self.unbind_internal(handle);
    }

    fn sync_bound_kinematics(&mut self, store: &NativeTransformStore, dt: f32) {
        let store_key = store as *const NativeTransformStore as usize;
        let Some(lists) = self.store_bindings.get(&store_key) else {
            return;
        };
        if lists.kinematics.is_empty() {
            return;
        }
        let two_pi = 2.0 * std::f32::consts::PI;
        for &(handle, slot) in &lists.kinematics {
            if slot < 0 {
                continue;
            }
            let Some((wx, wy, wrot)) = store.read_world_pose(slot as usize) else {
                continue;
            };
            let Some(entry) = self.entries.get(&handle) else {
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
    }

    fn sync_bound_dynamics(&self, store: &mut NativeTransformStore) -> NativeBuffer {
        let store_key = store as *const NativeTransformStore as usize;
        let Some(lists) = self.store_bindings.get(&store_key) else {
            return NativeBuffer::from_i32_vec(Vec::new());
        };
        if lists.dynamics.is_empty() {
            return NativeBuffer::from_i32_vec(Vec::new());
        }
        let mut moved = Vec::with_capacity(lists.dynamics.len());
        for &(handle, slot) in &lists.dynamics {
            if slot < 0 {
                continue;
            }
            let Some(entry) = self.entries.get(&handle) else {
                continue;
            };
            if entry.kind != BODY_DYNAMIC {
                continue;
            }
            if store.apply_physics_world_pose(
                slot as usize,
                entry.x as f64,
                entry.y as f64,
                entry.angle_deg as f64,
                entry.prev_x as f64,
                entry.prev_y as f64,
                entry.prev_angle_deg as f64,
            ) {
                moved.push(slot);
            }
        }
        NativeBuffer::from_i32_vec(moved)
    }

    fn remove_body(&mut self, handle: u32) {
        self.unbind_internal(handle);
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

    fn replace_shapes(
        &mut self,
        handle: u32,
        mass: f32,
        fixed_rotation: bool,
        shapes: Vec<ShapeSpec>,
    ) -> PyResult<()> {
        let Some(entry) = self.entries.get_mut(&handle) else {
            return Ok(());
        };
        let rb_handle = entry.rb_handle;
        let kind = entry.kind;
        for ch in entry.colliders.drain(..) {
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
        }
        let solid_count = shapes.iter().filter(|s| !s.4).count();
        let mass_per_shape = if kind == BODY_DYNAMIC && solid_count > 0 {
            Some(mass.max(0.01) / (solid_count as f32))
        } else {
            None
        };
        for spec in &shapes {
            let col = build_collider(spec, handle, kind, mass_per_shape)?;
            let ch = self.collider_set.insert_with_parent(
                col,
                rb_handle,
                &mut self.rigid_body_set,
            );
            entry.colliders.push(ch);
            self.pending_query_colliders.push(ch);
        }
        Ok(())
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

    fn apply_force(&mut self, handle: u32, fx: f32, fy: f32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.add_force(Vector::new(fx, fy), true);
            }
        }
    }

    fn apply_force_at_point(&mut self, handle: u32, fx: f32, fy: f32, px: f32, py: f32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.add_force_at_point(Vector::new(fx, fy), Vector::new(px, py), true);
            }
        }
    }

    fn apply_impulse(&mut self, handle: u32, ix: f32, iy: f32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.apply_impulse(Vector::new(ix, iy), true);
            }
        }
    }

    fn apply_impulse_at_point(&mut self, handle: u32, ix: f32, iy: f32, px: f32, py: f32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.apply_impulse_at_point(Vector::new(ix, iy), Vector::new(px, py), true);
            }
        }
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

    fn set_velocity(&mut self, handle: u32, vx: f32, vy: f32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.set_linvel(Vector::new(vx, vy), true);
            }
        }
    }

    fn get_angular_velocity(&self, handle: u32) -> f32 {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get(entry.rb_handle) {
                return rb.angvel() * RAD_TO_DEG;
            }
        }
        0.0
    }

    fn set_angular_velocity(&mut self, handle: u32, deg_per_sec: f32) {
        if let Some(entry) = self.entries.get(&handle) {
            if let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) {
                rb.set_angvel(deg_per_sec * DEG_TO_RAD, true);
            }
        }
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
    ) {
        let Some(entry) = self.entries.get_mut(&handle) else {
            return;
        };
        let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) else {
            return;
        };
        if let (Some(nx), Some(ny)) = (x, y) {
            rb.set_translation(Vector::new(nx, ny), true);
            entry.prev_x = nx;
            entry.x = nx;
            entry.prev_y = ny;
            entry.y = ny;
            self.pending_query_colliders
                .extend_from_slice(&entry.colliders);
        }
        if let Some(rot) = rotation_deg {
            rb.set_rotation(Rotation::from_angle(rot * DEG_TO_RAD), true);
            entry.prev_angle_deg = rot;
            entry.angle_deg = rot;
            self.pending_query_colliders
                .extend_from_slice(&entry.colliders);
        }
        if let (Some(nvx), Some(nvy)) = (vx, vy) {
            rb.set_linvel(Vector::new(nvx, nvy), true);
        }
    }

    fn set_kinematic_target(&mut self, handle: u32, tx: f32, ty: f32, trot_deg: f32, dt: f32) {
        let Some(entry) = self.entries.get(&handle) else {
            return;
        };
        let Some(rb) = self.rigid_body_set.get_mut(entry.rb_handle) else {
            return;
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
    }

    /// Batch-read kinematic/area target poses directly from `NativeTransformStore` in Rust.
    fn sync_kinematics_from_store(
        &mut self,
        store: &NativeTransformStore,
        handles_buf: &Bound<'_, PyAny>,
        slots_buf: &Bound<'_, PyAny>,
        dt: f32,
    ) -> PyResult<()> {
        let two_pi = 2.0 * std::f32::consts::PI;
        with_u32_slice(handles_buf, 0, "handles", |handles| {
            with_i32_slice(slots_buf, 0, "slots", |slots| {
                let n = handles.len().min(slots.len());
                for i in 0..n {
                    let slot = slots[i];
                    if slot < 0 {
                        continue;
                    }
                    let Some((wx, wy, wrot)) = store.read_world_pose(slot as usize) else {
                        continue;
                    };
                    let Some(entry) = self.entries.get(&handles[i]) else {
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
                Ok(())
            })
        })
    }

    /// Advance Rapier physics by `dt` seconds with the GIL released (safe for Rayon `parallel`).
    /// Returns `(step_ms, active_body_count, sleeping_body_count, collider_count, events)`.
    fn step(
        &mut self,
        py: Python<'_>,
        dt: f32,
    ) -> (f64, usize, usize, usize, Vec<RawEvent>) {
        self.integration_parameters.dt = dt;
        let world_damping = self.world_damping;
        let one_way = self.one_way_enabled;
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

            let hooks = PlyunitHooks {
                one_way_enabled: one_way,
            };
            let collector = PlyunitEventCollector::new();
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
        (step_ms, active_count, sleeping_count, collider_count, events)
    }

    /// Batch-write dynamic body poses directly into `NativeTransformStore` in Rust.
    /// Returns `NativeBuffer("i32", (k,))` of moved slot indices for `SpatialIndex`.
    fn sync_dynamics_to_store(
        &self,
        store: &mut NativeTransformStore,
        handles_buf: &Bound<'_, PyAny>,
        slots_buf: &Bound<'_, PyAny>,
    ) -> PyResult<NativeBuffer> {
        let mut moved = Vec::new();
        with_u32_slice(handles_buf, 0, "handles", |handles| {
            with_i32_slice(slots_buf, 0, "slots", |slots| {
                let n = handles.len().min(slots.len());
                moved.reserve(n);
                for i in 0..n {
                    let slot = slots[i];
                    if slot < 0 {
                        continue;
                    }
                    let Some(entry) = self.entries.get(&handles[i]) else {
                        continue;
                    };
                    if entry.kind != BODY_DYNAMIC {
                        continue;
                    }
                    if store.apply_physics_world_pose(
                        slot as usize,
                        entry.x as f64,
                        entry.y as f64,
                        entry.angle_deg as f64,
                        entry.prev_x as f64,
                        entry.prev_y as f64,
                        entry.prev_angle_deg as f64,
                    ) {
                        moved.push(slot);
                    }
                }
                Ok(())
            })
        })?;
        Ok(NativeBuffer::from_i32_vec(moved))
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
        for pair in self.narrow_phase.contact_pairs() {
            if !pair.has_any_active_contact() {
                continue;
            }
            let Some(c1) = self.collider_set.get(pair.collider1) else {
                continue;
            };
            let pos1 = *c1.position();
            for manifold in pair.manifolds() {
                for cp in &manifold.points {
                    if cp.dist <= 0.0 {
                        let wp = pos1 * cp.local_p1;
                        pts.push((wp.x, wp.y));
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
    ) -> Vec<u32> {
        self.flush_broad_phase();
        let qp = self.broad_phase.as_query_pipeline(
            self.narrow_phase.query_dispatcher(),
            &self.rigid_body_set,
            &self.collider_set,
            QueryFilter::default(),
        );
        let mut seen = Vec::new();
        if max_distance <= 0.0 {
            let pt = Vector::new(x, y);
            for (_, co) in qp.intersect_point(pt) {
                if !query_filter_matches(co.user_data, layer, mask, group) {
                    continue;
                }
                let h = unpack_handle(co.user_data);
                if !seen.contains(&h) {
                    seen.push(h);
                }
            }
        } else {
            let pt = Vector::new(x, y);
            let aabb = Aabb::new(
                Vector::new(x - max_distance, y - max_distance),
                Vector::new(x + max_distance, y + max_distance),
            );
            for (_, co) in qp.intersect_aabb_conservative(aabb) {
                if !query_filter_matches(co.user_data, layer, mask, group) {
                    continue;
                }
                if co.shape().distance_to_point(co.position(), pt, true) <= max_distance {
                    let h = unpack_handle(co.user_data);
                    if !seen.contains(&h) {
                        seen.push(h);
                    }
                }
            }
        }
        seen
    }

    #[pyo3(signature = (sx, sy, ex, ey, radius, layer, mask, group))]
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
    ) -> Vec<(u32, f32, f32, f32)> {
        self.flush_broad_phase();
        let dx = ex - sx;
        let dy = ey - sy;
        let len = (dx * dx + dy * dy).sqrt();
        if len <= 1e-6 {
            return Vec::new();
        }
        let qp = self.broad_phase.as_query_pipeline(
            self.narrow_phase.query_dispatcher(),
            &self.rigid_body_set,
            &self.collider_set,
            QueryFilter::default(),
        );
        let mut hits: Vec<(u32, f32, f32, f32)> = Vec::new();
        if radius <= 0.0 {
            let ray = Ray::new(Vector::new(sx, sy), Vector::new(dx / len, dy / len));
            for (_, co, inter) in qp.intersect_ray(ray, len, true) {
                if !query_filter_matches(co.user_data, layer, mask, group) {
                    continue;
                }
                let alpha = (inter.time_of_impact / len).clamp(0.0, 1.0);
                hits.push((
                    unpack_handle(co.user_data),
                    alpha,
                    inter.normal.x,
                    inter.normal.y,
                ));
            }
        } else {
            let ball = Ball::new(radius);
            let start_pose = Pose::translation(sx, sy);
            let vel = Vector::new(dx, dy);
            let opts = ShapeCastOptions::with_max_time_of_impact(1.0);
            let min_x = sx.min(ex) - radius;
            let min_y = sy.min(ey) - radius;
            let max_x = sx.max(ex) + radius;
            let max_y = sy.max(ey) + radius;
            let aabb = Aabb::new(Vector::new(min_x, min_y), Vector::new(max_x, max_y));
            let dispatcher = self.narrow_phase.query_dispatcher();
            for (_, co) in qp.intersect_aabb_conservative(aabb) {
                if !query_filter_matches(co.user_data, layer, mask, group) {
                    continue;
                }
                let pos12 = co.position().inv_mul(&start_pose);
                let vel12 = co.position().rotation.inverse() * vel;
                if let Ok(Some(hit)) =
                    dispatcher.cast_shapes(&pos12, vel12, co.shape(), &ball, opts)
                {
                    let world_normal = co.position().rotation * hit.normal1;
                    hits.push((
                        unpack_handle(co.user_data),
                        hit.time_of_impact.clamp(0.0, 1.0),
                        world_normal.x,
                        world_normal.y,
                    ));
                }
            }
        }
        hits.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
        let mut dedup = Vec::with_capacity(hits.len());
        let mut seen = Vec::with_capacity(hits.len());
        for hit in hits {
            if !seen.contains(&hit.0) {
                seen.push(hit.0);
                dedup.push(hit);
            }
        }
        dedup
    }

    /// Swept shape cast (Circle or Box) from `(sx, sy)` to `(ex, ey)` at `rotation_deg`.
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
    ) -> PyResult<Vec<(u32, f32, f32, f32, f32, f32)>> {
        self.flush_broad_phase();
        let shape = build_shared_shape(shape_kind, p0, p1, 0.0, 0.0, 0.0, None)?;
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
        opts.stop_at_penetration = false;
        let mut hits: Vec<(u32, f32, f32, f32, f32, f32)> = Vec::new();

        for (_, co) in qp.intersect_aabb_conservative(swept_aabb) {
            let h = unpack_handle(co.user_data);
            if exclude_handle != 0 && h == exclude_handle {
                continue;
            }
            if !query_filter_matches(co.user_data, layer, mask, group) {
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
        let mut seen = Vec::with_capacity(hits.len());
        for hit in hits {
            if !seen.contains(&hit.0) {
                seen.push(hit.0);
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
    ) -> Vec<u32> {
        self.flush_broad_phase();
        let aabb = Aabb::new(Vector::new(min_x, min_y), Vector::new(max_x, max_y));
        let qp = self.broad_phase.as_query_pipeline(
            self.narrow_phase.query_dispatcher(),
            &self.rigid_body_set,
            &self.collider_set,
            QueryFilter::default(),
        );
        let mut seen = Vec::new();
        for (_, co) in qp.intersect_aabb_conservative(aabb) {
            if !query_filter_matches(co.user_data, layer, mask, group) {
                continue;
            }
            let h = unpack_handle(co.user_data);
            if !seen.contains(&h) {
                seen.push(h);
            }
        }
        seen
    }

    fn query_aabb_fast(&mut self, min_x: f32, min_y: f32, max_x: f32, max_y: f32) -> Vec<u32> {
        self.area_query(min_x, min_y, max_x, max_y, 0xFFFF_FFFF, 0xFFFF_FFFF, 0)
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
        let id = self.next_joint_handle;
        self.next_joint_handle += 1;
        self.joints.insert(id, jh);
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
        let effective_stiffness = if stiffness > 0.0 { stiffness } else { 1000.0 };
        let joint = SpringJointBuilder::new(rest_length.max(0.0), effective_stiffness, damping.max(0.0))
            .local_anchor1(Vector::new(ax, ay))
            .local_anchor2(Vector::new(bx, by));
        let jh = self.impulse_joint_set.insert(rb_a, rb_b, joint, true);
        let id = self.next_joint_handle;
        self.next_joint_handle += 1;
        self.joints.insert(id, jh);
        Ok(id)
    }

    fn remove_joint(&mut self, joint_id: u32) {
        if let Some(jh) = self.joints.remove(&joint_id) {
            self.impulse_joint_set.remove(jh, true);
        }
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
