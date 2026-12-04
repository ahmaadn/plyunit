/* transform_fast — CPython C extension for TransformStore SoA storage,
 * hierarchy link management, topological maintenance, and transform sync.
 */

#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "plyunit_native_internal.h"

#define SLOT_NONE (-1)
#define DEFAULT_INITIAL_CAP 64

enum {
    KIND_LOCAL = 0,
    KIND_WORLD = 1,
    KIND_PREV_WORLD = 2,
};

enum {
    VIEW_LOCAL_X = 0,
    VIEW_LOCAL_Y,
    VIEW_LOCAL_ROT,
    VIEW_LOCAL_SX,
    VIEW_LOCAL_SY,
    VIEW_WORLD_X,
    VIEW_WORLD_Y,
    VIEW_WORLD_ROT,
    VIEW_WORLD_SX,
    VIEW_WORLD_SY,
    VIEW_PREV_WORLD_X,
    VIEW_PREV_WORLD_Y,
    VIEW_PREV_WORLD_ROT,
    VIEW_PREV_WORLD_SX,
    VIEW_PREV_WORLD_SY,
    VIEW_PARENT,
    VIEW_FIRST_CHILD,
    VIEW_NEXT_SIBLING,
    VIEW_DIRTY,
    VIEW_FRESH,
};

enum {
    DTYPE_DOUBLE = 0,
    DTYPE_INT32 = 1,
    DTYPE_UINT8 = 2,
};

typedef struct {
    PyObject_HEAD
    Py_ssize_t capacity;
    Py_ssize_t count;
    Py_ssize_t buffer_exports;
    int suppress_topo;
    PyObject *nodes;

    double *local_x;
    double *local_y;
    double *local_rot;
    double *local_sx;
    double *local_sy;

    double *world_x;
    double *world_y;
    double *world_rot;
    double *world_sx;
    double *world_sy;

    double *prev_world_x;
    double *prev_world_y;
    double *prev_world_rot;
    double *prev_world_sx;
    double *prev_world_sy;

    int32_t *parent;
    int32_t *first_child;
    int32_t *next_sibling;

    uint8_t *dirty;
    uint8_t *fresh;
    uint8_t *recomputed;

    int32_t *scratch_stack;
    Py_ssize_t scratch_cap;
} NativeTransformStoreObject;

typedef struct {
    PyObject_HEAD
    PyObject *owner;
    int field_id;
    Py_ssize_t buf_shape[1];
    Py_ssize_t buf_strides[1];
} TransformArrayViewObject;

typedef struct {
    PyObject *node;
    PyObject *ts;
    double local_x;
    double local_y;
    double local_rot;
    double local_sx;
    double local_sy;
    double world_x;
    double world_y;
    double world_rot;
    double world_sx;
    double world_sy;
    double prev_world_x;
    double prev_world_y;
    double prev_world_rot;
    double prev_world_sx;
    double prev_world_sy;
    uint8_t dirty;
    uint8_t fresh;
} SlotSnapshot;

static PyTypeObject NativeTransformStoreType;
static PyTypeObject TransformArrayViewType;

static PyObject *s_str_transform_store = NULL;
static PyObject *s_str_transform_index = NULL;
static PyObject *s_str_transform = NULL;
static PyObject *s_str_parent = NULL;
static PyObject *s_str_store = NULL;
static PyObject *s_str_store_index = NULL;
static PyObject *s_str_local_priv = NULL;
static PyObject *s_str_world_priv = NULL;
static PyObject *s_str_prev_world_priv = NULL;
static PyObject *s_str_dirty_priv = NULL;
static PyObject *s_str_dirty = NULL;
static PyObject *s_str_local = NULL;
static PyObject *s_str_world = NULL;
static PyObject *s_str_prev_world = NULL;
static PyObject *s_str_position = NULL;
static PyObject *s_str_rotation = NULL;
static PyObject *s_str_scale = NULL;

static int init_interned_strings(void)
{
    struct {
        PyObject **slot;
        const char *name;
    } entries[] = {
        {&s_str_transform_store, "_transform_store"},
        {&s_str_transform_index, "_transform_index"},
        {&s_str_transform, "transform"},
        {&s_str_parent, "parent"},
        {&s_str_store, "_store"},
        {&s_str_store_index, "_store_index"},
        {&s_str_local_priv, "_local"},
        {&s_str_world_priv, "_world"},
        {&s_str_prev_world_priv, "_previous_world"},
        {&s_str_dirty_priv, "_dirty"},
        {&s_str_dirty, "dirty"},
        {&s_str_local, "local"},
        {&s_str_world, "world"},
        {&s_str_prev_world, "previous_world"},
        {&s_str_position, "position"},
        {&s_str_rotation, "rotation"},
        {&s_str_scale, "scale"},
    };
    size_t n = sizeof(entries) / sizeof(entries[0]);
    for (size_t i = 0; i < n; i++) {
        if (*entries[i].slot == NULL) {
            *entries[i].slot = PyUnicode_InternFromString(entries[i].name);
            if (*entries[i].slot == NULL) {
                return -1;
            }
        }
    }
    return 0;
}

static void free_all_buffers(NativeTransformStoreObject *self)
{
    free(self->local_x);
    free(self->local_y);
    free(self->local_rot);
    free(self->local_sx);
    free(self->local_sy);

    free(self->world_x);
    free(self->world_y);
    free(self->world_rot);
    free(self->world_sx);
    free(self->world_sy);

    free(self->prev_world_x);
    free(self->prev_world_y);
    free(self->prev_world_rot);
    free(self->prev_world_sx);
    free(self->prev_world_sy);

    free(self->parent);
    free(self->first_child);
    free(self->next_sibling);

    free(self->dirty);
    free(self->fresh);
    free(self->recomputed);
    free(self->scratch_stack);

    self->local_x = NULL;
    self->local_y = NULL;
    self->local_rot = NULL;
    self->local_sx = NULL;
    self->local_sy = NULL;

    self->world_x = NULL;
    self->world_y = NULL;
    self->world_rot = NULL;
    self->world_sx = NULL;
    self->world_sy = NULL;

    self->prev_world_x = NULL;
    self->prev_world_y = NULL;
    self->prev_world_rot = NULL;
    self->prev_world_sx = NULL;
    self->prev_world_sy = NULL;

    self->parent = NULL;
    self->first_child = NULL;
    self->next_sibling = NULL;

    self->dirty = NULL;
    self->fresh = NULL;
    self->recomputed = NULL;
    self->scratch_stack = NULL;
    self->scratch_cap = 0;
}

static int alloc_double_arr(double **out, Py_ssize_t cap, double fill)
{
    double *p = (double *)malloc((size_t)cap * sizeof(double));
    if (p == NULL) {
        PyErr_NoMemory();
        return -1;
    }
    for (Py_ssize_t i = 0; i < cap; i++) {
        p[i] = fill;
    }
    *out = p;
    return 0;
}

static int alloc_int32_arr(int32_t **out, Py_ssize_t cap, int32_t fill)
{
    int32_t *p = (int32_t *)malloc((size_t)cap * sizeof(int32_t));
    if (p == NULL) {
        PyErr_NoMemory();
        return -1;
    }
    for (Py_ssize_t i = 0; i < cap; i++) {
        p[i] = fill;
    }
    *out = p;
    return 0;
}

static int alloc_uint8_arr(uint8_t **out, Py_ssize_t cap, uint8_t fill)
{
    uint8_t *p = (uint8_t *)malloc((size_t)cap * sizeof(uint8_t));
    if (p == NULL) {
        PyErr_NoMemory();
        return -1;
    }
    memset(p, fill, (size_t)cap);
    *out = p;
    return 0;
}

static int grow_double_arr(
    double **ptr,
    Py_ssize_t old_cap,
    Py_ssize_t new_cap,
    double fill)
{
    double *p = (double *)realloc(*ptr, (size_t)new_cap * sizeof(double));
    if (p == NULL) {
        PyErr_NoMemory();
        return -1;
    }
    *ptr = p;
    for (Py_ssize_t i = old_cap; i < new_cap; i++) {
        p[i] = fill;
    }
    return 0;
}

static int grow_int32_arr(
    int32_t **ptr,
    Py_ssize_t old_cap,
    Py_ssize_t new_cap,
    int32_t fill)
{
    int32_t *p = (int32_t *)realloc(*ptr, (size_t)new_cap * sizeof(int32_t));
    if (p == NULL) {
        PyErr_NoMemory();
        return -1;
    }
    *ptr = p;
    for (Py_ssize_t i = old_cap; i < new_cap; i++) {
        p[i] = fill;
    }
    return 0;
}

static int grow_uint8_arr(
    uint8_t **ptr,
    Py_ssize_t old_cap,
    Py_ssize_t new_cap,
    uint8_t fill)
{
    uint8_t *p = (uint8_t *)realloc(*ptr, (size_t)new_cap * sizeof(uint8_t));
    if (p == NULL) {
        PyErr_NoMemory();
        return -1;
    }
    *ptr = p;
    memset(p + old_cap, fill, (size_t)(new_cap - old_cap));
    return 0;
}

static int store_alloc_arrays(NativeTransformStoreObject *self, Py_ssize_t cap)
{
    if (cap <= 0 || cap > PY_SSIZE_T_MAX / (Py_ssize_t)sizeof(double)) {
        PyErr_NoMemory();
        return -1;
    }
    if (alloc_double_arr(&self->local_x, cap, 0.0) < 0 ||
        alloc_double_arr(&self->local_y, cap, 0.0) < 0 ||
        alloc_double_arr(&self->local_rot, cap, 0.0) < 0 ||
        alloc_double_arr(&self->local_sx, cap, 1.0) < 0 ||
        alloc_double_arr(&self->local_sy, cap, 1.0) < 0 ||
        alloc_double_arr(&self->world_x, cap, 0.0) < 0 ||
        alloc_double_arr(&self->world_y, cap, 0.0) < 0 ||
        alloc_double_arr(&self->world_rot, cap, 0.0) < 0 ||
        alloc_double_arr(&self->world_sx, cap, 1.0) < 0 ||
        alloc_double_arr(&self->world_sy, cap, 1.0) < 0 ||
        alloc_double_arr(&self->prev_world_x, cap, 0.0) < 0 ||
        alloc_double_arr(&self->prev_world_y, cap, 0.0) < 0 ||
        alloc_double_arr(&self->prev_world_rot, cap, 0.0) < 0 ||
        alloc_double_arr(&self->prev_world_sx, cap, 1.0) < 0 ||
        alloc_double_arr(&self->prev_world_sy, cap, 1.0) < 0 ||
        alloc_int32_arr(&self->parent, cap, SLOT_NONE) < 0 ||
        alloc_int32_arr(&self->first_child, cap, SLOT_NONE) < 0 ||
        alloc_int32_arr(&self->next_sibling, cap, SLOT_NONE) < 0 ||
        alloc_uint8_arr(&self->dirty, cap, 1) < 0 ||
        alloc_uint8_arr(&self->fresh, cap, 0) < 0 ||
        alloc_uint8_arr(&self->recomputed, cap, 0) < 0) {
        free_all_buffers(self);
        return -1;
    }

    Py_ssize_t init_scratch = cap < DEFAULT_INITIAL_CAP ? DEFAULT_INITIAL_CAP : cap;
    if (alloc_int32_arr(&self->scratch_stack, init_scratch, 0) < 0) {
        free_all_buffers(self);
        return -1;
    }
    self->scratch_cap = init_scratch;

    PyObject *nodes = PyList_New(cap);
    if (nodes == NULL) {
        free_all_buffers(self);
        return -1;
    }
    for (Py_ssize_t i = 0; i < cap; i++) {
        Py_INCREF(Py_None);
        PyList_SET_ITEM(nodes, i, Py_None);
    }
    self->nodes = nodes;
    self->capacity = cap;
    self->count = 0;
    return 0;
}

static int store_grow(NativeTransformStoreObject *self)
{
    if (self->buffer_exports > 0) {
        PyErr_SetString(
            PyExc_BufferError,
            "Cannot resize TransformStore while buffer views are exported");
        return -1;
    }
    Py_ssize_t old_cap = self->capacity;
    if (old_cap <= 0 || old_cap > PY_SSIZE_T_MAX / 2) {
        PyErr_NoMemory();
        return -1;
    }
    Py_ssize_t new_cap = old_cap * 2;
    if (new_cap > PY_SSIZE_T_MAX / (Py_ssize_t)sizeof(double)) {
        PyErr_NoMemory();
        return -1;
    }

    if (grow_double_arr(&self->local_x, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->local_y, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->local_rot, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->local_sx, old_cap, new_cap, 1.0) < 0 ||
        grow_double_arr(&self->local_sy, old_cap, new_cap, 1.0) < 0 ||
        grow_double_arr(&self->world_x, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->world_y, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->world_rot, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->world_sx, old_cap, new_cap, 1.0) < 0 ||
        grow_double_arr(&self->world_sy, old_cap, new_cap, 1.0) < 0 ||
        grow_double_arr(&self->prev_world_x, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->prev_world_y, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->prev_world_rot, old_cap, new_cap, 0.0) < 0 ||
        grow_double_arr(&self->prev_world_sx, old_cap, new_cap, 1.0) < 0 ||
        grow_double_arr(&self->prev_world_sy, old_cap, new_cap, 1.0) < 0 ||
        grow_int32_arr(&self->parent, old_cap, new_cap, SLOT_NONE) < 0 ||
        grow_int32_arr(&self->first_child, old_cap, new_cap, SLOT_NONE) < 0 ||
        grow_int32_arr(&self->next_sibling, old_cap, new_cap, SLOT_NONE) < 0 ||
        grow_uint8_arr(&self->dirty, old_cap, new_cap, 1) < 0 ||
        grow_uint8_arr(&self->fresh, old_cap, new_cap, 0) < 0 ||
        grow_uint8_arr(&self->recomputed, old_cap, new_cap, 0) < 0) {
        return -1;
    }

    Py_ssize_t cur_len = PyList_GET_SIZE(self->nodes);
    for (Py_ssize_t i = cur_len; i < new_cap; i++) {
        if (PyList_Append(self->nodes, Py_None) < 0) {
            Py_ssize_t now_len = PyList_GET_SIZE(self->nodes);
            if (now_len > old_cap) {
                PyList_SetSlice(self->nodes, old_cap, now_len, NULL);
            }
            return -1;
        }
    }

    self->capacity = new_cap;
    return 0;
}

static int push_scratch(
    NativeTransformStoreObject *self,
    Py_ssize_t *sp,
    int32_t value)
{
    if (*sp >= self->scratch_cap) {
        if (self->scratch_cap > PY_SSIZE_T_MAX / 2) {
            PyErr_NoMemory();
            return -1;
        }
        Py_ssize_t new_cap = self->scratch_cap * 2;
        if (new_cap > PY_SSIZE_T_MAX / (Py_ssize_t)sizeof(int32_t)) {
            PyErr_NoMemory();
            return -1;
        }
        int32_t *p = (int32_t *)realloc(
            self->scratch_stack,
            (size_t)new_cap * sizeof(int32_t));
        if (p == NULL) {
            PyErr_NoMemory();
            return -1;
        }
        self->scratch_stack = p;
        self->scratch_cap = new_cap;
    }
    self->scratch_stack[*sp] = value;
    *sp += 1;
    return 0;
}

static int extract_double(PyObject *obj, double *out)
{
    double val = PyFloat_AsDouble(obj);
    if (val == -1.0 && PyErr_Occurred()) {
        return -1;
    }
    *out = val;
    return 0;
}

static int extract_pair(PyObject *obj, double *out_x, double *out_y)
{
    if (PyTuple_CheckExact(obj) && PyTuple_GET_SIZE(obj) == 2) {
        if (extract_double(PyTuple_GET_ITEM(obj, 0), out_x) < 0) {
            return -1;
        }
        if (extract_double(PyTuple_GET_ITEM(obj, 1), out_y) < 0) {
            return -1;
        }
        return 0;
    }
    PyObject *seq = PySequence_Fast(obj, "expected a 2-element sequence");
    if (seq == NULL) {
        return -1;
    }
    if (PySequence_Fast_GET_SIZE(seq) != 2) {
        Py_DECREF(seq);
        PyErr_SetString(PyExc_ValueError, "expected a 2-element sequence");
        return -1;
    }
    if (extract_double(PySequence_Fast_GET_ITEM(seq, 0), out_x) < 0 ||
        extract_double(PySequence_Fast_GET_ITEM(seq, 1), out_y) < 0) {
        Py_DECREF(seq);
        return -1;
    }
    Py_DECREF(seq);
    return 0;
}

static int extract_transform2d(
    PyObject *t2d,
    double *x,
    double *y,
    double *rot,
    double *sx,
    double *sy)
{
    PyObject *pos = PyObject_GetAttr(t2d, s_str_position);
    if (pos == NULL) {
        return -1;
    }
    if (extract_pair(pos, x, y) < 0) {
        Py_DECREF(pos);
        return -1;
    }
    Py_DECREF(pos);

    PyObject *rot_obj = PyObject_GetAttr(t2d, s_str_rotation);
    if (rot_obj == NULL) {
        return -1;
    }
    if (extract_double(rot_obj, rot) < 0) {
        Py_DECREF(rot_obj);
        return -1;
    }
    Py_DECREF(rot_obj);

    PyObject *scale = PyObject_GetAttr(t2d, s_str_scale);
    if (scale == NULL) {
        return -1;
    }
    if (extract_pair(scale, sx, sy) < 0) {
        Py_DECREF(scale);
        return -1;
    }
    Py_DECREF(scale);
    return 0;
}

static PyObject *make_pair(double a, double b)
{
    PyObject *pa = PyFloat_FromDouble(a);
    PyObject *pb = PyFloat_FromDouble(b);
    if (pa == NULL || pb == NULL) {
        Py_XDECREF(pa);
        Py_XDECREF(pb);
        return NULL;
    }
    PyObject *tup = PyTuple_New(2);
    if (tup == NULL) {
        Py_DECREF(pa);
        Py_DECREF(pb);
        return NULL;
    }
    PyTuple_SET_ITEM(tup, 0, pa);
    PyTuple_SET_ITEM(tup, 1, pb);
    return tup;
}

static PyObject *make_transform_tuple(
    double x,
    double y,
    double rot,
    double sx,
    double sy)
{
    PyObject *pos = make_pair(x, y);
    PyObject *rot_obj = PyFloat_FromDouble(rot);
    PyObject *scale = make_pair(sx, sy);
    if (pos == NULL || rot_obj == NULL || scale == NULL) {
        Py_XDECREF(pos);
        Py_XDECREF(rot_obj);
        Py_XDECREF(scale);
        return NULL;
    }
    PyObject *tup = PyTuple_New(3);
    if (tup == NULL) {
        Py_DECREF(pos);
        Py_DECREF(rot_obj);
        Py_DECREF(scale);
        return NULL;
    }
    PyTuple_SET_ITEM(tup, 0, pos);
    PyTuple_SET_ITEM(tup, 1, rot_obj);
    PyTuple_SET_ITEM(tup, 2, scale);
    return tup;
}

static int write_transform2d(
    PyObject *t2d,
    double x,
    double y,
    double rot,
    double sx,
    double sy)
{
    PyObject *pos = make_pair(x, y);
    if (pos == NULL) {
        return -1;
    }
    if (PyObject_SetAttr(t2d, s_str_position, pos) < 0) {
        Py_DECREF(pos);
        return -1;
    }
    Py_DECREF(pos);

    PyObject *rot_obj = PyFloat_FromDouble(rot);
    if (rot_obj == NULL) {
        return -1;
    }
    if (PyObject_SetAttr(t2d, s_str_rotation, rot_obj) < 0) {
        Py_DECREF(rot_obj);
        return -1;
    }
    Py_DECREF(rot_obj);

    PyObject *scale = make_pair(sx, sy);
    if (scale == NULL) {
        return -1;
    }
    if (PyObject_SetAttr(t2d, s_str_scale, scale) < 0) {
        Py_DECREF(scale);
        return -1;
    }
    Py_DECREF(scale);
    return 0;
}

static int check_valid_index(
    NativeTransformStoreObject *self,
    PyObject *idx_obj,
    Py_ssize_t *out_idx)
{
    Py_ssize_t idx = PyLong_AsSsize_t(idx_obj);
    if (idx == -1 && PyErr_Occurred()) {
        return -1;
    }
    if (idx < 0) {
        *out_idx = idx;
        return 0;
    }
    if (idx >= self->capacity) {
        PyErr_Format(
            PyExc_IndexError,
            "TransformStore slot index %zd out of range [0, %zd)",
            idx,
            self->capacity);
        return -1;
    }
    *out_idx = idx;
    return 0;
}

static int check_required_index(
    NativeTransformStoreObject *self,
    PyObject *idx_obj,
    Py_ssize_t *out_idx)
{
    Py_ssize_t idx = PyLong_AsSsize_t(idx_obj);
    if (idx == -1 && PyErr_Occurred()) {
        return -1;
    }
    if (idx < 0 || idx >= self->capacity) {
        PyErr_Format(
            PyExc_IndexError,
            "TransformStore slot index %zd out of range [0, %zd)",
            idx,
            self->capacity);
        return -1;
    }
    *out_idx = idx;
    return 0;
}

static void link_child_c(
    NativeTransformStoreObject *self,
    int32_t parent_idx,
    int32_t child_idx)
{
    self->parent[child_idx] = parent_idx;
    self->next_sibling[child_idx] = self->first_child[parent_idx];
    self->first_child[parent_idx] = child_idx;
}

static void unlink_child_c(
    NativeTransformStoreObject *self,
    int32_t parent_idx,
    int32_t child_idx)
{
    int32_t prev = SLOT_NONE;
    int32_t cur = self->first_child[parent_idx];
    while (cur != SLOT_NONE) {
        int32_t nxt = self->next_sibling[cur];
        if (cur == child_idx) {
            if (prev == SLOT_NONE) {
                self->first_child[parent_idx] = nxt;
            } else {
                self->next_sibling[prev] = nxt;
            }
            self->next_sibling[child_idx] = SLOT_NONE;
            self->parent[child_idx] = SLOT_NONE;
            return;
        }
        prev = cur;
        cur = nxt;
    }
}

static void clear_slot_c(NativeTransformStoreObject *self, int32_t index)
{
    Py_INCREF(Py_None);
    PyList_SetItem(self->nodes, (Py_ssize_t)index, Py_None);
    self->local_x[index] = 0.0;
    self->local_y[index] = 0.0;
    self->local_rot[index] = 0.0;
    self->local_sx[index] = 1.0;
    self->local_sy[index] = 1.0;
    self->world_x[index] = 0.0;
    self->world_y[index] = 0.0;
    self->world_rot[index] = 0.0;
    self->world_sx[index] = 1.0;
    self->world_sy[index] = 1.0;
    self->prev_world_x[index] = 0.0;
    self->prev_world_y[index] = 0.0;
    self->prev_world_rot[index] = 0.0;
    self->prev_world_sx[index] = 1.0;
    self->prev_world_sy[index] = 1.0;
    self->parent[index] = SLOT_NONE;
    self->first_child[index] = SLOT_NONE;
    self->next_sibling[index] = SLOT_NONE;
    self->dirty[index] = 0;
    self->fresh[index] = 0;
}

static int relocate_slot_c(
    NativeTransformStoreObject *self,
    int32_t src,
    int32_t dst)
{
    if (src == dst) {
        return 0;
    }

    self->local_x[dst] = self->local_x[src];
    self->local_y[dst] = self->local_y[src];
    self->local_rot[dst] = self->local_rot[src];
    self->local_sx[dst] = self->local_sx[src];
    self->local_sy[dst] = self->local_sy[src];

    self->world_x[dst] = self->world_x[src];
    self->world_y[dst] = self->world_y[src];
    self->world_rot[dst] = self->world_rot[src];
    self->world_sx[dst] = self->world_sx[src];
    self->world_sy[dst] = self->world_sy[src];

    self->prev_world_x[dst] = self->prev_world_x[src];
    self->prev_world_y[dst] = self->prev_world_y[src];
    self->prev_world_rot[dst] = self->prev_world_rot[src];
    self->prev_world_sx[dst] = self->prev_world_sx[src];
    self->prev_world_sy[dst] = self->prev_world_sy[src];

    self->parent[dst] = self->parent[src];
    self->first_child[dst] = self->first_child[src];
    self->next_sibling[dst] = self->next_sibling[src];
    self->dirty[dst] = self->dirty[src];
    self->fresh[dst] = self->fresh[src];

    PyObject *node = PyList_GET_ITEM(self->nodes, (Py_ssize_t)src);
    Py_INCREF(node);
    if (PyList_SetItem(self->nodes, (Py_ssize_t)dst, Py_NewRef(node)) < 0) {
        Py_DECREF(node);
        return -1;
    }
    if (PyList_SetItem(self->nodes, (Py_ssize_t)src, Py_NewRef(Py_None)) < 0) {
        Py_DECREF(node);
        return -1;
    }

    if (node != Py_None) {
        PyObject *dst_obj = PyLong_FromLong(dst);
        if (dst_obj == NULL) {
            Py_DECREF(node);
            return -1;
        }
        if (PyObject_SetAttr(node, s_str_transform_index, dst_obj) < 0) {
            Py_DECREF(dst_obj);
            Py_DECREF(node);
            return -1;
        }
        PyObject *ts = PyObject_GetAttr(node, s_str_transform);
        if (ts == NULL) {
            Py_DECREF(dst_obj);
            Py_DECREF(node);
            return -1;
        }
        if (PyObject_SetAttr(ts, s_str_store_index, dst_obj) < 0) {
            Py_DECREF(ts);
            Py_DECREF(dst_obj);
            Py_DECREF(node);
            return -1;
        }
        Py_DECREF(ts);
        Py_DECREF(dst_obj);
    }
    Py_DECREF(node);

    int32_t child = self->first_child[dst];
    while (child != SLOT_NONE) {
        self->parent[child] = dst;
        child = self->next_sibling[child];
    }

    int32_t parent = self->parent[dst];
    if (parent != SLOT_NONE) {
        if (self->first_child[parent] == src) {
            self->first_child[parent] = dst;
        } else {
            int32_t cur = self->first_child[parent];
            while (cur != SLOT_NONE && self->next_sibling[cur] != src) {
                cur = self->next_sibling[cur];
            }
            if (cur != SLOT_NONE) {
                self->next_sibling[cur] = dst;
            }
        }
    }

    return 0;
}

static int mark_dirty_subtree_c(
    NativeTransformStoreObject *self,
    int32_t root_idx)
{
    if (root_idx < 0 || root_idx >= self->count) {
        return 0;
    }
    Py_ssize_t sp = 0;
    if (push_scratch(self, &sp, root_idx) < 0) {
        return -1;
    }
    while (sp > 0) {
        int32_t cur = self->scratch_stack[--sp];
        self->dirty[cur] = 1;
        int32_t child = self->first_child[cur];
        while (child != SLOT_NONE) {
            if (push_scratch(self, &sp, child) < 0) {
                return -1;
            }
            child = self->next_sibling[child];
        }
    }
    return 0;
}

static int ensure_topo_c(
    NativeTransformStoreObject *self,
    PyObject *py_store,
    int32_t node_idx);

static int sync_slot_to_ts(
    NativeTransformStoreObject *self,
    int32_t index,
    PyObject *ts)
{
    PyObject *local_obj = PyObject_GetAttr(ts, s_str_local_priv);
    if (local_obj == NULL) {
        PyErr_Clear();
        local_obj = PyObject_GetAttr(ts, s_str_local);
        if (local_obj == NULL) {
            return -1;
        }
    }
    int rc = write_transform2d(
        local_obj,
        self->local_x[index],
        self->local_y[index],
        self->local_rot[index],
        self->local_sx[index],
        self->local_sy[index]);
    Py_DECREF(local_obj);
    if (rc < 0) {
        return -1;
    }

    PyObject *world_obj = PyObject_GetAttr(ts, s_str_world_priv);
    if (world_obj == NULL) {
        PyErr_Clear();
        world_obj = PyObject_GetAttr(ts, s_str_world);
        if (world_obj == NULL) {
            return -1;
        }
    }
    rc = write_transform2d(
        world_obj,
        self->world_x[index],
        self->world_y[index],
        self->world_rot[index],
        self->world_sx[index],
        self->world_sy[index]);
    Py_DECREF(world_obj);
    if (rc < 0) {
        return -1;
    }

    PyObject *prev_obj = PyObject_GetAttr(ts, s_str_prev_world_priv);
    if (prev_obj == NULL) {
        PyErr_Clear();
        prev_obj = PyObject_GetAttr(ts, s_str_prev_world);
        if (prev_obj == NULL) {
            return -1;
        }
    }
    rc = write_transform2d(
        prev_obj,
        self->prev_world_x[index],
        self->prev_world_y[index],
        self->prev_world_rot[index],
        self->prev_world_sx[index],
        self->prev_world_sy[index]);
    Py_DECREF(prev_obj);
    if (rc < 0) {
        return -1;
    }

    PyObject *dirty_obj = PyBool_FromLong(self->dirty[index] != 0);
    if (dirty_obj == NULL) {
        return -1;
    }
    if (PyObject_SetAttr(ts, s_str_dirty_priv, dirty_obj) < 0) {
        PyErr_Clear();
        if (PyObject_SetAttr(ts, s_str_dirty, dirty_obj) < 0) {
            Py_DECREF(dirty_obj);
            return -1;
        }
    }
    Py_DECREF(dirty_obj);
    return 0;
}

static int unbind_internal(
    NativeTransformStoreObject *self,
    PyObject *py_store,
    PyObject *node,
    int sync_back_to_ts)
{
    PyObject *idx_obj = PyObject_GetAttr(node, s_str_transform_index);
    if (idx_obj == NULL) {
        return -1;
    }
    Py_ssize_t index = PyLong_AsSsize_t(idx_obj);
    Py_DECREF(idx_obj);
    if (index == -1 && PyErr_Occurred()) {
        return -1;
    }
    if (index < 0) {
        return 0;
    }

    PyObject *cur_store = PyObject_GetAttr(node, s_str_transform_store);
    if (cur_store == NULL) {
        return -1;
    }
    int same_store = (cur_store == py_store);
    Py_DECREF(cur_store);
    if (!same_store) {
        return 0;
    }
    if (index >= self->count) {
        PyErr_Format(
            PyExc_IndexError,
            "unbind slot %zd >= count %zd",
            index,
            self->count);
        return -1;
    }

    int32_t idx32 = (int32_t)index;
    int32_t parent_idx = self->parent[idx32];
    if (parent_idx != SLOT_NONE) {
        unlink_child_c(self, parent_idx, idx32);
    }

    int32_t child = self->first_child[idx32];
    while (child != SLOT_NONE) {
        int32_t nxt = self->next_sibling[child];
        self->parent[child] = SLOT_NONE;
        self->next_sibling[child] = SLOT_NONE;
        child = nxt;
    }
    self->first_child[idx32] = SLOT_NONE;

    PyObject *ts = PyObject_GetAttr(node, s_str_transform);
    if (ts == NULL) {
        return -1;
    }
    if (sync_back_to_ts) {
        if (sync_slot_to_ts(self, idx32, ts) < 0) {
            Py_DECREF(ts);
            return -1;
        }
    }

    PyObject *neg_one = PyLong_FromLong(-1);
    if (neg_one == NULL) {
        Py_DECREF(ts);
        return -1;
    }
    if (PyObject_SetAttr(ts, s_str_store, Py_None) < 0 ||
        PyObject_SetAttr(ts, s_str_store_index, neg_one) < 0 ||
        PyObject_SetAttr(node, s_str_transform_index, neg_one) < 0 ||
        PyObject_SetAttr(node, s_str_transform_store, Py_None) < 0) {
        Py_DECREF(neg_one);
        Py_DECREF(ts);
        return -1;
    }
    Py_DECREF(neg_one);
    Py_DECREF(ts);

    if (PyList_SetItem(self->nodes, index, Py_NewRef(Py_None)) < 0) {
        return -1;
    }
    self->parent[idx32] = SLOT_NONE;
    self->next_sibling[idx32] = SLOT_NONE;

    Py_ssize_t last = self->count - 1;
    /* Decrement BEFORE the cascade so any nested unbind computes ``last``
     * from the updated count instead of relocating an already-vacated slot.
     */
    self->count -= 1;
    if (index != last) {
        if (relocate_slot_c(self, (int32_t)last, idx32) < 0) {
            return -1;
        }
        clear_slot_c(self, (int32_t)last);
        if (PyList_GET_ITEM(self->nodes, index) != Py_None) {
            if (ensure_topo_c(self, py_store, idx32) < 0) {
                return -1;
            }
        }
    } else {
        clear_slot_c(self, (int32_t)last);
    }

    return 0;
}

static int collect_subtree_c(
    NativeTransformStoreObject *self,
    int32_t root_idx,
    int32_t **out_order,
    Py_ssize_t *out_len)
{
    Py_ssize_t cap = 16;
    Py_ssize_t stack_cap = 16;
    Py_ssize_t len = 0;
    Py_ssize_t sp = 0;

    int32_t *order = (int32_t *)malloc((size_t)cap * sizeof(int32_t));
    int32_t *stack = (int32_t *)malloc((size_t)stack_cap * sizeof(int32_t));
    int32_t *kids = NULL;
    Py_ssize_t kids_cap = 0;

    if (order == NULL || stack == NULL) {
        free(order);
        free(stack);
        PyErr_NoMemory();
        return -1;
    }

    stack[sp++] = root_idx;
    while (sp > 0) {
        int32_t cur = stack[--sp];
        if (len >= cap) {
            Py_ssize_t new_cap = cap * 2;
            int32_t *p = (int32_t *)realloc(order, (size_t)new_cap * sizeof(int32_t));
            if (p == NULL) {
                free(order);
                free(stack);
                free(kids);
                PyErr_NoMemory();
                return -1;
            }
            order = p;
            cap = new_cap;
        }
        order[len++] = cur;

        Py_ssize_t nkids = 0;
        int32_t child = self->first_child[cur];
        while (child != SLOT_NONE) {
            if (nkids >= kids_cap) {
                Py_ssize_t new_kcap = kids_cap == 0 ? 8 : kids_cap * 2;
                int32_t *kp = (int32_t *)realloc(
                    kids,
                    (size_t)new_kcap * sizeof(int32_t));
                if (kp == NULL) {
                    free(order);
                    free(stack);
                    free(kids);
                    PyErr_NoMemory();
                    return -1;
                }
                kids = kp;
                kids_cap = new_kcap;
            }
            kids[nkids++] = child;
            child = self->next_sibling[child];
        }

        for (Py_ssize_t k = nkids - 1; k >= 0; k--) {
            if (sp >= stack_cap) {
                Py_ssize_t new_scap = stack_cap * 2;
                int32_t *sp_buf = (int32_t *)realloc(
                    stack,
                    (size_t)new_scap * sizeof(int32_t));
                if (sp_buf == NULL) {
                    free(order);
                    free(stack);
                    free(kids);
                    PyErr_NoMemory();
                    return -1;
                }
                stack = sp_buf;
                stack_cap = new_scap;
            }
            stack[sp++] = kids[k];
        }
    }

    free(stack);
    free(kids);
    *out_order = order;
    *out_len = len;
    return 0;
}

static int link_to_bound_parent(
    NativeTransformStoreObject *self,
    PyObject *py_store,
    PyObject *node,
    int32_t index)
{
    PyObject *parent = PyObject_GetAttr(node, s_str_parent);
    if (parent == NULL) {
        return -1;
    }
    if (parent == Py_None) {
        Py_DECREF(parent);
        return 0;
    }

    PyObject *p_store = PyObject_GetAttr(parent, s_str_transform_store);
    if (p_store == NULL) {
        Py_DECREF(parent);
        return -1;
    }
    int same_store = (p_store == py_store);
    Py_DECREF(p_store);
    if (!same_store) {
        Py_DECREF(parent);
        return 0;
    }

    PyObject *p_idx_obj = PyObject_GetAttr(parent, s_str_transform_index);
    Py_DECREF(parent);
    if (p_idx_obj == NULL) {
        return -1;
    }
    Py_ssize_t pidx = PyLong_AsSsize_t(p_idx_obj);
    Py_DECREF(p_idx_obj);
    if (pidx == -1 && PyErr_Occurred()) {
        return -1;
    }
    if (pidx >= 0) {
        link_child_c(self, (int32_t)pidx, index);
        if (pidx >= (Py_ssize_t)index) {
            if (ensure_topo_c(self, py_store, index) < 0) {
                return -1;
            }
        }
    }
    return 0;
}

static int reassign_subtree_high_c(
    NativeTransformStoreObject *self,
    PyObject *py_store,
    int32_t root_idx)
{
    int32_t *order = NULL;
    Py_ssize_t len = 0;
    if (collect_subtree_c(self, root_idx, &order, &len) < 0) {
        return -1;
    }
    if (len == 0) {
        free(order);
        return 0;
    }

    SlotSnapshot *snaps = (SlotSnapshot *)calloc((size_t)len, sizeof(SlotSnapshot));
    if (snaps == NULL) {
        free(order);
        PyErr_NoMemory();
        return -1;
    }

    int any_node = 0;
    for (Py_ssize_t k = 0; k < len; k++) {
        int32_t i = order[k];
        PyObject *node = PyList_GET_ITEM(self->nodes, (Py_ssize_t)i);
        if (node != Py_None) {
            any_node = 1;
            Py_INCREF(node);
            snaps[k].node = node;
            snaps[k].ts = PyObject_GetAttr(node, s_str_transform);
            if (snaps[k].ts == NULL) {
                for (Py_ssize_t j = 0; j <= k; j++) {
                    Py_XDECREF(snaps[j].node);
                    Py_XDECREF(snaps[j].ts);
                }
                free(snaps);
                free(order);
                return -1;
            }
        }
        snaps[k].local_x = self->local_x[i];
        snaps[k].local_y = self->local_y[i];
        snaps[k].local_rot = self->local_rot[i];
        snaps[k].local_sx = self->local_sx[i];
        snaps[k].local_sy = self->local_sy[i];
        snaps[k].world_x = self->world_x[i];
        snaps[k].world_y = self->world_y[i];
        snaps[k].world_rot = self->world_rot[i];
        snaps[k].world_sx = self->world_sx[i];
        snaps[k].world_sy = self->world_sy[i];
        snaps[k].prev_world_x = self->prev_world_x[i];
        snaps[k].prev_world_y = self->prev_world_y[i];
        snaps[k].prev_world_rot = self->prev_world_rot[i];
        snaps[k].prev_world_sx = self->prev_world_sx[i];
        snaps[k].prev_world_sy = self->prev_world_sy[i];
        snaps[k].dirty = self->dirty[i];
        snaps[k].fresh = self->fresh[i];
    }

    if (!any_node) {
        free(snaps);
        free(order);
        return 0;
    }

    int err = 0;
    /* Unbind children first so parent unbind does not orphan mid-store links. */
    for (Py_ssize_t k = len - 1; k >= 0; k--) {
        if (snaps[k].node != NULL) {
            if (unbind_internal(self, py_store, snaps[k].node, 0) < 0) {
                err = -1;
                goto cleanup;
            }
        }
    }

    /* Rebind in preorder so parents receive lower indices than children. */
    for (Py_ssize_t k = 0; k < len; k++) {
        PyObject *node = snaps[k].node;
        PyObject *ts = snaps[k].ts;
        if (node == NULL) {
            continue;
        }
        if (self->count >= self->capacity) {
            if (store_grow(self) < 0) {
                err = -1;
                goto cleanup;
            }
        }
        Py_ssize_t idx = self->count;
        self->count += 1;

        self->local_x[idx] = snaps[k].local_x;
        self->local_y[idx] = snaps[k].local_y;
        self->local_rot[idx] = snaps[k].local_rot;
        self->local_sx[idx] = snaps[k].local_sx;
        self->local_sy[idx] = snaps[k].local_sy;
        self->world_x[idx] = snaps[k].world_x;
        self->world_y[idx] = snaps[k].world_y;
        self->world_rot[idx] = snaps[k].world_rot;
        self->world_sx[idx] = snaps[k].world_sx;
        self->world_sy[idx] = snaps[k].world_sy;
        self->prev_world_x[idx] = snaps[k].prev_world_x;
        self->prev_world_y[idx] = snaps[k].prev_world_y;
        self->prev_world_rot[idx] = snaps[k].prev_world_rot;
        self->prev_world_sx[idx] = snaps[k].prev_world_sx;
        self->prev_world_sy[idx] = snaps[k].prev_world_sy;
        self->dirty[idx] = 1;
        self->fresh[idx] = snaps[k].fresh;
        self->first_child[idx] = SLOT_NONE;
        self->next_sibling[idx] = SLOT_NONE;
        self->parent[idx] = SLOT_NONE;

        if (PyList_SetItem(self->nodes, idx, Py_NewRef(node)) < 0) {
            err = -1;
            goto cleanup;
        }

        PyObject *idx_obj = PyLong_FromSsize_t(idx);
        if (idx_obj == NULL) {
            err = -1;
            goto cleanup;
        }
        if (PyObject_SetAttr(node, s_str_transform_index, idx_obj) < 0 ||
            PyObject_SetAttr(node, s_str_transform_store, py_store) < 0 ||
            PyObject_SetAttr(ts, s_str_store, py_store) < 0 ||
            PyObject_SetAttr(ts, s_str_store_index, idx_obj) < 0) {
            Py_DECREF(idx_obj);
            err = -1;
            goto cleanup;
        }
        Py_DECREF(idx_obj);

        if (link_to_bound_parent(self, py_store, node, (int32_t)idx) < 0) {
            err = -1;
            goto cleanup;
        }
    }

cleanup:
    for (Py_ssize_t k = 0; k < len; k++) {
        Py_XDECREF(snaps[k].node);
        Py_XDECREF(snaps[k].ts);
    }
    free(snaps);
    free(order);
    return err;
}

static int ensure_topo_c(
    NativeTransformStoreObject *self,
    PyObject *py_store,
    int32_t node_idx)
{
    if (self->suppress_topo) {
        return 0;
    }
    int32_t parent_idx = self->parent[node_idx];
    if (parent_idx == SLOT_NONE || parent_idx < node_idx) {
        return 0;
    }
    return reassign_subtree_high_c(self, py_store, node_idx);
}

static PyObject *store_new(
    PyTypeObject *type,
    PyObject *args,
    PyObject *kwds)
{
    (void)args;
    (void)kwds;
    NativeTransformStoreObject *self =
        (NativeTransformStoreObject *)type->tp_alloc(type, 0);
    if (self == NULL) {
        return NULL;
    }
    self->capacity = 0;
    self->count = 0;
    self->buffer_exports = 0;
    self->suppress_topo = 0;
    self->nodes = NULL;
    return (PyObject *)self;
}

static int store_init(
    NativeTransformStoreObject *self,
    PyObject *args,
    PyObject *kwds)
{
    static char *kwlist[] = {"capacity", NULL};
    Py_ssize_t cap = DEFAULT_INITIAL_CAP;
    if (!PyArg_ParseTupleAndKeywords(args, kwds, "|n", kwlist, &cap)) {
        return -1;
    }
    if (cap < 1) {
        cap = 1;
    }
    Py_CLEAR(self->nodes);
    free_all_buffers(self);
    self->suppress_topo = 0;
    self->buffer_exports = 0;
    return store_alloc_arrays(self, cap);
}

static int store_traverse(
    NativeTransformStoreObject *self,
    visitproc visit,
    void *arg)
{
    Py_VISIT(self->nodes);
    return 0;
}

static int store_clear(NativeTransformStoreObject *self)
{
    Py_CLEAR(self->nodes);
    return 0;
}

static void store_dealloc(NativeTransformStoreObject *self)
{
    PyObject_GC_UnTrack((PyObject *)self);
    Py_CLEAR(self->nodes);
    free_all_buffers(self);
    Py_TYPE(self)->tp_free((PyObject *)self);
}

/* bind(py_store, node) -> int */
static PyObject *store_bind(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 2) {
        PyErr_Format(PyExc_TypeError, "bind expects 2 args, got %zd", nargs);
        return NULL;
    }
    PyObject *py_store = args[0];
    PyObject *node = args[1];

    PyObject *cur_store = PyObject_GetAttr(node, s_str_transform_store);
    if (cur_store == NULL) {
        return NULL;
    }
    int already_bound = (cur_store == py_store);
    Py_DECREF(cur_store);
    if (already_bound) {
        PyObject *cur_idx_obj = PyObject_GetAttr(node, s_str_transform_index);
        if (cur_idx_obj == NULL) {
            return NULL;
        }
        Py_ssize_t cur_idx = PyLong_AsSsize_t(cur_idx_obj);
        if (cur_idx == -1 && PyErr_Occurred()) {
            Py_DECREF(cur_idx_obj);
            return NULL;
        }
        if (cur_idx >= 0) {
            return cur_idx_obj;
        }
        Py_DECREF(cur_idx_obj);
    }

    PyObject *ts = PyObject_GetAttr(node, s_str_transform);
    if (ts == NULL) {
        return NULL;
    }

    double lx, ly, lrot, lsx, lsy;
    double wx, wy, wrot, wsx, wsy;
    double pwx, pwy, pwrot, pwsx, pwsy;

    PyObject *local_obj = PyObject_GetAttr(ts, s_str_local);
    if (local_obj == NULL) {
        Py_DECREF(ts);
        return NULL;
    }
    if (extract_transform2d(local_obj, &lx, &ly, &lrot, &lsx, &lsy) < 0) {
        Py_DECREF(local_obj);
        Py_DECREF(ts);
        return NULL;
    }
    Py_DECREF(local_obj);

    PyObject *world_obj = PyObject_GetAttr(ts, s_str_world);
    if (world_obj == NULL) {
        Py_DECREF(ts);
        return NULL;
    }
    if (extract_transform2d(world_obj, &wx, &wy, &wrot, &wsx, &wsy) < 0) {
        Py_DECREF(world_obj);
        Py_DECREF(ts);
        return NULL;
    }
    Py_DECREF(world_obj);

    PyObject *prev_obj = PyObject_GetAttr(ts, s_str_prev_world);
    if (prev_obj == NULL) {
        Py_DECREF(ts);
        return NULL;
    }
    if (extract_transform2d(prev_obj, &pwx, &pwy, &pwrot, &pwsx, &pwsy) < 0) {
        Py_DECREF(prev_obj);
        Py_DECREF(ts);
        return NULL;
    }
    Py_DECREF(prev_obj);

    if (self->count >= self->capacity) {
        if (store_grow(self) < 0) {
            Py_DECREF(ts);
            return NULL;
        }
    }
    Py_ssize_t index = self->count;
    self->count += 1;

    self->local_x[index] = lx;
    self->local_y[index] = ly;
    self->local_rot[index] = lrot;
    self->local_sx[index] = lsx;
    self->local_sy[index] = lsy;

    self->world_x[index] = wx;
    self->world_y[index] = wy;
    self->world_rot[index] = wrot;
    self->world_sx[index] = wsx;
    self->world_sy[index] = wsy;

    self->prev_world_x[index] = pwx;
    self->prev_world_y[index] = pwy;
    self->prev_world_rot[index] = pwrot;
    self->prev_world_sx[index] = pwsx;
    self->prev_world_sy[index] = pwsy;

    self->dirty[index] = 1;
    self->fresh[index] = 1;
    self->first_child[index] = SLOT_NONE;
    self->next_sibling[index] = SLOT_NONE;
    self->parent[index] = SLOT_NONE;

    if (PyList_SetItem(self->nodes, index, Py_NewRef(node)) < 0) {
        Py_DECREF(ts);
        return NULL;
    }

    PyObject *idx_obj = PyLong_FromSsize_t(index);
    if (idx_obj == NULL) {
        Py_DECREF(ts);
        return NULL;
    }
    if (PyObject_SetAttr(node, s_str_transform_index, idx_obj) < 0 ||
        PyObject_SetAttr(node, s_str_transform_store, py_store) < 0 ||
        PyObject_SetAttr(ts, s_str_store, py_store) < 0 ||
        PyObject_SetAttr(ts, s_str_store_index, idx_obj) < 0) {
        Py_DECREF(idx_obj);
        Py_DECREF(ts);
        return NULL;
    }
    Py_DECREF(idx_obj);
    Py_DECREF(ts);

    if (link_to_bound_parent(self, py_store, node, (int32_t)index) < 0) {
        return NULL;
    }

    return PyObject_GetAttr(node, s_str_transform_index);
}

/* unbind(py_store, node) -> None */
static PyObject *store_unbind(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 2) {
        PyErr_Format(PyExc_TypeError, "unbind expects 2 args, got %zd", nargs);
        return NULL;
    }
    if (unbind_internal(self, args[0], args[1], 1) < 0) {
        return NULL;
    }
    Py_RETURN_NONE;
}

/* reparent(py_store, node, new_parent) -> None */
static PyObject *store_reparent(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 3) {
        PyErr_Format(PyExc_TypeError, "reparent expects 3 args, got %zd", nargs);
        return NULL;
    }
    PyObject *py_store = args[0];
    PyObject *node = args[1];
    PyObject *new_parent = args[2];

    PyObject *idx_obj = PyObject_GetAttr(node, s_str_transform_index);
    if (idx_obj == NULL) {
        return NULL;
    }
    Py_ssize_t index = PyLong_AsSsize_t(idx_obj);
    Py_DECREF(idx_obj);
    if (index == -1 && PyErr_Occurred()) {
        return NULL;
    }
    if (index < 0) {
        Py_RETURN_NONE;
    }

    PyObject *cur_store = PyObject_GetAttr(node, s_str_transform_store);
    if (cur_store == NULL) {
        return NULL;
    }
    int same_store = (cur_store == py_store);
    Py_DECREF(cur_store);
    if (!same_store) {
        Py_RETURN_NONE;
    }
    if (index >= self->count) {
        PyErr_Format(
            PyExc_IndexError,
            "reparent slot %zd >= count %zd",
            index,
            self->count);
        return NULL;
    }

    int32_t idx32 = (int32_t)index;
    int32_t old_parent = self->parent[idx32];
    if (old_parent != SLOT_NONE) {
        unlink_child_c(self, old_parent, idx32);
    }
    self->parent[idx32] = SLOT_NONE;
    self->next_sibling[idx32] = SLOT_NONE;

    if (new_parent != Py_None) {
        PyObject *np_store = PyObject_GetAttr(new_parent, s_str_transform_store);
        if (np_store == NULL) {
            return NULL;
        }
        int np_same = (np_store == py_store);
        Py_DECREF(np_store);
        if (np_same) {
            PyObject *p_idx_obj = PyObject_GetAttr(new_parent, s_str_transform_index);
            if (p_idx_obj == NULL) {
                return NULL;
            }
            Py_ssize_t pidx = PyLong_AsSsize_t(p_idx_obj);
            Py_DECREF(p_idx_obj);
            if (pidx == -1 && PyErr_Occurred()) {
                return NULL;
            }
            if (pidx >= 0) {
                link_child_c(self, (int32_t)pidx, idx32);
                if (pidx >= index) {
                    if (ensure_topo_c(self, py_store, idx32) < 0) {
                        return NULL;
                    }
                }
            }
        }
    }

    PyObject *cur_idx_obj = PyObject_GetAttr(node, s_str_transform_index);
    if (cur_idx_obj == NULL) {
        return NULL;
    }
    Py_ssize_t cur_idx = PyLong_AsSsize_t(cur_idx_obj);
    Py_DECREF(cur_idx_obj);
    if (cur_idx == -1 && PyErr_Occurred()) {
        return NULL;
    }
    if (cur_idx >= 0 && cur_idx < self->count) {
        if (mark_dirty_subtree_c(self, (int32_t)cur_idx) < 0) {
            return NULL;
        }
    }

    Py_RETURN_NONE;
}

static PyObject *store_begin_suppress_topo(
    NativeTransformStoreObject *self,
    PyObject *Py_UNUSED(ignored))
{
    self->suppress_topo = 1;
    Py_RETURN_NONE;
}

static PyObject *store_end_suppress_topo(
    NativeTransformStoreObject *self,
    PyObject *Py_UNUSED(ignored))
{
    self->suppress_topo = 0;
    Py_RETURN_NONE;
}

/* write_local(index, x, y, rot, sx, sy) -> None */
static PyObject *store_write_local(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 6) {
        PyErr_Format(PyExc_TypeError, "write_local expects 6 args, got %zd", nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_valid_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    if (idx < 0) {
        Py_RETURN_NONE;
    }

    double v;
    if (args[1] != Py_None) {
        if (extract_double(args[1], &v) < 0) {
            return NULL;
        }
        self->local_x[idx] = v;
    }
    if (args[2] != Py_None) {
        if (extract_double(args[2], &v) < 0) {
            return NULL;
        }
        self->local_y[idx] = v;
    }
    if (args[3] != Py_None) {
        if (extract_double(args[3], &v) < 0) {
            return NULL;
        }
        self->local_rot[idx] = v;
    }
    if (args[4] != Py_None) {
        if (extract_double(args[4], &v) < 0) {
            return NULL;
        }
        self->local_sx[idx] = v;
    }
    if (args[5] != Py_None) {
        if (extract_double(args[5], &v) < 0) {
            return NULL;
        }
        self->local_sy[idx] = v;
    }
    self->dirty[idx] = 1;
    Py_RETURN_NONE;
}

/* mark_dirty_subtree(index) -> None */
static PyObject *store_mark_dirty_subtree(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 1) {
        PyErr_Format(
            PyExc_TypeError,
            "mark_dirty_subtree expects 1 arg, got %zd",
            nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_valid_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    if (idx < 0) {
        Py_RETURN_NONE;
    }
    if (mark_dirty_subtree_c(self, (int32_t)idx) < 0) {
        return NULL;
    }
    Py_RETURN_NONE;
}

/* apply_physics_state(index, local_pos, local_rot, world_pos, world_rot,
 *                     previous_world_pos, previous_world_rot,
 *                     previous_world_scale, world_scale) -> None
 */
static PyObject *store_apply_physics_state(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 9) {
        PyErr_Format(
            PyExc_TypeError,
            "apply_physics_state expects 9 args, got %zd",
            nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_valid_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    if (idx < 0) {
        Py_RETURN_NONE;
    }

    double lx, ly, lrot;
    double wx, wy, wrot;
    double pwx, pwy, pwrot;
    double wsx = 0.0, wsy = 0.0;
    double pwsx = 0.0, pwsy = 0.0;
    int has_ws = (args[8] != Py_None);
    int has_pws = (args[7] != Py_None);

    if (extract_pair(args[1], &lx, &ly) < 0 ||
        extract_double(args[2], &lrot) < 0 ||
        extract_pair(args[3], &wx, &wy) < 0 ||
        extract_double(args[4], &wrot) < 0 ||
        extract_pair(args[5], &pwx, &pwy) < 0 ||
        extract_double(args[6], &pwrot) < 0) {
        return NULL;
    }
    if (has_ws && extract_pair(args[8], &wsx, &wsy) < 0) {
        return NULL;
    }
    if (has_pws && extract_pair(args[7], &pwsx, &pwsy) < 0) {
        return NULL;
    }

    self->local_x[idx] = lx;
    self->local_y[idx] = ly;
    self->local_rot[idx] = lrot;

    self->world_x[idx] = wx;
    self->world_y[idx] = wy;
    self->world_rot[idx] = wrot;
    if (has_ws) {
        self->world_sx[idx] = wsx;
        self->world_sy[idx] = wsy;
    }

    self->prev_world_x[idx] = pwx;
    self->prev_world_y[idx] = pwy;
    self->prev_world_rot[idx] = pwrot;
    if (has_pws) {
        self->prev_world_sx[idx] = pwsx;
        self->prev_world_sy[idx] = pwsy;
    } else {
        self->prev_world_sx[idx] = self->world_sx[idx];
        self->prev_world_sy[idx] = self->world_sy[idx];
    }

    self->dirty[idx] = 0;
    self->fresh[idx] = 0;
    Py_RETURN_NONE;
}

/* reset_interpolation(index) -> None */
static PyObject *store_reset_interpolation(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 1) {
        PyErr_Format(
            PyExc_TypeError,
            "reset_interpolation expects 1 arg, got %zd",
            nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_valid_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    if (idx < 0) {
        Py_RETURN_NONE;
    }
    self->prev_world_x[idx] = self->world_x[idx];
    self->prev_world_y[idx] = self->world_y[idx];
    self->prev_world_rot[idx] = self->world_rot[idx];
    self->prev_world_sx[idx] = self->world_sx[idx];
    self->prev_world_sy[idx] = self->world_sy[idx];
    self->fresh[idx] = 0;
    Py_RETURN_NONE;
}

/* sync() -> list[int] */
static PyObject *store_sync(
    NativeTransformStoreObject *self,
    PyObject *Py_UNUSED(ignored))
{
    static const double DEG_TO_RAD = 3.14159265358979323846 / 180.0;
    Py_ssize_t count = self->count;
    PyObject *recomputed_list = PyList_New(0);
    if (recomputed_list == NULL) {
        return NULL;
    }
    if (count == 0) {
        return recomputed_list;
    }

    memset(self->recomputed, 0, (size_t)count * sizeof(uint8_t));

    for (Py_ssize_t i = 0; i < count; i++) {
        if (PyList_GET_ITEM(self->nodes, i) == Py_None) {
            continue;
        }
        int32_t parent_idx = self->parent[i];
        int need = (self->dirty[i] != 0);
        if (!need && parent_idx != SLOT_NONE && parent_idx >= 0 &&
            (Py_ssize_t)parent_idx < count) {
            if (self->recomputed[parent_idx] != 0) {
                need = 1;
            }
        }

        if (!need) {
            self->prev_world_x[i] = self->world_x[i];
            self->prev_world_y[i] = self->world_y[i];
            self->prev_world_rot[i] = self->world_rot[i];
            self->prev_world_sx[i] = self->world_sx[i];
            self->prev_world_sy[i] = self->world_sy[i];
            self->fresh[i] = 0;
            continue;
        }

        self->prev_world_x[i] = self->world_x[i];
        self->prev_world_y[i] = self->world_y[i];
        self->prev_world_rot[i] = self->world_rot[i];
        self->prev_world_sx[i] = self->world_sx[i];
        self->prev_world_sy[i] = self->world_sy[i];

        double ilx = self->local_x[i];
        double ily = self->local_y[i];
        double ilr = self->local_rot[i];
        double ilsx = self->local_sx[i];
        double ilsy = self->local_sy[i];

        double iwx, iwy, iwr, iwsx, iwsy;
        if (parent_idx == SLOT_NONE) {
            iwx = ilx;
            iwy = ily;
            iwr = ilr;
            iwsx = ilsx;
            iwsy = ilsy;
        } else {
            double pwx = self->world_x[parent_idx];
            double pwy = self->world_y[parent_idx];
            double pwr = self->world_rot[parent_idx];
            double pwsx = self->world_sx[parent_idx];
            double pwsy = self->world_sy[parent_idx];
            double scaled_x = ilx * pwsx;
            double scaled_y = ily * pwsy;
            double rad = pwr * DEG_TO_RAD;
            double cos_r = cos(rad);
            double sin_r = sin(rad);
            iwx = pwx + (scaled_x * cos_r - scaled_y * sin_r);
            iwy = pwy + (scaled_x * sin_r + scaled_y * cos_r);
            iwr = pwr + ilr;
            iwsx = pwsx * ilsx;
            iwsy = pwsy * ilsy;
        }

        self->world_x[i] = iwx;
        self->world_y[i] = iwy;
        self->world_rot[i] = iwr;
        self->world_sx[i] = iwsx;
        self->world_sy[i] = iwsy;
        self->dirty[i] = 0;
        self->recomputed[i] = 1;

        if (self->fresh[i]) {
            self->prev_world_x[i] = iwx;
            self->prev_world_y[i] = iwy;
            self->prev_world_rot[i] = iwr;
            self->prev_world_sx[i] = iwsx;
            self->prev_world_sy[i] = iwsy;
            self->fresh[i] = 0;
        }

        PyObject *idx_obj = PyLong_FromSsize_t(i);
        if (idx_obj == NULL) {
            Py_DECREF(recomputed_list);
            return NULL;
        }
        if (PyList_Append(recomputed_list, idx_obj) < 0) {
            Py_DECREF(idx_obj);
            Py_DECREF(recomputed_list);
            return NULL;
        }
        Py_DECREF(idx_obj);
    }

    return recomputed_list;
}

/* lerp_world(index, alpha) -> ((x, y), rot, (sx, sy)) */
static PyObject *store_lerp_world(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 2) {
        PyErr_Format(PyExc_TypeError, "lerp_world expects 2 args, got %zd", nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double alpha = 0.0;
    if (extract_double(args[1], &alpha) < 0) {
        return NULL;
    }

    if (alpha >= 1.0) {
        return make_transform_tuple(
            self->world_x[idx],
            self->world_y[idx],
            self->world_rot[idx],
            self->world_sx[idx],
            self->world_sy[idx]);
    }
    if (alpha <= 0.0) {
        return make_transform_tuple(
            self->prev_world_x[idx],
            self->prev_world_y[idx],
            self->prev_world_rot[idx],
            self->prev_world_sx[idx],
            self->prev_world_sy[idx]);
    }

    double x = self->prev_world_x[idx] +
               (self->world_x[idx] - self->prev_world_x[idx]) * alpha;
    double y = self->prev_world_y[idx] +
               (self->world_y[idx] - self->prev_world_y[idx]) * alpha;
    double r = self->prev_world_rot[idx] +
               (self->world_rot[idx] - self->prev_world_rot[idx]) * alpha;
    double sx = self->prev_world_sx[idx] +
                (self->world_sx[idx] - self->prev_world_sx[idx]) * alpha;
    double sy = self->prev_world_sy[idx] +
                (self->world_sy[idx] - self->prev_world_sy[idx]) * alpha;

    return make_transform_tuple(x, y, r, sx, sy);
}

static int resolve_kind_ptrs(
    NativeTransformStoreObject *self,
    PyObject *kind_obj,
    double **out_x,
    double **out_y,
    double **out_rot,
    double **out_sx,
    double **out_sy,
    int *out_kind)
{
    long kind = PyLong_AsLong(kind_obj);
    if (kind == -1 && PyErr_Occurred()) {
        return -1;
    }
    switch (kind) {
    case KIND_LOCAL:
        *out_x = self->local_x;
        *out_y = self->local_y;
        *out_rot = self->local_rot;
        *out_sx = self->local_sx;
        *out_sy = self->local_sy;
        *out_kind = KIND_LOCAL;
        return 0;
    case KIND_WORLD:
        *out_x = self->world_x;
        *out_y = self->world_y;
        *out_rot = self->world_rot;
        *out_sx = self->world_sx;
        *out_sy = self->world_sy;
        *out_kind = KIND_WORLD;
        return 0;
    case KIND_PREV_WORLD:
        *out_x = self->prev_world_x;
        *out_y = self->prev_world_y;
        *out_rot = self->prev_world_rot;
        *out_sx = self->prev_world_sx;
        *out_sy = self->prev_world_sy;
        *out_kind = KIND_PREV_WORLD;
        return 0;
    default:
        PyErr_Format(PyExc_ValueError, "invalid transform kind: %ld", kind);
        return -1;
    }
}

/* get_slot_transform(index, kind) -> ((x, y), rot, (sx, sy)) */
static PyObject *store_get_slot_transform(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 2) {
        PyErr_Format(
            PyExc_TypeError,
            "get_slot_transform expects 2 args, got %zd",
            nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double *ax, *ay, *arot, *asx, *asy;
    int kind = 0;
    if (resolve_kind_ptrs(
            self, args[1], &ax, &ay, &arot, &asx, &asy, &kind) < 0) {
        return NULL;
    }
    return make_transform_tuple(ax[idx], ay[idx], arot[idx], asx[idx], asy[idx]);
}

/* get_slot_pos(index, kind) -> (x, y) */
static PyObject *store_get_slot_pos(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 2) {
        PyErr_Format(PyExc_TypeError, "get_slot_pos expects 2 args, got %zd", nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double *ax, *ay, *arot, *asx, *asy;
    int kind = 0;
    if (resolve_kind_ptrs(
            self, args[1], &ax, &ay, &arot, &asx, &asy, &kind) < 0) {
        return NULL;
    }
    return make_pair(ax[idx], ay[idx]);
}

/* get_slot_rot(index, kind) -> float */
static PyObject *store_get_slot_rot(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 2) {
        PyErr_Format(PyExc_TypeError, "get_slot_rot expects 2 args, got %zd", nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double *ax, *ay, *arot, *asx, *asy;
    int kind = 0;
    if (resolve_kind_ptrs(
            self, args[1], &ax, &ay, &arot, &asx, &asy, &kind) < 0) {
        return NULL;
    }
    return PyFloat_FromDouble(arot[idx]);
}

/* get_slot_scale(index, kind) -> (sx, sy) */
static PyObject *store_get_slot_scale(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 2) {
        PyErr_Format(
            PyExc_TypeError,
            "get_slot_scale expects 2 args, got %zd",
            nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double *ax, *ay, *arot, *asx, *asy;
    int kind = 0;
    if (resolve_kind_ptrs(
            self, args[1], &ax, &ay, &arot, &asx, &asy, &kind) < 0) {
        return NULL;
    }
    return make_pair(asx[idx], asy[idx]);
}

/* set_slot_transform(index, kind, x, y, rot, sx, sy) -> None */
static PyObject *store_set_slot_transform(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 7) {
        PyErr_Format(
            PyExc_TypeError,
            "set_slot_transform expects 7 args, got %zd",
            nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double *ax, *ay, *arot, *asx, *asy;
    int kind = 0;
    if (resolve_kind_ptrs(
            self, args[1], &ax, &ay, &arot, &asx, &asy, &kind) < 0) {
        return NULL;
    }
    double x, y, rot, sx, sy;
    if (extract_double(args[2], &x) < 0 ||
        extract_double(args[3], &y) < 0 ||
        extract_double(args[4], &rot) < 0 ||
        extract_double(args[5], &sx) < 0 ||
        extract_double(args[6], &sy) < 0) {
        return NULL;
    }
    ax[idx] = x;
    ay[idx] = y;
    arot[idx] = rot;
    asx[idx] = sx;
    asy[idx] = sy;
    if (kind == KIND_LOCAL) {
        self->dirty[idx] = 1;
    }
    Py_RETURN_NONE;
}

/* set_slot_pos(index, kind, x, y) -> None */
static PyObject *store_set_slot_pos(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 4) {
        PyErr_Format(PyExc_TypeError, "set_slot_pos expects 4 args, got %zd", nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double *ax, *ay, *arot, *asx, *asy;
    int kind = 0;
    if (resolve_kind_ptrs(
            self, args[1], &ax, &ay, &arot, &asx, &asy, &kind) < 0) {
        return NULL;
    }
    double x, y;
    if (extract_double(args[2], &x) < 0 || extract_double(args[3], &y) < 0) {
        return NULL;
    }
    ax[idx] = x;
    ay[idx] = y;
    if (kind == KIND_LOCAL) {
        self->dirty[idx] = 1;
    }
    Py_RETURN_NONE;
}

/* set_slot_rot(index, kind, rot) -> None */
static PyObject *store_set_slot_rot(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 3) {
        PyErr_Format(PyExc_TypeError, "set_slot_rot expects 3 args, got %zd", nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double *ax, *ay, *arot, *asx, *asy;
    int kind = 0;
    if (resolve_kind_ptrs(
            self, args[1], &ax, &ay, &arot, &asx, &asy, &kind) < 0) {
        return NULL;
    }
    double rot;
    if (extract_double(args[2], &rot) < 0) {
        return NULL;
    }
    arot[idx] = rot;
    if (kind == KIND_LOCAL) {
        self->dirty[idx] = 1;
    }
    Py_RETURN_NONE;
}

/* set_slot_scale(index, kind, sx, sy) -> None */
static PyObject *store_set_slot_scale(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 4) {
        PyErr_Format(
            PyExc_TypeError,
            "set_slot_scale expects 4 args, got %zd",
            nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    double *ax, *ay, *arot, *asx, *asy;
    int kind = 0;
    if (resolve_kind_ptrs(
            self, args[1], &ax, &ay, &arot, &asx, &asy, &kind) < 0) {
        return NULL;
    }
    double sx, sy;
    if (extract_double(args[2], &sx) < 0 || extract_double(args[3], &sy) < 0) {
        return NULL;
    }
    asx[idx] = sx;
    asy[idx] = sy;
    if (kind == KIND_LOCAL) {
        self->dirty[idx] = 1;
    }
    Py_RETURN_NONE;
}

/* get_dirty(index) -> bool */
static PyObject *store_get_dirty(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 1) {
        PyErr_Format(PyExc_TypeError, "get_dirty expects 1 arg, got %zd", nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    return PyBool_FromLong(self->dirty[idx] != 0);
}

/* set_dirty(index, value) -> None */
static PyObject *store_set_dirty(
    NativeTransformStoreObject *self,
    PyObject *const *args,
    Py_ssize_t nargs)
{
    if (nargs != 2) {
        PyErr_Format(PyExc_TypeError, "set_dirty expects 2 args, got %zd", nargs);
        return NULL;
    }
    Py_ssize_t idx = 0;
    if (check_required_index(self, args[0], &idx) < 0) {
        return NULL;
    }
    int flag = PyObject_IsTrue(args[1]);
    if (flag < 0) {
        return NULL;
    }
    self->dirty[idx] = (uint8_t)flag;
    Py_RETURN_NONE;
}

static void *view_resolve_ptr(
    TransformArrayViewObject *v,
    int *out_dtype,
    Py_ssize_t *out_itemsize,
    const char **out_fmt)
{
    NativeTransformStoreObject *owner = (NativeTransformStoreObject *)v->owner;
    switch (v->field_id) {
    case VIEW_LOCAL_X:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->local_x;
    case VIEW_LOCAL_Y:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->local_y;
    case VIEW_LOCAL_ROT:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->local_rot;
    case VIEW_LOCAL_SX:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->local_sx;
    case VIEW_LOCAL_SY:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->local_sy;
    case VIEW_WORLD_X:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->world_x;
    case VIEW_WORLD_Y:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->world_y;
    case VIEW_WORLD_ROT:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->world_rot;
    case VIEW_WORLD_SX:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->world_sx;
    case VIEW_WORLD_SY:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->world_sy;
    case VIEW_PREV_WORLD_X:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->prev_world_x;
    case VIEW_PREV_WORLD_Y:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->prev_world_y;
    case VIEW_PREV_WORLD_ROT:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->prev_world_rot;
    case VIEW_PREV_WORLD_SX:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->prev_world_sx;
    case VIEW_PREV_WORLD_SY:
        *out_dtype = DTYPE_DOUBLE;
        *out_itemsize = (Py_ssize_t)sizeof(double);
        *out_fmt = "d";
        return owner->prev_world_sy;
    case VIEW_PARENT:
        *out_dtype = DTYPE_INT32;
        *out_itemsize = (Py_ssize_t)sizeof(int32_t);
        *out_fmt = "i";
        return owner->parent;
    case VIEW_FIRST_CHILD:
        *out_dtype = DTYPE_INT32;
        *out_itemsize = (Py_ssize_t)sizeof(int32_t);
        *out_fmt = "i";
        return owner->first_child;
    case VIEW_NEXT_SIBLING:
        *out_dtype = DTYPE_INT32;
        *out_itemsize = (Py_ssize_t)sizeof(int32_t);
        *out_fmt = "i";
        return owner->next_sibling;
    case VIEW_DIRTY:
        *out_dtype = DTYPE_UINT8;
        *out_itemsize = (Py_ssize_t)sizeof(uint8_t);
        *out_fmt = "B";
        return owner->dirty;
    case VIEW_FRESH:
        *out_dtype = DTYPE_UINT8;
        *out_itemsize = (Py_ssize_t)sizeof(uint8_t);
        *out_fmt = "B";
        return owner->fresh;
    default:
        return NULL;
    }
}

static PyObject *view_read_element(
    const void *ptr,
    int dtype,
    Py_ssize_t idx)
{
    switch (dtype) {
    case DTYPE_DOUBLE:
        return PyFloat_FromDouble(((const double *)ptr)[idx]);
    case DTYPE_INT32:
        return PyLong_FromLong(((const int32_t *)ptr)[idx]);
    case DTYPE_UINT8:
        return PyBool_FromLong(((const uint8_t *)ptr)[idx] != 0);
    default:
        Py_RETURN_NONE;
    }
}

static int view_traverse(TransformArrayViewObject *self, visitproc visit, void *arg)
{
    Py_VISIT(self->owner);
    return 0;
}

static int view_clear(TransformArrayViewObject *self)
{
    Py_CLEAR(self->owner);
    return 0;
}

static void view_dealloc(TransformArrayViewObject *self)
{
    PyObject_GC_UnTrack((PyObject *)self);
    Py_CLEAR(self->owner);
    Py_TYPE(self)->tp_free((PyObject *)self);
}

static Py_ssize_t view_length(TransformArrayViewObject *self)
{
    if (self->owner == NULL) {
        return 0;
    }
    return ((NativeTransformStoreObject *)self->owner)->capacity;
}

static PyObject *view_item(TransformArrayViewObject *self, Py_ssize_t idx)
{
    if (self->owner == NULL) {
        PyErr_SetString(PyExc_ValueError, "TransformStore view is closed");
        return NULL;
    }
    NativeTransformStoreObject *owner = (NativeTransformStoreObject *)self->owner;
    if (idx < 0 || idx >= owner->capacity) {
        PyErr_SetString(PyExc_IndexError, "TransformStore view index out of range");
        return NULL;
    }
    int dtype = 0;
    Py_ssize_t itemsize = 0;
    const char *fmt = NULL;
    void *ptr = view_resolve_ptr(self, &dtype, &itemsize, &fmt);
    if (ptr == NULL) {
        PyErr_SetString(PyExc_RuntimeError, "invalid TransformArrayView field");
        return NULL;
    }
    return view_read_element(ptr, dtype, idx);
}

static PyObject *view_subscript(TransformArrayViewObject *self, PyObject *key)
{
    if (self->owner == NULL) {
        PyErr_SetString(PyExc_ValueError, "TransformStore view is closed");
        return NULL;
    }
    NativeTransformStoreObject *owner = (NativeTransformStoreObject *)self->owner;
    Py_ssize_t cap = owner->capacity;

    if (PyIndex_Check(key)) {
        Py_ssize_t idx = PyNumber_AsSsize_t(key, PyExc_IndexError);
        if (idx == -1 && PyErr_Occurred()) {
            return NULL;
        }
        if (idx < 0) {
            idx += cap;
        }
        return view_item(self, idx);
    }

    if (PySlice_Check(key)) {
        Py_ssize_t start, stop, step, slicelength;
        if (PySlice_Unpack(key, &start, &stop, &step) < 0) {
            return NULL;
        }
        slicelength = PySlice_AdjustIndices(cap, &start, &stop, step);

        int dtype = 0;
        Py_ssize_t itemsize = 0;
        const char *fmt = NULL;
        void *ptr = view_resolve_ptr(self, &dtype, &itemsize, &fmt);
        if (ptr == NULL) {
            PyErr_SetString(PyExc_RuntimeError, "invalid TransformArrayView field");
            return NULL;
        }

        PyObject *result = PyList_New(slicelength);
        if (result == NULL) {
            return NULL;
        }
        Py_ssize_t cur = start;
        for (Py_ssize_t i = 0; i < slicelength; i++, cur += step) {
            PyObject *elem = view_read_element(ptr, dtype, cur);
            if (elem == NULL) {
                Py_DECREF(result);
                return NULL;
            }
            PyList_SET_ITEM(result, i, elem);
        }
        return result;
    }

    PyErr_Format(
        PyExc_TypeError,
        "TransformArrayView indices must be integers or slices, not %.200s",
        Py_TYPE(key)->tp_name);
    return NULL;
}

static int view_getbuffer(PyObject *exporter, Py_buffer *view, int flags)
{
    TransformArrayViewObject *self = (TransformArrayViewObject *)exporter;
    if (self->owner == NULL) {
        PyErr_SetString(PyExc_ValueError, "TransformStore view is closed");
        return -1;
    }
    if ((flags & PyBUF_WRITABLE) == PyBUF_WRITABLE) {
        PyErr_SetString(PyExc_BufferError, "TransformStore array view is read-only");
        return -1;
    }
    int dtype = 0;
    Py_ssize_t itemsize = 0;
    const char *fmt = NULL;
    void *ptr = view_resolve_ptr(self, &dtype, &itemsize, &fmt);
    if (ptr == NULL) {
        PyErr_SetString(PyExc_BufferError, "invalid TransformArrayView field");
        return -1;
    }

    NativeTransformStoreObject *owner = (NativeTransformStoreObject *)self->owner;
    Py_ssize_t cap = owner->capacity;
    self->buf_shape[0] = cap;
    self->buf_strides[0] = itemsize;

    if (PyBuffer_FillInfo(view, exporter, ptr, cap * itemsize, 1, flags) < 0) {
        return -1;
    }

    view->itemsize = itemsize;
    if ((flags & PyBUF_FORMAT) == PyBUF_FORMAT) {
        view->format = (char *)fmt;
    }
    if ((flags & PyBUF_ND) == PyBUF_ND) {
        view->ndim = 1;
        view->shape = self->buf_shape;
    }
    if ((flags & PyBUF_STRIDES) == PyBUF_STRIDES) {
        view->strides = self->buf_strides;
    }

    owner->buffer_exports += 1;
    return 0;
}

static void view_releasebuffer(PyObject *exporter, Py_buffer *view)
{
    TransformArrayViewObject *self = (TransformArrayViewObject *)exporter;
    (void)view;
    if (self->owner != NULL) {
        NativeTransformStoreObject *owner = (NativeTransformStoreObject *)self->owner;
        if (owner->buffer_exports > 0) {
            owner->buffer_exports -= 1;
        }
    }
}

static PySequenceMethods view_as_sequence = {
    .sq_length = (lenfunc)view_length,
    .sq_item = (ssizeargfunc)view_item,
};

static PyMappingMethods view_as_mapping = {
    .mp_length = (lenfunc)view_length,
    .mp_subscript = (binaryfunc)view_subscript,
};

static PyBufferProcs view_as_buffer = {
    .bf_getbuffer = view_getbuffer,
    .bf_releasebuffer = view_releasebuffer,
};

static PyTypeObject TransformArrayViewType = {
    .ob_base = PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "plyunit._native.transform.TransformArrayView",
    .tp_basicsize = sizeof(TransformArrayViewObject),
    .tp_itemsize = 0,
    .tp_dealloc = (destructor)view_dealloc,
    .tp_as_sequence = &view_as_sequence,
    .tp_as_mapping = &view_as_mapping,
    .tp_as_buffer = &view_as_buffer,
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC,
    .tp_doc = "Read-only sequence & buffer-protocol view over a TransformStore SoA column.",
    .tp_traverse = (traverseproc)view_traverse,
    .tp_clear = (inquiry)view_clear,
};

static PyObject *make_array_view(NativeTransformStoreObject *self, int field_id)
{
    TransformArrayViewObject *v = PyObject_GC_New(
        TransformArrayViewObject,
        &TransformArrayViewType);
    if (v == NULL) {
        return NULL;
    }
    Py_INCREF(self);
    v->owner = (PyObject *)self;
    v->field_id = field_id;
    v->buf_shape[0] = self->capacity;
    v->buf_strides[0] = 0;
    PyObject_GC_Track((PyObject *)v);
    return (PyObject *)v;
}

static PyObject *store_get_count(NativeTransformStoreObject *self, void *closure)
{
    (void)closure;
    return PyLong_FromSsize_t(self->count);
}

static PyObject *store_get_capacity(NativeTransformStoreObject *self, void *closure)
{
    (void)closure;
    return PyLong_FromSsize_t(self->capacity);
}

static PyObject *store_get_nodes(NativeTransformStoreObject *self, void *closure)
{
    (void)closure;
    if (self->nodes == NULL) {
        Py_RETURN_NONE;
    }
    return Py_NewRef(self->nodes);
}

static PyObject *store_get_view_prop(NativeTransformStoreObject *self, void *closure)
{
    int field_id = (int)(intptr_t)closure;
    return make_array_view(self, field_id);
}

static PyGetSetDef store_getset[] = {
    {"count", (getter)store_get_count, NULL, "Number of live bound slots.", NULL},
    {"capacity", (getter)store_get_capacity, NULL, "Allocated slot capacity.", NULL},
    {"nodes", (getter)store_get_nodes, NULL, "List of bound NodeUnit references.", NULL},
    {"local_x", (getter)store_get_view_prop, NULL, "View of local X.", (void *)(intptr_t)VIEW_LOCAL_X},
    {"local_y", (getter)store_get_view_prop, NULL, "View of local Y.", (void *)(intptr_t)VIEW_LOCAL_Y},
    {"local_rot", (getter)store_get_view_prop, NULL, "View of local rotation.", (void *)(intptr_t)VIEW_LOCAL_ROT},
    {"local_sx", (getter)store_get_view_prop, NULL, "View of local X scale.", (void *)(intptr_t)VIEW_LOCAL_SX},
    {"local_sy", (getter)store_get_view_prop, NULL, "View of local Y scale.", (void *)(intptr_t)VIEW_LOCAL_SY},
    {"world_x", (getter)store_get_view_prop, NULL, "View of world X.", (void *)(intptr_t)VIEW_WORLD_X},
    {"world_y", (getter)store_get_view_prop, NULL, "View of world Y.", (void *)(intptr_t)VIEW_WORLD_Y},
    {"world_rot", (getter)store_get_view_prop, NULL, "View of world rotation.", (void *)(intptr_t)VIEW_WORLD_ROT},
    {"world_sx", (getter)store_get_view_prop, NULL, "View of world X scale.", (void *)(intptr_t)VIEW_WORLD_SX},
    {"world_sy", (getter)store_get_view_prop, NULL, "View of world Y scale.", (void *)(intptr_t)VIEW_WORLD_SY},
    {"prev_world_x", (getter)store_get_view_prop, NULL, "View of previous world X.", (void *)(intptr_t)VIEW_PREV_WORLD_X},
    {"prev_world_y", (getter)store_get_view_prop, NULL, "View of previous world Y.", (void *)(intptr_t)VIEW_PREV_WORLD_Y},
    {"prev_world_rot", (getter)store_get_view_prop, NULL, "View of previous world rotation.", (void *)(intptr_t)VIEW_PREV_WORLD_ROT},
    {"prev_world_sx", (getter)store_get_view_prop, NULL, "View of previous world X scale.", (void *)(intptr_t)VIEW_PREV_WORLD_SX},
    {"prev_world_sy", (getter)store_get_view_prop, NULL, "View of previous world Y scale.", (void *)(intptr_t)VIEW_PREV_WORLD_SY},
    {"parent", (getter)store_get_view_prop, NULL, "View of parent indices.", (void *)(intptr_t)VIEW_PARENT},
    {"first_child", (getter)store_get_view_prop, NULL, "View of first child indices.", (void *)(intptr_t)VIEW_FIRST_CHILD},
    {"next_sibling", (getter)store_get_view_prop, NULL, "View of next sibling indices.", (void *)(intptr_t)VIEW_NEXT_SIBLING},
    {"dirty", (getter)store_get_view_prop, NULL, "View of dirty flags.", (void *)(intptr_t)VIEW_DIRTY},
    {"fresh", (getter)store_get_view_prop, NULL, "View of fresh flags.", (void *)(intptr_t)VIEW_FRESH},
    {NULL, NULL, NULL, NULL, NULL},
};

static PyMethodDef store_methods[] = {
    {"bind", (PyCFunction)(void (*)(void))store_bind, METH_FASTCALL,
     "Allocate a slot and bind node + TransformState."},
    {"unbind", (PyCFunction)(void (*)(void))store_unbind, METH_FASTCALL,
     "Swap-with-last unbind a node from the store."},
    {"reparent", (PyCFunction)(void (*)(void))store_reparent, METH_FASTCALL,
     "Reparent a bound node and maintain parent < child topology."},
    {"begin_suppress_topo", (PyCFunction)store_begin_suppress_topo, METH_NOARGS,
     "Temporarily disable topology maintenance during bulk teardown."},
    {"end_suppress_topo", (PyCFunction)store_end_suppress_topo, METH_NOARGS,
     "Re-enable topology maintenance."},
    {"write_local", (PyCFunction)(void (*)(void))store_write_local, METH_FASTCALL,
     "Write local transform fields for a slot and mark dirty."},
    {"mark_dirty_subtree", (PyCFunction)(void (*)(void))store_mark_dirty_subtree, METH_FASTCALL,
     "Mark a slot and all its descendants dirty."},
    {"apply_physics_state", (PyCFunction)(void (*)(void))store_apply_physics_state, METH_FASTCALL,
     "Write local, world, and previous_world from physics without dirty cascade."},
    {"reset_interpolation", (PyCFunction)(void (*)(void))store_reset_interpolation, METH_FASTCALL,
     "Align previous_world with world for a slot."},
    {"sync", (PyCFunction)store_sync, METH_NOARGS,
     "Linear topological dirty sync; returns list of recomputed slot indices."},
    {"lerp_world", (PyCFunction)(void (*)(void))store_lerp_world, METH_FASTCALL,
     "Interpolate previous_world and world at alpha for a slot."},
    {"get_slot_transform", (PyCFunction)(void (*)(void))store_get_slot_transform, METH_FASTCALL,
     "Read ((x, y), rot, (sx, sy)) for slot and kind."},
    {"get_slot_pos", (PyCFunction)(void (*)(void))store_get_slot_pos, METH_FASTCALL,
     "Read (x, y) for slot and kind."},
    {"get_slot_rot", (PyCFunction)(void (*)(void))store_get_slot_rot, METH_FASTCALL,
     "Read rotation for slot and kind."},
    {"get_slot_scale", (PyCFunction)(void (*)(void))store_get_slot_scale, METH_FASTCALL,
     "Read (sx, sy) for slot and kind."},
    {"set_slot_transform", (PyCFunction)(void (*)(void))store_set_slot_transform, METH_FASTCALL,
     "Write (x, y, rot, sx, sy) for slot and kind."},
    {"set_slot_pos", (PyCFunction)(void (*)(void))store_set_slot_pos, METH_FASTCALL,
     "Write (x, y) for slot and kind."},
    {"set_slot_rot", (PyCFunction)(void (*)(void))store_set_slot_rot, METH_FASTCALL,
     "Write rotation for slot and kind."},
    {"set_slot_scale", (PyCFunction)(void (*)(void))store_set_slot_scale, METH_FASTCALL,
     "Write (sx, sy) for slot and kind."},
    {"get_dirty", (PyCFunction)(void (*)(void))store_get_dirty, METH_FASTCALL,
     "Read dirty flag for slot."},
    {"set_dirty", (PyCFunction)(void (*)(void))store_set_dirty, METH_FASTCALL,
     "Write dirty flag for slot."},
    {NULL, NULL, 0, NULL},
};

static PyTypeObject NativeTransformStoreType = {
    .ob_base = PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "plyunit._native.transform.NativeTransformStore",
    .tp_basicsize = sizeof(NativeTransformStoreObject),
    .tp_itemsize = 0,
    .tp_dealloc = (destructor)store_dealloc,
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC,
    .tp_doc = "C SoA storage and sync engine for TransformStore.",
    .tp_traverse = (traverseproc)store_traverse,
    .tp_clear = (inquiry)store_clear,
    .tp_methods = store_methods,
    .tp_getset = store_getset,
    .tp_init = (initproc)store_init,
    .tp_new = store_new,
};

static PyObject *py_version(PyObject *self, PyObject *args)
{
    (void)self;
    (void)args;
    return PyUnicode_FromString("0.1.0");
}

static PyMethodDef module_methods[] = {
    {"version", py_version, METH_NOARGS, "Extension version string."},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef moduledef = {
    PyModuleDef_HEAD_INIT,
    "plyunit._native.transform",
    "plyunit TransformStore native C fast path",
    -1,
    module_methods,
    NULL,
    NULL,
    NULL,
    NULL,
};

PyObject *plyunit_create_transform_module(void)
{
    _Static_assert(sizeof(int) == sizeof(int32_t), "int must be 32-bit");

    if (init_interned_strings() < 0) {
        return NULL;
    }
    if (PyType_Ready(&NativeTransformStoreType) < 0) {
        return NULL;
    }
    if (PyType_Ready(&TransformArrayViewType) < 0) {
        return NULL;
    }

    PyObject *m = PyModule_Create(&moduledef);
    if (m == NULL) {
        return NULL;
    }

    Py_INCREF(&NativeTransformStoreType);
    if (PyModule_AddObject(
            m,
            "NativeTransformStore",
            (PyObject *)&NativeTransformStoreType) < 0) {
        Py_DECREF(&NativeTransformStoreType);
        Py_DECREF(m);
        return NULL;
    }

    Py_INCREF(&TransformArrayViewType);
    if (PyModule_AddObject(
            m,
            "TransformArrayView",
            (PyObject *)&TransformArrayViewType) < 0) {
        Py_DECREF(&TransformArrayViewType);
        Py_DECREF(m);
        return NULL;
    }

    return m;
}
