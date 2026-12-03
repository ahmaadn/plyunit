#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include "plyunit_native_internal.h"

static PyObject *py_native_version(PyObject *self, PyObject *args)
{
    (void)self;
    (void)args;
    return PyUnicode_FromString("0.3.0");
}

static int add_submodule(
    PyObject *parent,
    const char *attr_name,
    PyObject *(*creator)(void))
{
    PyObject *sub = creator();
    if (sub == NULL) {
        return -1;
    }
    int rc = PyModule_AddObjectRef(parent, attr_name, sub);
    Py_DECREF(sub);
    return rc;
}

static PyMethodDef native_methods[] = {
    {"version", py_native_version, METH_NOARGS, "Unified native extension version string."},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef native_moduledef = {
    PyModuleDef_HEAD_INIT,
    "plyunit._native",
    "plyunit unified native C extension",
    -1,
    native_methods,
    NULL,
    NULL,
    NULL,
    NULL,
};

PyMODINIT_FUNC PyInit__native(void)
{
    PyObject *m = PyModule_Create(&native_moduledef);
    if (m == NULL) {
        return NULL;
    }

    if (add_submodule(m, "batch", plyunit_create_batch_module) < 0 ||
        add_submodule(m, "fb", plyunit_create_fb_module) < 0 ||
        add_submodule(m, "particle", plyunit_create_particle_module) < 0 ||
        add_submodule(m, "transform", plyunit_create_transform_module) < 0) {
        Py_DECREF(m);
        return NULL;
    }

    return m;
}
