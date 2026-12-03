/* particle_fast — CPython C extension for ParticlePool SoA simulation,
 * O(1) tilemap grid collision, compaction, spritesheet animation, and
 * direct FrameBuffer submission.
 */

#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <math.h>
#include <stdint.h>
#include <string.h>

#include "plyunit_native_internal.h"

#define PARTICLE_VIEWS_NAME "plyunit.particle_views"
#define P_N_ARRAYS 28
#define FB_N_ARRAYS 14

enum {
    P_POS_X = 0,
    P_POS_Y,
    P_VEL_X,
    P_VEL_Y,
    P_AGE,
    P_LIFETIME,
    P_DECAY_RATE,
    P_SIZE,
    P_ROTATION,
    P_ANGULAR_VEL,
    P_TINT,
    P_ACC_X,
    P_ACC_Y,
    P_VEL_CAP_X,
    P_VEL_CAP_Y,
    P_NORM_X,
    P_NORM_Y,
    P_BOUNCE,
    P_COLLIDES,
    P_BEHAVIOR_ID,
    P_HAS_TEXTURE,
    P_TEXTURES,
    P_SOURCE_RECT,
    P_HAS_SOURCE,
    P_ANIM_ID,
    P_ANIM_FPS,
    P_ANIM_LOOP,
    P_ANIM_PHASE
};

typedef struct {
    Py_buffer b[P_N_ARRAYS];
    Py_ssize_t capacity;
} ParticleViews;

typedef struct {
    Py_buffer b[FB_N_ARRAYS];
    float *pos;
    float *size;
    float *origin;
    float *rot;
    uint8_t *rgba;
    float *uv;
    int32_t *tex;
    float *sort;
    int32_t *layer;
    int32_t *state;
    int32_t *pass;
    int32_t *submit;
    uint8_t *depth;
    uint8_t *screen;
} FbSliceViews;

static void release_views(ParticleViews *v)
{
    for (int k = 0; k < P_N_ARRAYS; k++) {
        if (v->b[k].obj != NULL) {
            PyBuffer_Release(&v->b[k]);
            v->b[k].obj = NULL;
        }
    }
}

static void capsule_free(PyObject *cap)
{
    ParticleViews *v = (ParticleViews *)PyCapsule_GetPointer(cap, PARTICLE_VIEWS_NAME);
    if (v != NULL) {
        release_views(v);
        PyMem_Free(v);
    }
}

static void release_fb_views(FbSliceViews *fb)
{
    for (int k = 0; k < FB_N_ARRAYS; k++) {
        if (fb->b[k].obj != NULL) {
            PyBuffer_Release(&fb->b[k]);
            fb->b[k].obj = NULL;
        }
    }
}

static int acquire_fb_views(
    PyObject *const *arr_objs,
    Py_ssize_t fb_capacity,
    FbSliceViews *out)
{
    static const Py_ssize_t min_bytes[FB_N_ARRAYS] = {
        2 * 4, /* pos_xy */
        2 * 4, /* size_wh */
        2 * 4, /* origin_xy */
        4,     /* rotation_deg */
        4,     /* rgba */
        4 * 4, /* uv_rect */
        4,     /* tex_id */
        4,     /* sort_key */
        4,     /* layer */
        4,     /* state_id */
        4,     /* pass_hash */
        4,     /* submit_index */
        1,     /* depth_sorted */
        1,     /* screen_space */
    };
    memset(out, 0, sizeof(*out));
    for (int k = 0; k < FB_N_ARRAYS; k++) {
        if (PyObject_GetBuffer(arr_objs[k], &out->b[k], PyBUF_WRITABLE) < 0) {
            release_fb_views(out);
            return -1;
        }
        if (out->b[k].len < fb_capacity * min_bytes[k]) {
            PyErr_Format(
                PyExc_ValueError,
                "fb buffer #%d too small: %zd < %zd",
                k,
                (Py_ssize_t)out->b[k].len,
                fb_capacity * min_bytes[k]);
            release_fb_views(out);
            return -1;
        }
    }
    out->pos = (float *)out->b[0].buf;
    out->size = (float *)out->b[1].buf;
    out->origin = (float *)out->b[2].buf;
    out->rot = (float *)out->b[3].buf;
    out->rgba = (uint8_t *)out->b[4].buf;
    out->uv = (float *)out->b[5].buf;
    out->tex = (int32_t *)out->b[6].buf;
    out->sort = (float *)out->b[7].buf;
    out->layer = (int32_t *)out->b[8].buf;
    out->state = (int32_t *)out->b[9].buf;
    out->pass = (int32_t *)out->b[10].buf;
    out->submit = (int32_t *)out->b[11].buf;
    out->depth = (uint8_t *)out->b[12].buf;
    out->screen = (uint8_t *)out->b[13].buf;
    return 0;
}

/* pool_bind(*arrays_28, capacity) -> capsule */
static PyObject *py_pool_bind(PyObject *self, PyObject *const *args, Py_ssize_t nargs)
{
    static const Py_ssize_t item_bytes[P_N_ARRAYS] = {
        4,                          /* pos_x */
        4,                          /* pos_y */
        4,                          /* vel_x */
        4,                          /* vel_y */
        4,                          /* age */
        4,                          /* lifetime */
        4,                          /* decay_rate */
        4,                          /* size */
        4,                          /* rotation */
        4,                          /* angular_velocity */
        4,                          /* tint (uint8 x4) */
        4,                          /* acc_x */
        4,                          /* acc_y */
        4,                          /* vel_cap_x */
        4,                          /* vel_cap_y */
        4,                          /* norm_x */
        4,                          /* norm_y */
        4,                          /* bounce */
        1,                          /* collides */
        4,                          /* behavior_id */
        1,                          /* has_texture */
        (Py_ssize_t)sizeof(PyObject *), /* textures */
        16,                         /* source_rect (float32 x4) */
        1,                          /* has_source */
        4,                          /* anim_id */
        4,                          /* anim_fps */
        1,                          /* anim_loop */
        4,                          /* anim_phase */
    };
    Py_ssize_t capacity;
    ParticleViews *v;
    PyObject *cap;

    (void)self;
    if (nargs != P_N_ARRAYS + 1) {
        PyErr_Format(
            PyExc_TypeError,
            "pool_bind expects %d arguments, got %zd",
            P_N_ARRAYS + 1,
            nargs);
        return NULL;
    }
    capacity = PyLong_AsSsize_t(args[P_N_ARRAYS]);
    if (capacity < 0 && PyErr_Occurred()) {
        return NULL;
    }
    if (capacity <= 0) {
        PyErr_SetString(PyExc_ValueError, "capacity must be > 0");
        return NULL;
    }

    v = PyMem_Calloc(1, sizeof(ParticleViews));
    if (v == NULL) {
        return PyErr_NoMemory();
    }

    for (int k = 0; k < P_N_ARRAYS; k++) {
        int flags = (k == P_TEXTURES) ? (PyBUF_WRITABLE | PyBUF_FORMAT) : PyBUF_WRITABLE;
        if (PyObject_GetBuffer(args[k], &v->b[k], flags) < 0) {
            release_views(v);
            PyMem_Free(v);
            return NULL;
        }
        if (k == P_TEXTURES) {
            if (v->b[k].format == NULL || v->b[k].format[0] != 'O' ||
                v->b[k].itemsize != (Py_ssize_t)sizeof(PyObject *)) {
                PyErr_SetString(
                    PyExc_TypeError,
                    "textures buffer must be contiguous dtype=object array");
                release_views(v);
                PyMem_Free(v);
                return NULL;
            }
        }
        if (v->b[k].len < capacity * item_bytes[k]) {
            PyErr_Format(
                PyExc_ValueError,
                "particle buffer #%d too small: %zd < %zd",
                k,
                (Py_ssize_t)v->b[k].len,
                capacity * item_bytes[k]);
            release_views(v);
            PyMem_Free(v);
            return NULL;
        }
    }
    v->capacity = capacity;

    cap = PyCapsule_New(v, PARTICLE_VIEWS_NAME, capsule_free);
    if (cap == NULL) {
        release_views(v);
        PyMem_Free(v);
        return NULL;
    }
    return cap;
}

/* step_age_rot(pool_cap, n, dt) -> None */
static PyObject *py_step_age_rot(
    PyObject *self, PyObject *const *args, Py_ssize_t nargs)
{
    ParticleViews *v;
    Py_ssize_t n;
    float dt;
    float *age, *decay_rate, *rotation, *angular_vel;

    (void)self;
    if (nargs != 3) {
        PyErr_Format(PyExc_TypeError, "step_age_rot expects 3 args, got %zd", nargs);
        return NULL;
    }
    v = (ParticleViews *)PyCapsule_GetPointer(args[0], PARTICLE_VIEWS_NAME);
    if (v == NULL) {
        return NULL;
    }
    n = PyLong_AsSsize_t(args[1]);
    if (n < 0 || n > v->capacity) {
        if (!PyErr_Occurred()) {
            PyErr_SetString(PyExc_ValueError, "n out of bounds");
        }
        return NULL;
    }
    dt = (float)PyFloat_AsDouble(args[2]);
    if (PyErr_Occurred()) {
        return NULL;
    }

    age = (float *)v->b[P_AGE].buf;
    decay_rate = (float *)v->b[P_DECAY_RATE].buf;
    rotation = (float *)v->b[P_ROTATION].buf;
    angular_vel = (float *)v->b[P_ANGULAR_VEL].buf;

    for (Py_ssize_t i = 0; i < n; i++) {
        age[i] += dt * decay_rate[i];
        rotation[i] += angular_vel[i] * dt;
    }
    Py_RETURN_NONE;
}

static inline float apply_drag(float vel, float amount)
{
    float mag;
    if (amount <= 0.0f || vel == 0.0f) {
        return vel;
    }
    mag = fabsf(vel) - amount;
    if (mag <= 0.0f) {
        return 0.0f;
    }
    return (vel > 0.0f) ? mag : -mag;
}

static inline int grid_is_solid(
    const uint8_t *grid,
    int origin_gx,
    int origin_gy,
    int grid_w,
    int grid_h,
    float inv_ts,
    float x,
    float y,
    int *out_gx,
    int *out_gy)
{
    int gx = (int)floorf(x * inv_ts);
    int gy = (int)floorf(y * inv_ts);
    int lx = gx - origin_gx;
    int ly = gy - origin_gy;
    if (lx < 0 || ly < 0 || lx >= grid_w || ly >= grid_h) {
        return 0;
    }
    if (grid[ly * grid_w + lx] == 0) {
        return 0;
    }
    *out_gx = gx;
    *out_gy = gy;
    return 1;
}

static int query_cb_rect(
    PyObject *cb,
    float x,
    float y,
    int axis,
    float *out_lo,
    float *out_hi,
    int *out_hit)
{
    PyObject *px_obj = PyFloat_FromDouble((double)x);
    PyObject *py_obj = PyFloat_FromDouble((double)y);
    PyObject *call_args[2];
    PyObject *res;
    PyObject *seq;

    if (px_obj == NULL || py_obj == NULL) {
        Py_XDECREF(px_obj);
        Py_XDECREF(py_obj);
        return -1;
    }
    call_args[0] = px_obj;
    call_args[1] = py_obj;
    res = PyObject_Vectorcall(cb, call_args, 2, NULL);
    Py_DECREF(px_obj);
    Py_DECREF(py_obj);
    if (res == NULL) {
        return -1;
    }
    if (res == Py_None) {
        Py_DECREF(res);
        *out_hit = 0;
        return 0;
    }
    seq = PySequence_Fast(res, "collision callback must return None or a 4-tuple");
    Py_DECREF(res);
    if (seq == NULL) {
        return -1;
    }
    if (PySequence_Fast_GET_SIZE(seq) < 4) {
        Py_DECREF(seq);
        PyErr_SetString(
            PyExc_ValueError, "collision callback rect must have 4 elements");
        return -1;
    }
    PyObject **items = PySequence_Fast_ITEMS(seq);
    *out_lo = (float)PyFloat_AsDouble(items[axis]);
    *out_hi = (float)PyFloat_AsDouble(items[axis + 2]);
    Py_DECREF(seq);
    if (PyErr_Occurred()) {
        return -1;
    }
    *out_hit = 1;
    return 0;
}

/* step_physics(pool_cap, n, dt, solid_grid_or_none,
 *              origin_gx, origin_gy, grid_w, grid_h, tile_size, eps, query_cb_or_none)
 */
static PyObject *py_step_physics(
    PyObject *self, PyObject *const *args, Py_ssize_t nargs)
{
    ParticleViews *v;
    Py_ssize_t n;
    float dt, tile_size, eps, inv_ts;
    int origin_gx, origin_gy, grid_w, grid_h;
    PyObject *query_cb = NULL;
    Py_buffer grid_buf = {0};
    const uint8_t *solid_grid = NULL;

    float *pos_x, *pos_y, *vel_x, *vel_y;
    float *acc_x, *acc_y, *norm_x, *norm_y;
    float *cap_x, *cap_y, *bounce;
    uint8_t *collides;

    (void)self;
    if (nargs != 11) {
        PyErr_Format(PyExc_TypeError, "step_physics expects 11 args, got %zd", nargs);
        return NULL;
    }
    v = (ParticleViews *)PyCapsule_GetPointer(args[0], PARTICLE_VIEWS_NAME);
    if (v == NULL) {
        return NULL;
    }
    n = PyLong_AsSsize_t(args[1]);
    if (n < 0 || n > v->capacity) {
        if (!PyErr_Occurred()) {
            PyErr_SetString(PyExc_ValueError, "n out of bounds");
        }
        return NULL;
    }
    dt = (float)PyFloat_AsDouble(args[2]);
    origin_gx = (int)PyLong_AsLong(args[4]);
    origin_gy = (int)PyLong_AsLong(args[5]);
    grid_w = (int)PyLong_AsLong(args[6]);
    grid_h = (int)PyLong_AsLong(args[7]);
    tile_size = (float)PyFloat_AsDouble(args[8]);
    eps = (float)PyFloat_AsDouble(args[9]);
    if (PyErr_Occurred()) {
        return NULL;
    }
    if (args[10] != Py_None) {
        if (!PyCallable_Check(args[10])) {
            PyErr_SetString(PyExc_TypeError, "query_cb must be callable or None");
            return NULL;
        }
        query_cb = args[10];
    }

    if (args[3] != Py_None) {
        if (grid_w <= 0 || grid_h <= 0 || tile_size <= 0.0f) {
            PyErr_SetString(PyExc_ValueError, "invalid tile grid dimensions");
            return NULL;
        }
        if (PyObject_GetBuffer(args[3], &grid_buf, PyBUF_SIMPLE) < 0) {
            return NULL;
        }
        if (grid_buf.len < (Py_ssize_t)grid_w * (Py_ssize_t)grid_h) {
            PyBuffer_Release(&grid_buf);
            PyErr_SetString(PyExc_ValueError, "solid_grid buffer too small");
            return NULL;
        }
        solid_grid = (const uint8_t *)grid_buf.buf;
    }

    pos_x = (float *)v->b[P_POS_X].buf;
    pos_y = (float *)v->b[P_POS_Y].buf;
    vel_x = (float *)v->b[P_VEL_X].buf;
    vel_y = (float *)v->b[P_VEL_Y].buf;
    acc_x = (float *)v->b[P_ACC_X].buf;
    acc_y = (float *)v->b[P_ACC_Y].buf;
    norm_x = (float *)v->b[P_NORM_X].buf;
    norm_y = (float *)v->b[P_NORM_Y].buf;
    cap_x = (float *)v->b[P_VEL_CAP_X].buf;
    cap_y = (float *)v->b[P_VEL_CAP_Y].buf;
    bounce = (float *)v->b[P_BOUNCE].buf;
    collides = (uint8_t *)v->b[P_COLLIDES].buf;

    inv_ts = (tile_size > 0.0f) ? (1.0f / tile_size) : 0.0f;

    for (Py_ssize_t i = 0; i < n; i++) {
        float vx = apply_drag(vel_x[i] + acc_x[i] * dt, norm_x[i] * dt);
        float vy = apply_drag(vel_y[i] + acc_y[i] * dt, norm_y[i] * dt);
        float cx = fabsf(cap_x[i]);
        float cy = fabsf(cap_y[i]);
        float dx, dy, px, py;

        if (vx > cx) vx = cx;
        else if (vx < -cx) vx = -cx;
        if (vy > cy) vy = cy;
        else if (vy < -cy) vy = -cy;

        dx = vx * dt;
        dy = vy * dt;
        px = pos_x[i] + dx;
        py = pos_y[i];

        if (collides[i] != 0) {
            if (solid_grid != NULL) {
                int gx = 0, gy = 0;
                if (dx != 0.0f && grid_is_solid(
                        solid_grid, origin_gx, origin_gy, grid_w, grid_h,
                        inv_ts, px, py, &gx, &gy)) {
                    px = (dx > 0.0f)
                        ? ((float)gx * tile_size - eps)
                        : ((float)(gx + 1) * tile_size + eps);
                    vx *= -bounce[i];
                }
                py += dy;
                if (dy != 0.0f && grid_is_solid(
                        solid_grid, origin_gx, origin_gy, grid_w, grid_h,
                        inv_ts, px, py, &gx, &gy)) {
                    py = (dy > 0.0f)
                        ? ((float)gy * tile_size - eps)
                        : ((float)(gy + 1) * tile_size + eps);
                    vy *= -bounce[i];
                }
            } else if (query_cb != NULL) {
                float lo = 0.0f, hi = 0.0f;
                int hit = 0;
                if (dx != 0.0f) {
                    if (query_cb_rect(query_cb, px, py, 0, &lo, &hi, &hit) < 0) {
                        if (grid_buf.obj != NULL) {
                            PyBuffer_Release(&grid_buf);
                        }
                        return NULL;
                    }
                    if (hit) {
                        px = (dx > 0.0f) ? (lo - eps) : (hi + eps);
                        vx *= -bounce[i];
                    }
                }
                py += dy;
                if (dy != 0.0f) {
                    if (query_cb_rect(query_cb, px, py, 1, &lo, &hi, &hit) < 0) {
                        if (grid_buf.obj != NULL) {
                            PyBuffer_Release(&grid_buf);
                        }
                        return NULL;
                    }
                    if (hit) {
                        py = (dy > 0.0f) ? (lo - eps) : (hi + eps);
                        vy *= -bounce[i];
                    }
                }
            } else {
                py += dy;
            }
        } else {
            py += dy;
        }
        pos_x[i] = px;
        pos_y[i] = py;
        vel_x[i] = vx;
        vel_y[i] = vy;
    }

    if (grid_buf.obj != NULL) {
        PyBuffer_Release(&grid_buf);
    }
    Py_RETURN_NONE;
}

static inline void copy_slot_numeric(
    ParticleViews *v, Py_ssize_t dst, Py_ssize_t src)
{
    ((float *)v->b[P_POS_X].buf)[dst] = ((float *)v->b[P_POS_X].buf)[src];
    ((float *)v->b[P_POS_Y].buf)[dst] = ((float *)v->b[P_POS_Y].buf)[src];
    ((float *)v->b[P_VEL_X].buf)[dst] = ((float *)v->b[P_VEL_X].buf)[src];
    ((float *)v->b[P_VEL_Y].buf)[dst] = ((float *)v->b[P_VEL_Y].buf)[src];
    ((float *)v->b[P_AGE].buf)[dst] = ((float *)v->b[P_AGE].buf)[src];
    ((float *)v->b[P_LIFETIME].buf)[dst] = ((float *)v->b[P_LIFETIME].buf)[src];
    ((float *)v->b[P_DECAY_RATE].buf)[dst] = ((float *)v->b[P_DECAY_RATE].buf)[src];
    ((float *)v->b[P_SIZE].buf)[dst] = ((float *)v->b[P_SIZE].buf)[src];
    ((float *)v->b[P_ROTATION].buf)[dst] = ((float *)v->b[P_ROTATION].buf)[src];
    ((float *)v->b[P_ANGULAR_VEL].buf)[dst] = ((float *)v->b[P_ANGULAR_VEL].buf)[src];
    ((uint32_t *)v->b[P_TINT].buf)[dst] = ((uint32_t *)v->b[P_TINT].buf)[src];
    ((float *)v->b[P_ACC_X].buf)[dst] = ((float *)v->b[P_ACC_X].buf)[src];
    ((float *)v->b[P_ACC_Y].buf)[dst] = ((float *)v->b[P_ACC_Y].buf)[src];
    ((float *)v->b[P_VEL_CAP_X].buf)[dst] = ((float *)v->b[P_VEL_CAP_X].buf)[src];
    ((float *)v->b[P_VEL_CAP_Y].buf)[dst] = ((float *)v->b[P_VEL_CAP_Y].buf)[src];
    ((float *)v->b[P_NORM_X].buf)[dst] = ((float *)v->b[P_NORM_X].buf)[src];
    ((float *)v->b[P_NORM_Y].buf)[dst] = ((float *)v->b[P_NORM_Y].buf)[src];
    ((float *)v->b[P_BOUNCE].buf)[dst] = ((float *)v->b[P_BOUNCE].buf)[src];
    ((uint8_t *)v->b[P_COLLIDES].buf)[dst] = ((uint8_t *)v->b[P_COLLIDES].buf)[src];
    ((int32_t *)v->b[P_BEHAVIOR_ID].buf)[dst] = ((int32_t *)v->b[P_BEHAVIOR_ID].buf)[src];
    ((uint8_t *)v->b[P_HAS_TEXTURE].buf)[dst] = ((uint8_t *)v->b[P_HAS_TEXTURE].buf)[src];
    memcpy(
        (float *)v->b[P_SOURCE_RECT].buf + dst * 4,
        (float *)v->b[P_SOURCE_RECT].buf + src * 4,
        4 * sizeof(float));
    ((uint8_t *)v->b[P_HAS_SOURCE].buf)[dst] = ((uint8_t *)v->b[P_HAS_SOURCE].buf)[src];
    ((int32_t *)v->b[P_ANIM_ID].buf)[dst] = ((int32_t *)v->b[P_ANIM_ID].buf)[src];
    ((float *)v->b[P_ANIM_FPS].buf)[dst] = ((float *)v->b[P_ANIM_FPS].buf)[src];
    ((uint8_t *)v->b[P_ANIM_LOOP].buf)[dst] = ((uint8_t *)v->b[P_ANIM_LOOP].buf)[src];
    ((float *)v->b[P_ANIM_PHASE].buf)[dst] = ((float *)v->b[P_ANIM_PHASE].buf)[src];
}

/* compact(pool_cap, n, cur_n) -> new_count */
static PyObject *py_compact(PyObject *self, PyObject *const *args, Py_ssize_t nargs)
{
    ParticleViews *v;
    Py_ssize_t n, cur_n, write = 0;
    float *age, *lifetime;
    PyObject **textures;

    (void)self;
    if (nargs != 3) {
        PyErr_Format(PyExc_TypeError, "compact expects 3 args, got %zd", nargs);
        return NULL;
    }
    v = (ParticleViews *)PyCapsule_GetPointer(args[0], PARTICLE_VIEWS_NAME);
    if (v == NULL) {
        return NULL;
    }
    n = PyLong_AsSsize_t(args[1]);
    cur_n = PyLong_AsSsize_t(args[2]);
    if (PyErr_Occurred()) {
        return NULL;
    }
    if (n < 0 || cur_n < n || cur_n > v->capacity) {
        PyErr_SetString(PyExc_ValueError, "invalid n/cur_n range for compact");
        return NULL;
    }

    age = (float *)v->b[P_AGE].buf;
    lifetime = (float *)v->b[P_LIFETIME].buf;
    textures = (PyObject **)v->b[P_TEXTURES].buf;

    for (Py_ssize_t read = 0; read < n; read++) {
        if (age[read] < lifetime[read]) {
            if (write != read) {
                copy_slot_numeric(v, write, read);
                PyObject *src_obj = textures[read];
                PyObject *old_obj = textures[write];
                if (src_obj == NULL) {
                    src_obj = Py_None;
                }
                Py_INCREF(src_obj);
                textures[write] = src_obj;
                Py_XDECREF(old_obj);
            }
            write++;
        }
    }

    /* Shift any child particles spawned during behave() into write.. */
    for (Py_ssize_t read = n; read < cur_n; read++) {
        if (write != read) {
            copy_slot_numeric(v, write, read);
            PyObject *src_obj = textures[read];
            PyObject *old_obj = textures[write];
            if (src_obj == NULL) {
                src_obj = Py_None;
            }
            Py_INCREF(src_obj);
            textures[write] = src_obj;
            Py_XDECREF(old_obj);
        }
        write++;
    }

    /* Drop texture references in trailing dead/moved slots. */
    for (Py_ssize_t k = write; k < cur_n; k++) {
        PyObject *old_obj = textures[k];
        Py_INCREF(Py_None);
        textures[k] = Py_None;
        Py_XDECREF(old_obj);
    }

    return PyLong_FromSsize_t(write);
}

/* update_anim_clip(pool_cap, start, end, aid, clip_rects, frame_count, clip_frames_or_none) */
static PyObject *py_update_anim_clip(
    PyObject *self, PyObject *const *args, Py_ssize_t nargs)
{
    ParticleViews *v;
    Py_ssize_t start, end;
    int32_t aid;
    int frame_count;
    Py_buffer rects_buf = {0}, frames_buf = {0};
    const float *rects;
    PyObject **clip_frames = NULL;

    int32_t *anim_id;
    float *anim_fps, *anim_phase, *age, *lifetime, *source_rect;
    uint8_t *anim_loop, *has_source;
    PyObject **textures;

    (void)self;
    if (nargs != 7) {
        PyErr_Format(
            PyExc_TypeError, "update_anim_clip expects 7 args, got %zd", nargs);
        return NULL;
    }
    v = (ParticleViews *)PyCapsule_GetPointer(args[0], PARTICLE_VIEWS_NAME);
    if (v == NULL) {
        return NULL;
    }
    start = PyLong_AsSsize_t(args[1]);
    end = PyLong_AsSsize_t(args[2]);
    aid = (int32_t)PyLong_AsLong(args[3]);
    frame_count = (int)PyLong_AsLong(args[5]);
    if (PyErr_Occurred()) {
        return NULL;
    }
    if (start < 0 || end < start || end > v->capacity || frame_count <= 0) {
        PyErr_SetString(PyExc_ValueError, "invalid slice or frame_count");
        return NULL;
    }

    if (PyObject_GetBuffer(args[4], &rects_buf, PyBUF_SIMPLE) < 0) {
        return NULL;
    }
    if (rects_buf.len < (Py_ssize_t)frame_count * 4 * (Py_ssize_t)sizeof(float)) {
        PyBuffer_Release(&rects_buf);
        PyErr_SetString(PyExc_ValueError, "clip_rects buffer too small");
        return NULL;
    }
    rects = (const float *)rects_buf.buf;

    if (args[6] != Py_None) {
        if (PyObject_GetBuffer(args[6], &frames_buf, PyBUF_SIMPLE | PyBUF_FORMAT) < 0) {
            PyBuffer_Release(&rects_buf);
            return NULL;
        }
        if (frames_buf.format == NULL || frames_buf.format[0] != 'O' ||
            frames_buf.itemsize != (Py_ssize_t)sizeof(PyObject *) ||
            frames_buf.len < (Py_ssize_t)frame_count * (Py_ssize_t)sizeof(PyObject *)) {
            PyBuffer_Release(&frames_buf);
            PyBuffer_Release(&rects_buf);
            PyErr_SetString(PyExc_TypeError, "clip_frames must be object array");
            return NULL;
        }
        clip_frames = (PyObject **)frames_buf.buf;
    }

    anim_id = (int32_t *)v->b[P_ANIM_ID].buf;
    anim_fps = (float *)v->b[P_ANIM_FPS].buf;
    anim_loop = (uint8_t *)v->b[P_ANIM_LOOP].buf;
    anim_phase = (float *)v->b[P_ANIM_PHASE].buf;
    age = (float *)v->b[P_AGE].buf;
    lifetime = (float *)v->b[P_LIFETIME].buf;
    source_rect = (float *)v->b[P_SOURCE_RECT].buf;
    has_source = (uint8_t *)v->b[P_HAS_SOURCE].buf;
    textures = (PyObject **)v->b[P_TEXTURES].buf;

    for (Py_ssize_t i = start; i < end; i++) {
        int fi;
        float fps;
        if (anim_id[i] != aid) {
            continue;
        }
        fps = anim_fps[i];
        if (fps > 0.0f) {
            int raw = (int)floorf(age[i] * fps + anim_phase[i]);
            if (anim_loop[i] != 0) {
                fi = ((raw % frame_count) + frame_count) % frame_count;
            } else {
                fi = (raw < 0) ? 0 : ((raw >= frame_count) ? (frame_count - 1) : raw);
            }
        } else {
            float safe_lt = lifetime[i];
            float progress;
            if (safe_lt < 1e-6f) {
                safe_lt = 1e-6f;
            }
            progress = age[i] / safe_lt + anim_phase[i];
            if (anim_loop[i] != 0) {
                progress = progress - floorf(progress);
            } else {
                if (progress < 0.0f) progress = 0.0f;
                else if (progress > 0.999999f) progress = 0.999999f;
            }
            fi = (int)(progress * (float)frame_count);
            if (fi < 0) fi = 0;
            else if (fi >= frame_count) fi = frame_count - 1;
        }

        memcpy(source_rect + i * 4, rects + fi * 4, 4 * sizeof(float));
        has_source[i] = 1;

        if (clip_frames != NULL) {
            PyObject *new_tex = clip_frames[fi];
            PyObject *old_tex = textures[i];
            if (new_tex == NULL) {
                new_tex = Py_None;
            }
            if (old_tex != new_tex) {
                Py_INCREF(new_tex);
                textures[i] = new_tex;
                Py_XDECREF(old_tex);
            }
        }
    }

    if (frames_buf.obj != NULL) {
        PyBuffer_Release(&frames_buf);
    }
    PyBuffer_Release(&rects_buf);
    Py_RETURN_NONE;
}

/* submit_circles_to_fb(
 *     pool_cap, n, start_i,
 *     fb_pos, fb_size, fb_origin, fb_rot, fb_rgba, fb_uv, fb_tex,
 *     fb_sort, fb_layer, fb_state, fb_pass, fb_submit, fb_depth, fb_screen,
 *     fb_offset, fb_capacity, circle_tex_id, sort_key, layer, state_id,
 *     pass_hash, submit_index_start, depth_sorted, screen_space
 * ) -> (next_i, written)
 */
static PyObject *py_submit_circles_to_fb(
    PyObject *self, PyObject *const *args, Py_ssize_t nargs)
{
    ParticleViews *v;
    Py_ssize_t n, start_i, fb_offset, fb_capacity, dst, written = 0;
    int32_t circle_tex_id, layer, state_id, pass_hash, submit_index_start;
    float sort_key;
    uint8_t depth_sorted, screen_space;
    FbSliceViews fb;

    const float *pos_x, *pos_y, *size;
    const uint32_t *tint;
    const uint8_t *has_tex;
    Py_ssize_t i;

    
    (void)self;
    if (nargs != 27) {
        PyErr_Format(
            PyExc_TypeError, "submit_circles_to_fb expects 27 args, got %zd", nargs);
        return NULL;
    }
    v = (ParticleViews *)PyCapsule_GetPointer(args[0], PARTICLE_VIEWS_NAME);
    if (v == NULL) {
        return NULL;
    }
    n = PyLong_AsSsize_t(args[1]);
    start_i = PyLong_AsSsize_t(args[2]);
    fb_offset = PyLong_AsSsize_t(args[17]);
    fb_capacity = PyLong_AsSsize_t(args[18]);
    circle_tex_id = (int32_t)PyLong_AsLong(args[19]);
    sort_key = (float)PyFloat_AsDouble(args[20]);
    layer = (int32_t)PyLong_AsLong(args[21]);
    state_id = (int32_t)PyLong_AsLong(args[22]);
    pass_hash = (int32_t)PyLong_AsLong(args[23]);
    submit_index_start = (int32_t)PyLong_AsLong(args[24]);
    depth_sorted = (uint8_t)PyObject_IsTrue(args[25]);
    screen_space = (uint8_t)PyObject_IsTrue(args[26]);
    if (PyErr_Occurred()) {
        return NULL;
    }
    if (n < 0 || n > v->capacity || start_i < 0 || start_i > n ||
        fb_offset < 0 || fb_capacity < fb_offset) {
        PyErr_SetString(PyExc_ValueError, "invalid slice or fb bounds");
        return NULL;
    }
    if (acquire_fb_views(&args[3], fb_capacity, &fb) < 0) {
        return NULL;
    }

    pos_x = (const float *)v->b[P_POS_X].buf;
    pos_y = (const float *)v->b[P_POS_Y].buf;
    size = (const float *)v->b[P_SIZE].buf;
    tint = (const uint32_t *)v->b[P_TINT].buf;
    has_tex = (const uint8_t *)v->b[P_HAS_TEXTURE].buf;
    const uint8_t *tint_u8 = (const uint8_t *)v->b[P_TINT].buf;

    dst = fb_offset;
    for (i = start_i; i < n; i++) {
        float r;
        float d;
        if (has_tex[i] != 0) {
            continue;
        }
        r = size[i];
        if (r <= 0.0f || tint_u8[i * 4 + 3] == 0) {
            continue;
        }
        if (dst >= fb_capacity) {
            break;
        }
        d = r * 2.0f;
        fb.pos[dst * 2] = pos_x[i];
        fb.pos[dst * 2 + 1] = pos_y[i];
        fb.size[dst * 2] = d;
        fb.size[dst * 2 + 1] = d;
        fb.origin[dst * 2] = r;
        fb.origin[dst * 2 + 1] = r;
        fb.rot[dst] = 0.0f;
        ((uint32_t *)fb.rgba)[dst] = tint[i];
        fb.uv[dst * 4] = 0.0f;
        fb.uv[dst * 4 + 1] = 0.0f;
        fb.uv[dst * 4 + 2] = 1.0f;
        fb.uv[dst * 4 + 3] = 1.0f;
        fb.tex[dst] = circle_tex_id;
        fb.sort[dst] = sort_key;
        fb.layer[dst] = layer;
        fb.state[dst] = state_id;
        fb.pass[dst] = pass_hash;
        fb.submit[dst] = submit_index_start + (int32_t)written;
        fb.depth[dst] = depth_sorted;
        fb.screen[dst] = screen_space;
        dst++;
        written++;
    }

    release_fb_views(&fb);
    return Py_BuildValue("nn", i, written);
}

static int parse_tex_meta(
    PyObject *meta,
    int32_t *gpu_id,
    float *inv_tw,
    float *inv_th,
    float *def_sx,
    float *def_sy,
    float *def_sw,
    float *def_sh)
{
    if (!PyTuple_Check(meta) || PyTuple_GET_SIZE(meta) != 7) {
        PyErr_SetString(PyExc_TypeError, "tex meta must be 7-tuple");
        return -1;
    }
    *gpu_id = (int32_t)PyLong_AsLong(PyTuple_GET_ITEM(meta, 0));
    *inv_tw = (float)PyFloat_AsDouble(PyTuple_GET_ITEM(meta, 1));
    *inv_th = (float)PyFloat_AsDouble(PyTuple_GET_ITEM(meta, 2));
    *def_sx = (float)PyFloat_AsDouble(PyTuple_GET_ITEM(meta, 3));
    *def_sy = (float)PyFloat_AsDouble(PyTuple_GET_ITEM(meta, 4));
    *def_sw = (float)PyFloat_AsDouble(PyTuple_GET_ITEM(meta, 5));
    *def_sh = (float)PyFloat_AsDouble(PyTuple_GET_ITEM(meta, 6));
    if (PyErr_Occurred()) {
        return -1;
    }
    return 0;
}

/* submit_sprites_to_fb(
 *     pool_cap, n, start_i,
 *     fb_pos, fb_size, fb_origin, fb_rot, fb_rgba, fb_uv, fb_tex,
 *     fb_sort, fb_layer, fb_state, fb_pass, fb_submit, fb_depth, fb_screen,
 *     fb_offset, fb_capacity, tex_meta_dict, resolve_cb, center_sprites,
 *     sort_key, layer, state_id, pass_hash, submit_index_start, depth_sorted, screen_space
 * ) -> (next_i, written)
 */
static PyObject *py_submit_sprites_to_fb(
    PyObject *self, PyObject *const *args, Py_ssize_t nargs)
{
    ParticleViews *v;
    Py_ssize_t n, start_i, fb_offset, fb_capacity, dst, written = 0;
    PyObject *tex_meta_dict, *resolve_cb;
    int center_sprites;
    float sort_key;
    int32_t layer, state_id, pass_hash, submit_index_start;
    uint8_t depth_sorted, screen_space;
    FbSliceViews fb;

    const float *pos_x, *pos_y, *size, *rot, *source_rect;
    const uint32_t *tint;
    const uint8_t *tint_u8, *has_tex, *has_source;
    PyObject *const *textures;

    PyObject *last_tex = NULL;
    int32_t c_gpu_id = 0;
    float c_inv_tw = 1.0f, c_inv_th = 1.0f;
    float c_def_sx = 0.0f, c_def_sy = 0.0f, c_def_sw = 0.0f, c_def_sh = 0.0f;
    Py_ssize_t i;

    (void)self;
    if (nargs != 29) {
        PyErr_Format(
            PyExc_TypeError, "submit_sprites_to_fb expects 29 args, got %zd", nargs);
        return NULL;
    }
    v = (ParticleViews *)PyCapsule_GetPointer(args[0], PARTICLE_VIEWS_NAME);
    if (v == NULL) {
        return NULL;
    }
    n = PyLong_AsSsize_t(args[1]);
    start_i = PyLong_AsSsize_t(args[2]);
    fb_offset = PyLong_AsSsize_t(args[17]);
    fb_capacity = PyLong_AsSsize_t(args[18]);
    tex_meta_dict = args[19];
    resolve_cb = args[20];
    center_sprites = PyObject_IsTrue(args[21]);
    sort_key = (float)PyFloat_AsDouble(args[22]);
    layer = (int32_t)PyLong_AsLong(args[23]);
    state_id = (int32_t)PyLong_AsLong(args[24]);
    pass_hash = (int32_t)PyLong_AsLong(args[25]);
    submit_index_start = (int32_t)PyLong_AsLong(args[26]);
    depth_sorted = (uint8_t)PyObject_IsTrue(args[27]);
    screen_space = (uint8_t)PyObject_IsTrue(args[28]);
    if (PyErr_Occurred()) {
        return NULL;
    }
    if (!PyDict_Check(tex_meta_dict)) {
        PyErr_SetString(PyExc_TypeError, "tex_meta_dict must be dict");
        return NULL;
    }
    if (n < 0 || n > v->capacity || start_i < 0 || start_i > n ||
        fb_offset < 0 || fb_capacity < fb_offset) {
        PyErr_SetString(PyExc_ValueError, "invalid slice or fb bounds");
        return NULL;
    }
    if (acquire_fb_views(&args[3], fb_capacity, &fb) < 0) {
        return NULL;
    }

    pos_x = (const float *)v->b[P_POS_X].buf;
    pos_y = (const float *)v->b[P_POS_Y].buf;
    size = (const float *)v->b[P_SIZE].buf;
    rot = (const float *)v->b[P_ROTATION].buf;
    source_rect = (const float *)v->b[P_SOURCE_RECT].buf;
    tint = (const uint32_t *)v->b[P_TINT].buf;
    tint_u8 = (const uint8_t *)v->b[P_TINT].buf;
    has_tex = (const uint8_t *)v->b[P_HAS_TEXTURE].buf;
    has_source = (const uint8_t *)v->b[P_HAS_SOURCE].buf;
    textures = (PyObject *const *)v->b[P_TEXTURES].buf;

    dst = fb_offset;
    for (i = start_i; i < n; i++) {
        PyObject *tex;
        float sc, sx, sy, sw, sh, dw, dh;
        if (has_tex[i] == 0) {
            continue;
        }
        sc = size[i];
        if (sc <= 0.0f || tint_u8[i * 4 + 3] == 0) {
            continue;
        }
        tex = textures[i];
        if (tex == NULL || tex == Py_None) {
            continue;
        }
        if (dst >= fb_capacity) {
            break;
        }
        if (tex != last_tex) {
            PyObject *meta = PyDict_GetItemWithError(tex_meta_dict, tex);
            if (meta == NULL) {
                if (PyErr_Occurred()) {
                    release_fb_views(&fb);
                    return NULL;
                }
                meta = PyObject_CallOneArg(resolve_cb, tex);
                if (meta == NULL) {
                    release_fb_views(&fb);
                    return NULL;
                }
                if (PyDict_SetItem(tex_meta_dict, tex, meta) < 0) {
                    Py_DECREF(meta);
                    release_fb_views(&fb);
                    return NULL;
                }
                if (parse_tex_meta(
                        meta, &c_gpu_id, &c_inv_tw, &c_inv_th,
                        &c_def_sx, &c_def_sy, &c_def_sw, &c_def_sh) < 0) {
                    Py_DECREF(meta);
                    release_fb_views(&fb);
                    return NULL;
                }
                Py_DECREF(meta);
            } else {
                if (parse_tex_meta(
                        meta, &c_gpu_id, &c_inv_tw, &c_inv_th,
                        &c_def_sx, &c_def_sy, &c_def_sw, &c_def_sh) < 0) {
                    release_fb_views(&fb);
                    return NULL;
                }
            }
            last_tex = tex;
        }

        if (has_source[i] != 0) {
            sx = source_rect[i * 4];
            sy = source_rect[i * 4 + 1];
            sw = source_rect[i * 4 + 2];
            sh = source_rect[i * 4 + 3];
        } else {
            sx = c_def_sx;
            sy = c_def_sy;
            sw = c_def_sw;
            sh = c_def_sh;
        }

        dw = fabsf(sw) * sc;
        dh = fabsf(sh) * sc;
        fb.pos[dst * 2] = pos_x[i];
        fb.pos[dst * 2 + 1] = pos_y[i];
        fb.size[dst * 2] = dw;
        fb.size[dst * 2 + 1] = dh;
        fb.origin[dst * 2] = center_sprites ? (dw * 0.5f) : 0.0f;
        fb.origin[dst * 2 + 1] = center_sprites ? (dh * 0.5f) : 0.0f;
        fb.rot[dst] = rot[i];
        ((uint32_t *)fb.rgba)[dst] = tint[i];
        fb.uv[dst * 4] = sx * c_inv_tw;
        fb.uv[dst * 4 + 1] = sy * c_inv_th;
        fb.uv[dst * 4 + 2] = (sx + sw) * c_inv_tw;
        fb.uv[dst * 4 + 3] = (sy + sh) * c_inv_th;
        fb.tex[dst] = c_gpu_id;
        fb.sort[dst] = sort_key;
        fb.layer[dst] = layer;
        fb.state[dst] = state_id;
        fb.pass[dst] = pass_hash;
        fb.submit[dst] = submit_index_start + (int32_t)written;
        fb.depth[dst] = depth_sorted;
        fb.screen[dst] = screen_space;
        dst++;
        written++;
    }

    release_fb_views(&fb);
    return Py_BuildValue("nn", i, written);
}

static PyObject *py_version(PyObject *self, PyObject *args)
{
    (void)self;
    (void)args;
    return PyUnicode_FromString("0.2.0");
}

static PyMethodDef methods[] = {
    {"pool_bind", (PyCFunction)(void (*)(void))py_pool_bind, METH_FASTCALL,
     "Bind 28 ParticlePool SoA arrays (+capacity) into a capsule."},
    {"step_age_rot", (PyCFunction)(void (*)(void))py_step_age_rot, METH_FASTCALL,
     "Advance age and rotation for n particles."},
    {"step_physics", (PyCFunction)(void (*)(void))py_step_physics, METH_FASTCALL,
     "Integrate velocity, drag, caps, position, and tile/callback collisions."},
    {"compact", (PyCFunction)(void (*)(void))py_compact, METH_FASTCALL,
     "Compact dead particles and preserve newly spawned tail particles."},
    {"update_anim_clip", (PyCFunction)(void (*)(void))py_update_anim_clip, METH_FASTCALL,
     "Update spritesheet frame rects (and optional textures) for one clip ID."},
    {"submit_circles_to_fb", (PyCFunction)(void (*)(void))py_submit_circles_to_fb, METH_FASTCALL,
     "Write untextured circle particles directly into FrameBuffer SoA."},
    {"submit_sprites_to_fb", (PyCFunction)(void (*)(void))py_submit_sprites_to_fb, METH_FASTCALL,
     "Write textured/animated particles directly into FrameBuffer SoA."},
    {"version", py_version, METH_NOARGS, "Extension version string."},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef moduledef = {
    PyModuleDef_HEAD_INIT,
    "plyunit._native.particle",
    "plyunit ParticlePool C fast path",
    -1,
    methods,
    NULL,
    NULL,
    NULL,
    NULL,
};

PyObject *plyunit_create_particle_module(void)
{
    return PyModule_Create(&moduledef);
}
