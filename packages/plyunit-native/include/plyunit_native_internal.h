#ifndef PLYUNIT_NATIVE_INTERNAL_H
#define PLYUNIT_NATIVE_INTERNAL_H

#ifndef PY_SSIZE_T_CLEAN
#define PY_SSIZE_T_CLEAN
#endif
#include <Python.h>

PyObject *plyunit_create_batch_module(void);
PyObject *plyunit_create_fb_module(void);
PyObject *plyunit_create_particle_module(void);
PyObject *plyunit_create_transform_module(void);

#endif
