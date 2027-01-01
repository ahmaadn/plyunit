//! `plyunit._native.imgui` — native OpenGL 3.3 renderer for Dear ImGui.
//!
//! Self-contained native renderer with no external GL/windowing crates. GL entry
//! points are passed in as integer addresses from Python (`rlGetProcAddress`)
//! and cast to `extern "system" fn` pointers.

use std::ffi::CString;
use std::mem::offset_of;
use std::os::raw::{c_char, c_float, c_int, c_uchar, c_uint, c_void};
use std::ptr;

use pyo3::exceptions::{PyKeyError, PyRuntimeError, PyTypeError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

// OpenGL 3.3 constants
const GL_FALSE: c_uchar = 0;
const GL_TRUE: c_uchar = 1;
const GL_ONE: c_int = 1;
const GL_TRIANGLES: c_uint = 0x0004;
const GL_SRC_ALPHA: c_uint = 0x0302;
const GL_ONE_MINUS_SRC_ALPHA: c_uint = 0x0303;
const GL_FRONT_AND_BACK: c_uint = 0x0408;
const GL_CULL_FACE: c_uint = 0x0B44;
const GL_DEPTH_TEST: c_uint = 0x0B71;
const GL_VIEWPORT: c_uint = 0x0BA2;
const GL_BLEND: c_uint = 0x0BE2;
const GL_BLEND_DST_RGB: c_uint = 0x80C8;
const GL_BLEND_SRC_RGB: c_uint = 0x80C9;
const GL_BLEND_DST_ALPHA: c_uint = 0x80CA;
const GL_BLEND_SRC_ALPHA: c_uint = 0x80CB;
const GL_BLEND_EQUATION_RGB: c_uint = 0x8009;
const GL_BLEND_EQUATION_ALPHA: c_uint = 0x883D;
const GL_SCISSOR_BOX: c_uint = 0x0C10;
const GL_SCISSOR_TEST: c_uint = 0x0C11;
const GL_UNPACK_ROW_LENGTH: c_uint = 0x0CF2;
const GL_UNPACK_ALIGNMENT: c_uint = 0x0CF5;
const GL_MAX_TEXTURE_SIZE: c_uint = 0x0D33;
const GL_TEXTURE_2D: c_uint = 0x0DE1;
const GL_POLYGON_MODE: c_uint = 0x0B40;
const GL_FILL: c_uint = 0x1B02;
const GL_UNSIGNED_BYTE: c_uint = 0x1401;
const GL_UNSIGNED_SHORT: c_uint = 0x1403;
const GL_UNSIGNED_INT: c_uint = 0x1405;
const GL_FLOAT: c_uint = 0x1406;
const GL_RED: c_uint = 0x1903;
const GL_RGBA: c_uint = 0x1908;
const GL_TEXTURE_MAG_FILTER: c_uint = 0x2800;
const GL_TEXTURE_MIN_FILTER: c_uint = 0x2801;
const GL_TEXTURE_WRAP_S: c_uint = 0x2802;
const GL_TEXTURE_WRAP_T: c_uint = 0x2803;
const GL_LINEAR: c_int = 0x2601;
const GL_CLAMP_TO_EDGE: c_int = 0x812F;
const GL_TEXTURE_SWIZZLE_RGBA: c_uint = 0x8E46;
const GL_TEXTURE0: c_uint = 0x84C0;
const GL_ACTIVE_TEXTURE: c_uint = 0x84E0;
const GL_TEXTURE_BINDING_2D: c_uint = 0x8069;
const GL_FUNC_ADD: c_uint = 0x8006;
const GL_ARRAY_BUFFER: c_uint = 0x8892;
const GL_ELEMENT_ARRAY_BUFFER: c_uint = 0x8893;
const GL_ARRAY_BUFFER_BINDING: c_uint = 0x8894;
const GL_ELEMENT_ARRAY_BUFFER_BINDING: c_uint = 0x8895;
const GL_STREAM_DRAW: c_uint = 0x88E0;
const GL_VERTEX_ARRAY_BINDING: c_uint = 0x85B5;
const GL_CURRENT_PROGRAM: c_uint = 0x8B8D;
const GL_FRAGMENT_SHADER: c_uint = 0x8B30;
const GL_VERTEX_SHADER: c_uint = 0x8B31;
const GL_COMPILE_STATUS: c_uint = 0x8B81;
const GL_LINK_STATUS: c_uint = 0x8B82;
const GL_INFO_LOG_LENGTH: c_uint = 0x8B84;

// Dear ImGui enum values (imgui_bundle 1.93.x)
const IM_TEX_FORMAT_RGBA32: i32 = 0;
const IM_TEX_FORMAT_ALPHA8: i32 = 1;
const IM_TEX_STATUS_OK: i32 = 0;
const IM_TEX_STATUS_DESTROYED: i32 = 1;
const IM_TEX_STATUS_WANT_CREATE: i32 = 2;
const IM_TEX_STATUS_WANT_UPDATES: i32 = 3;
const IM_TEX_STATUS_WANT_DESTROY: i32 = 4;

const VERTEX_SHADER_SRC: &str = "#version 330\n\
uniform mat4 ProjMtx;\n\
in vec2 Position;\n\
in vec2 UV;\n\
in vec4 Color;\n\
out vec2 Frag_UV;\n\
out vec4 Frag_Color;\n\
void main() {\n\
    Frag_UV = UV;\n\
    Frag_Color = Color;\n\
    gl_Position = ProjMtx * vec4(Position.xy, 0.0, 1.0);\n\
}\n";

const FRAGMENT_SHADER_SRC: &str = "#version 330\n\
uniform sampler2D Texture;\n\
in vec2 Frag_UV;\n\
in vec4 Frag_Color;\n\
out vec4 Out_Color;\n\
void main() {\n\
    Out_Color = Frag_Color * texture(Texture, Frag_UV.st);\n\
}\n";

const SWIZZLE_ALPHA: [c_int; 4] = [GL_ONE, GL_ONE, GL_ONE, GL_RED as c_int];

/// Verified 64-bit struct layout of `imgui_bundle`'s `ImTextureData` (1.93.x).
///
/// `imgui_bundle` mis-binds `ImTextureData.pixels` as a single `uchar` (first
/// byte) and `get_pixels_array()` hard-requires NumPy via `nanobind::ndarray`.
#[repr(C)]
struct RawImTextureData {
    unique_id: i32,
    status: i32,
    backend_user_data: *mut c_void,
    queue_user_data: *mut c_void,
    tex_id: u32,
    format: i32,
    width: i32,
    height: i32,
    bytes_per_pixel: i32,
    _pad: i32,
    pixels: *const u8,
}

#[cfg(target_pointer_width = "64")]
const _: () = {
    assert!(offset_of!(RawImTextureData, unique_id) == 0);
    assert!(offset_of!(RawImTextureData, status) == 4);
    assert!(offset_of!(RawImTextureData, backend_user_data) == 8);
    assert!(offset_of!(RawImTextureData, queue_user_data) == 16);
    assert!(offset_of!(RawImTextureData, tex_id) == 24);
    assert!(offset_of!(RawImTextureData, format) == 28);
    assert!(offset_of!(RawImTextureData, width) == 32);
    assert!(offset_of!(RawImTextureData, height) == 36);
    assert!(offset_of!(RawImTextureData, bytes_per_pixel) == 40);
    assert!(offset_of!(RawImTextureData, pixels) == 48);
};

#[derive(Clone, Copy)]
struct Gl3Dispatch {
    gl_enable: unsafe extern "system" fn(c_uint),
    gl_disable: unsafe extern "system" fn(c_uint),
    gl_is_enabled: unsafe extern "system" fn(c_uint) -> c_uchar,
    gl_get_integerv: unsafe extern "system" fn(c_uint, *mut c_int),
    gl_viewport: unsafe extern "system" fn(c_int, c_int, c_int, c_int),
    gl_scissor: unsafe extern "system" fn(c_int, c_int, c_int, c_int),
    gl_blend_equation: unsafe extern "system" fn(c_uint),
    gl_blend_equation_separate: unsafe extern "system" fn(c_uint, c_uint),
    gl_blend_func_separate: unsafe extern "system" fn(c_uint, c_uint, c_uint, c_uint),
    gl_polygon_mode: unsafe extern "system" fn(c_uint, c_uint),
    gl_active_texture: unsafe extern "system" fn(c_uint),
    gl_bind_texture: unsafe extern "system" fn(c_uint, c_uint),
    gl_gen_textures: unsafe extern "system" fn(c_int, *mut c_uint),
    gl_delete_textures: unsafe extern "system" fn(c_int, *const c_uint),
    gl_tex_parameteri: unsafe extern "system" fn(c_uint, c_uint, c_int),
    gl_tex_parameteriv: unsafe extern "system" fn(c_uint, c_uint, *const c_int),
    gl_pixel_storei: unsafe extern "system" fn(c_uint, c_int),
    gl_tex_image_2d: unsafe extern "system" fn(
        c_uint,
        c_int,
        c_int,
        c_int,
        c_int,
        c_int,
        c_uint,
        c_uint,
        *const c_void,
    ),
    gl_tex_sub_image_2d: unsafe extern "system" fn(
        c_uint,
        c_int,
        c_int,
        c_int,
        c_int,
        c_int,
        c_uint,
        c_uint,
        *const c_void,
    ),
    gl_create_shader: unsafe extern "system" fn(c_uint) -> c_uint,
    gl_delete_shader: unsafe extern "system" fn(c_uint),
    gl_shader_source:
        unsafe extern "system" fn(c_uint, c_int, *const *const c_char, *const c_int),
    gl_compile_shader: unsafe extern "system" fn(c_uint),
    gl_get_shaderiv: unsafe extern "system" fn(c_uint, c_uint, *mut c_int),
    gl_get_shader_info_log: unsafe extern "system" fn(c_uint, c_int, *mut c_int, *mut c_char),
    gl_create_program: unsafe extern "system" fn() -> c_uint,
    gl_delete_program: unsafe extern "system" fn(c_uint),
    gl_attach_shader: unsafe extern "system" fn(c_uint, c_uint),
    gl_link_program: unsafe extern "system" fn(c_uint),
    gl_get_programiv: unsafe extern "system" fn(c_uint, c_uint, *mut c_int),
    gl_get_program_info_log: unsafe extern "system" fn(c_uint, c_int, *mut c_int, *mut c_char),
    gl_use_program: unsafe extern "system" fn(c_uint),
    gl_get_uniform_location: unsafe extern "system" fn(c_uint, *const c_char) -> c_int,
    gl_get_attrib_location: unsafe extern "system" fn(c_uint, *const c_char) -> c_int,
    gl_uniform1i: unsafe extern "system" fn(c_int, c_int),
    gl_uniform_matrix4fv: unsafe extern "system" fn(c_int, c_int, c_uchar, *const c_float),
    gl_gen_buffers: unsafe extern "system" fn(c_int, *mut c_uint),
    gl_delete_buffers: unsafe extern "system" fn(c_int, *const c_uint),
    gl_bind_buffer: unsafe extern "system" fn(c_uint, c_uint),
    gl_buffer_data: unsafe extern "system" fn(c_uint, isize, *const c_void, c_uint),
    gl_gen_vertex_arrays: unsafe extern "system" fn(c_int, *mut c_uint),
    gl_delete_vertex_arrays: unsafe extern "system" fn(c_int, *const c_uint),
    gl_bind_vertex_array: unsafe extern "system" fn(c_uint),
    gl_enable_vertex_attrib_array: unsafe extern "system" fn(c_uint),
    gl_vertex_attrib_pointer:
        unsafe extern "system" fn(c_uint, c_int, c_uint, c_uchar, c_int, *const c_void),
    gl_draw_elements: unsafe extern "system" fn(c_uint, c_int, c_uint, *const c_void),
}

fn load_fn_addr(dict: &Bound<'_, PyDict>, name: &str) -> PyResult<usize> {
    let Some(val) = dict.get_item(name)? else {
        return Err(PyKeyError::new_err(format!(
            "Missing GL function pointer '{name}'"
        )));
    };
    let addr = val
        .extract::<usize>()
        .map_err(|_| PyTypeError::new_err(format!("GL function '{name}' must be int address")))?;
    if addr == 0 {
        return Err(PyRuntimeError::new_err(format!(
            "GL function pointer '{name}' is NULL"
        )));
    }
    Ok(addr)
}

macro_rules! fn_from_dict {
    ($dict:expr, $name:literal, $ty:ty) => {{
        let addr = load_fn_addr($dict, $name)?;
        // SAFETY: Caller supplies validated function pointer addresses from
        // `rlGetProcAddress` matching the declared OpenGL 3.3 C ABI signatures.
        unsafe { std::mem::transmute::<usize, $ty>(addr) }
    }};
}

impl Gl3Dispatch {
    fn from_py_dict(dict: &Bound<'_, PyDict>) -> PyResult<Self> {
        Ok(Self {
            gl_enable: fn_from_dict!(dict, "glEnable", unsafe extern "system" fn(c_uint)),
            gl_disable: fn_from_dict!(dict, "glDisable", unsafe extern "system" fn(c_uint)),
            gl_is_enabled: fn_from_dict!(
                dict,
                "glIsEnabled",
                unsafe extern "system" fn(c_uint) -> c_uchar
            ),
            gl_get_integerv: fn_from_dict!(
                dict,
                "glGetIntegerv",
                unsafe extern "system" fn(c_uint, *mut c_int)
            ),
            gl_viewport: fn_from_dict!(
                dict,
                "glViewport",
                unsafe extern "system" fn(c_int, c_int, c_int, c_int)
            ),
            gl_scissor: fn_from_dict!(
                dict,
                "glScissor",
                unsafe extern "system" fn(c_int, c_int, c_int, c_int)
            ),
            gl_blend_equation: fn_from_dict!(
                dict,
                "glBlendEquation",
                unsafe extern "system" fn(c_uint)
            ),
            gl_blend_equation_separate: fn_from_dict!(
                dict,
                "glBlendEquationSeparate",
                unsafe extern "system" fn(c_uint, c_uint)
            ),
            gl_blend_func_separate: fn_from_dict!(
                dict,
                "glBlendFuncSeparate",
                unsafe extern "system" fn(c_uint, c_uint, c_uint, c_uint)
            ),
            gl_polygon_mode: fn_from_dict!(
                dict,
                "glPolygonMode",
                unsafe extern "system" fn(c_uint, c_uint)
            ),
            gl_active_texture: fn_from_dict!(
                dict,
                "glActiveTexture",
                unsafe extern "system" fn(c_uint)
            ),
            gl_bind_texture: fn_from_dict!(
                dict,
                "glBindTexture",
                unsafe extern "system" fn(c_uint, c_uint)
            ),
            gl_gen_textures: fn_from_dict!(
                dict,
                "glGenTextures",
                unsafe extern "system" fn(c_int, *mut c_uint)
            ),
            gl_delete_textures: fn_from_dict!(
                dict,
                "glDeleteTextures",
                unsafe extern "system" fn(c_int, *const c_uint)
            ),
            gl_tex_parameteri: fn_from_dict!(
                dict,
                "glTexParameteri",
                unsafe extern "system" fn(c_uint, c_uint, c_int)
            ),
            gl_tex_parameteriv: fn_from_dict!(
                dict,
                "glTexParameteriv",
                unsafe extern "system" fn(c_uint, c_uint, *const c_int)
            ),
            gl_pixel_storei: fn_from_dict!(
                dict,
                "glPixelStorei",
                unsafe extern "system" fn(c_uint, c_int)
            ),
            gl_tex_image_2d: fn_from_dict!(
                dict,
                "glTexImage2D",
                unsafe extern "system" fn(
                    c_uint,
                    c_int,
                    c_int,
                    c_int,
                    c_int,
                    c_int,
                    c_uint,
                    c_uint,
                    *const c_void,
                )
            ),
            gl_tex_sub_image_2d: fn_from_dict!(
                dict,
                "glTexSubImage2D",
                unsafe extern "system" fn(
                    c_uint,
                    c_int,
                    c_int,
                    c_int,
                    c_int,
                    c_int,
                    c_uint,
                    c_uint,
                    *const c_void,
                )
            ),
            gl_create_shader: fn_from_dict!(
                dict,
                "glCreateShader",
                unsafe extern "system" fn(c_uint) -> c_uint
            ),
            gl_delete_shader: fn_from_dict!(
                dict,
                "glDeleteShader",
                unsafe extern "system" fn(c_uint)
            ),
            gl_shader_source: fn_from_dict!(
                dict,
                "glShaderSource",
                unsafe extern "system" fn(c_uint, c_int, *const *const c_char, *const c_int)
            ),
            gl_compile_shader: fn_from_dict!(
                dict,
                "glCompileShader",
                unsafe extern "system" fn(c_uint)
            ),
            gl_get_shaderiv: fn_from_dict!(
                dict,
                "glGetShaderiv",
                unsafe extern "system" fn(c_uint, c_uint, *mut c_int)
            ),
            gl_get_shader_info_log: fn_from_dict!(
                dict,
                "glGetShaderInfoLog",
                unsafe extern "system" fn(c_uint, c_int, *mut c_int, *mut c_char)
            ),
            gl_create_program: fn_from_dict!(
                dict,
                "glCreateProgram",
                unsafe extern "system" fn() -> c_uint
            ),
            gl_delete_program: fn_from_dict!(
                dict,
                "glDeleteProgram",
                unsafe extern "system" fn(c_uint)
            ),
            gl_attach_shader: fn_from_dict!(
                dict,
                "glAttachShader",
                unsafe extern "system" fn(c_uint, c_uint)
            ),
            gl_link_program: fn_from_dict!(
                dict,
                "glLinkProgram",
                unsafe extern "system" fn(c_uint)
            ),
            gl_get_programiv: fn_from_dict!(
                dict,
                "glGetProgramiv",
                unsafe extern "system" fn(c_uint, c_uint, *mut c_int)
            ),
            gl_get_program_info_log: fn_from_dict!(
                dict,
                "glGetProgramInfoLog",
                unsafe extern "system" fn(c_uint, c_int, *mut c_int, *mut c_char)
            ),
            gl_use_program: fn_from_dict!(
                dict,
                "glUseProgram",
                unsafe extern "system" fn(c_uint)
            ),
            gl_get_uniform_location: fn_from_dict!(
                dict,
                "glGetUniformLocation",
                unsafe extern "system" fn(c_uint, *const c_char) -> c_int
            ),
            gl_get_attrib_location: fn_from_dict!(
                dict,
                "glGetAttribLocation",
                unsafe extern "system" fn(c_uint, *const c_char) -> c_int
            ),
            gl_uniform1i: fn_from_dict!(
                dict,
                "glUniform1i",
                unsafe extern "system" fn(c_int, c_int)
            ),
            gl_uniform_matrix4fv: fn_from_dict!(
                dict,
                "glUniformMatrix4fv",
                unsafe extern "system" fn(c_int, c_int, c_uchar, *const c_float)
            ),
            gl_gen_buffers: fn_from_dict!(
                dict,
                "glGenBuffers",
                unsafe extern "system" fn(c_int, *mut c_uint)
            ),
            gl_delete_buffers: fn_from_dict!(
                dict,
                "glDeleteBuffers",
                unsafe extern "system" fn(c_int, *const c_uint)
            ),
            gl_bind_buffer: fn_from_dict!(
                dict,
                "glBindBuffer",
                unsafe extern "system" fn(c_uint, c_uint)
            ),
            gl_buffer_data: fn_from_dict!(
                dict,
                "glBufferData",
                unsafe extern "system" fn(c_uint, isize, *const c_void, c_uint)
            ),
            gl_gen_vertex_arrays: fn_from_dict!(
                dict,
                "glGenVertexArrays",
                unsafe extern "system" fn(c_int, *mut c_uint)
            ),
            gl_delete_vertex_arrays: fn_from_dict!(
                dict,
                "glDeleteVertexArrays",
                unsafe extern "system" fn(c_int, *const c_uint)
            ),
            gl_bind_vertex_array: fn_from_dict!(
                dict,
                "glBindVertexArray",
                unsafe extern "system" fn(c_uint)
            ),
            gl_enable_vertex_attrib_array: fn_from_dict!(
                dict,
                "glEnableVertexAttribArray",
                unsafe extern "system" fn(c_uint)
            ),
            gl_vertex_attrib_pointer: fn_from_dict!(
                dict,
                "glVertexAttribPointer",
                unsafe extern "system" fn(c_uint, c_int, c_uint, c_uchar, c_int, *const c_void)
            ),
            gl_draw_elements: fn_from_dict!(
                dict,
                "glDrawElements",
                unsafe extern "system" fn(c_uint, c_int, c_uint, *const c_void)
            ),
        })
    }

    #[inline]
    unsafe fn get_int(&self, pname: c_uint) -> c_int {
        let mut val: c_int = 0;
        unsafe { (self.gl_get_integerv)(pname, &mut val) };
        val
    }

    #[inline]
    unsafe fn get_int2(&self, pname: c_uint) -> [c_int; 2] {
        let mut val: [c_int; 2] = [0; 2];
        unsafe { (self.gl_get_integerv)(pname, val.as_mut_ptr()) };
        val
    }

    #[inline]
    unsafe fn get_int4(&self, pname: c_uint) -> [c_int; 4] {
        let mut val: [c_int; 4] = [0; 4];
        unsafe { (self.gl_get_integerv)(pname, val.as_mut_ptr()) };
        val
    }

    #[inline]
    unsafe fn is_enabled(&self, cap: c_uint) -> bool {
        unsafe { (self.gl_is_enabled)(cap) != 0 }
    }
}

/// RAII guard restoring OpenGL texture + unpack state even on early error.
struct TexStateGuard<'a> {
    gl: &'a Gl3Dispatch,
    last_texture: c_uint,
    last_row_length: c_int,
    last_alignment: c_int,
}

impl<'a> TexStateGuard<'a> {
    unsafe fn capture(gl: &'a Gl3Dispatch) -> Self {
        Self {
            gl,
            last_texture: unsafe { gl.get_int(GL_TEXTURE_BINDING_2D) as c_uint },
            last_row_length: unsafe { gl.get_int(GL_UNPACK_ROW_LENGTH) },
            last_alignment: unsafe { gl.get_int(GL_UNPACK_ALIGNMENT) },
        }
    }
}

impl Drop for TexStateGuard<'_> {
    fn drop(&mut self) {
        unsafe {
            (self.gl.gl_pixel_storei)(GL_UNPACK_ROW_LENGTH, self.last_row_length);
            (self.gl.gl_pixel_storei)(GL_UNPACK_ALIGNMENT, self.last_alignment);
            (self.gl.gl_bind_texture)(GL_TEXTURE_2D, self.last_texture);
        }
    }
}

/// RAII guard backing up and restoring full OpenGL 3.3 render state.
struct GlStateGuard<'a> {
    gl: &'a Gl3Dispatch,
    last_active_texture: c_uint,
    last_program: c_uint,
    last_texture: c_uint,
    last_array_buffer: c_uint,
    last_element_array_buffer: c_uint,
    last_vertex_array: c_uint,
    last_polygon_mode: c_uint,
    last_viewport: [c_int; 4],
    last_scissor_box: [c_int; 4],
    last_blend_src_rgb: c_uint,
    last_blend_dst_rgb: c_uint,
    last_blend_src_alpha: c_uint,
    last_blend_dst_alpha: c_uint,
    last_blend_eq_rgb: c_uint,
    last_blend_eq_alpha: c_uint,
    last_enable_blend: bool,
    last_enable_cull_face: bool,
    last_enable_depth_test: bool,
    last_enable_scissor_test: bool,
}

impl<'a> GlStateGuard<'a> {
    unsafe fn capture(gl: &'a Gl3Dispatch) -> Self {
        let last_active_texture = unsafe { gl.get_int(GL_ACTIVE_TEXTURE) as c_uint };
        unsafe { (gl.gl_active_texture)(GL_TEXTURE0) };
        Self {
            gl,
            last_active_texture,
            last_program: unsafe { gl.get_int(GL_CURRENT_PROGRAM) as c_uint },
            last_texture: unsafe { gl.get_int(GL_TEXTURE_BINDING_2D) as c_uint },
            last_array_buffer: unsafe { gl.get_int(GL_ARRAY_BUFFER_BINDING) as c_uint },
            last_element_array_buffer: unsafe {
                gl.get_int(GL_ELEMENT_ARRAY_BUFFER_BINDING) as c_uint
            },
            last_vertex_array: unsafe { gl.get_int(GL_VERTEX_ARRAY_BINDING) as c_uint },
            last_polygon_mode: unsafe { gl.get_int2(GL_POLYGON_MODE)[0] as c_uint },
            last_viewport: unsafe { gl.get_int4(GL_VIEWPORT) },
            last_scissor_box: unsafe { gl.get_int4(GL_SCISSOR_BOX) },
            last_blend_src_rgb: unsafe { gl.get_int(GL_BLEND_SRC_RGB) as c_uint },
            last_blend_dst_rgb: unsafe { gl.get_int(GL_BLEND_DST_RGB) as c_uint },
            last_blend_src_alpha: unsafe { gl.get_int(GL_BLEND_SRC_ALPHA) as c_uint },
            last_blend_dst_alpha: unsafe { gl.get_int(GL_BLEND_DST_ALPHA) as c_uint },
            last_blend_eq_rgb: unsafe { gl.get_int(GL_BLEND_EQUATION_RGB) as c_uint },
            last_blend_eq_alpha: unsafe { gl.get_int(GL_BLEND_EQUATION_ALPHA) as c_uint },
            last_enable_blend: unsafe { gl.is_enabled(GL_BLEND) },
            last_enable_cull_face: unsafe { gl.is_enabled(GL_CULL_FACE) },
            last_enable_depth_test: unsafe { gl.is_enabled(GL_DEPTH_TEST) },
            last_enable_scissor_test: unsafe { gl.is_enabled(GL_SCISSOR_TEST) },
        }
    }
}

impl Drop for GlStateGuard<'_> {
    fn drop(&mut self) {
        let gl = self.gl;
        unsafe {
            (gl.gl_use_program)(self.last_program);
            (gl.gl_bind_texture)(GL_TEXTURE_2D, self.last_texture);
            (gl.gl_active_texture)(self.last_active_texture);
            (gl.gl_bind_vertex_array)(self.last_vertex_array);
            (gl.gl_bind_buffer)(GL_ARRAY_BUFFER, self.last_array_buffer);
            (gl.gl_bind_buffer)(GL_ELEMENT_ARRAY_BUFFER, self.last_element_array_buffer);
            (gl.gl_blend_equation_separate)(self.last_blend_eq_rgb, self.last_blend_eq_alpha);
            (gl.gl_blend_func_separate)(
                self.last_blend_src_rgb,
                self.last_blend_dst_rgb,
                self.last_blend_src_alpha,
                self.last_blend_dst_alpha,
            );
            if self.last_enable_blend {
                (gl.gl_enable)(GL_BLEND);
            } else {
                (gl.gl_disable)(GL_BLEND);
            }
            if self.last_enable_cull_face {
                (gl.gl_enable)(GL_CULL_FACE);
            } else {
                (gl.gl_disable)(GL_CULL_FACE);
            }
            if self.last_enable_depth_test {
                (gl.gl_enable)(GL_DEPTH_TEST);
            } else {
                (gl.gl_disable)(GL_DEPTH_TEST);
            }
            if self.last_enable_scissor_test {
                (gl.gl_enable)(GL_SCISSOR_TEST);
            } else {
                (gl.gl_disable)(GL_SCISSOR_TEST);
            }
            (gl.gl_polygon_mode)(GL_FRONT_AND_BACK, self.last_polygon_mode);
            (gl.gl_viewport)(
                self.last_viewport[0],
                self.last_viewport[1],
                self.last_viewport[2],
                self.last_viewport[3],
            );
            (gl.gl_scissor)(
                self.last_scissor_box[0],
                self.last_scissor_box[1],
                self.last_scissor_box[2],
                self.last_scissor_box[3],
            );
        }
    }
}

fn texture_gl_params(tex_format: i32) -> PyResult<(c_int, c_uint, c_int)> {
    match tex_format {
        IM_TEX_FORMAT_RGBA32 => Ok((GL_RGBA as c_int, GL_RGBA, 4)),
        IM_TEX_FORMAT_ALPHA8 => Ok((GL_RED as c_int, GL_RED, 1)),
        _ => Err(PyRuntimeError::new_err(format!(
            "Unsupported ImGui texture format: {tex_format}"
        ))),
    }
}

/// Validate `RawImTextureData` fields at `*(vec_addr + index * 8)` against
/// Python `ImTextureData` attributes and return the verified `Pixels` pointer.
#[pyfunction]
pub fn validate_texture_pixels_ptr(
    vec_addr: usize,
    index: usize,
    unique_id: i32,
    status: i32,
    tex_id: u32,
    format: i32,
    width: i32,
    height: i32,
    bytes_per_pixel: i32,
    first_byte: u8,
) -> PyResult<usize> {
    if !cfg!(target_pointer_width = "64") {
        return Err(PyRuntimeError::new_err(
            "NativeImGuiGL3 requires a 64-bit runtime to read ImTextureData.Pixels without NumPy.",
        ));
    }
    if vec_addr == 0 {
        return Err(PyRuntimeError::new_err(
            "ImGui textures vector returned NULL data_address().",
        ));
    }

    // SAFETY: Caller passes `imgui.get_platform_io().textures.data_address()`
    // and an in-bounds `index` while the vector is alive.
    let tex_ptr = unsafe { *(vec_addr as *const *const RawImTextureData).add(index) };
    if tex_ptr.is_null() {
        return Err(PyRuntimeError::new_err(format!(
            "ImGui texture entry #{index} pointer is NULL."
        )));
    }

    // SAFETY: `tex_ptr` points to a live `ImTextureData` instance whose
    // 64-bit layout is asserted at compile time above and validated field-by-field.
    let raw = unsafe { &*tex_ptr };
    let checks: [(&str, i64, i64); 7] = [
        ("unique_id", i64::from(raw.unique_id), i64::from(unique_id)),
        ("status", i64::from(raw.status), i64::from(status)),
        ("tex_id", i64::from(raw.tex_id), i64::from(tex_id)),
        ("format", i64::from(raw.format), i64::from(format)),
        ("width", i64::from(raw.width), i64::from(width)),
        ("height", i64::from(raw.height), i64::from(height)),
        (
            "bytes_per_pixel",
            i64::from(raw.bytes_per_pixel),
            i64::from(bytes_per_pixel),
        ),
    ];
    for (field, actual, expected) in checks {
        if actual != expected {
            return Err(PyRuntimeError::new_err(format!(
                "ImTextureData ABI mismatch detected while reading pixels pointer \
                 (field '{field}': got {actual}, expected {expected}). \
                 Verify the installed imgui-bundle version."
            )));
        }
    }

    if raw.pixels.is_null() {
        return Err(PyRuntimeError::new_err(format!(
            "ImTextureData #{unique_id} has NULL Pixels pointer during upload."
        )));
    }
    let actual_first = unsafe { *raw.pixels };
    if actual_first != first_byte {
        return Err(PyRuntimeError::new_err(format!(
            "ImTextureData ABI mismatch detected while verifying first pixel byte \
             (got {actual_first}, expected {first_byte})."
        )));
    }
    Ok(raw.pixels as usize)
}

unsafe fn read_info_log(
    handle: c_uint,
    get_iv: unsafe extern "system" fn(c_uint, c_uint, *mut c_int),
    get_log: unsafe extern "system" fn(c_uint, c_int, *mut c_int, *mut c_char),
) -> String {
    let mut length: c_int = 0;
    unsafe { get_iv(handle, GL_INFO_LOG_LENGTH, &mut length) };
    if length <= 1 {
        return "<empty info log>".to_owned();
    }
    let mut buf = vec![0u8; length as usize];
    let mut written: c_int = 0;
    unsafe { get_log(handle, length, &mut written, buf.as_mut_ptr().cast::<c_char>()) };
    let end = if written > 0 && (written as usize) <= buf.len() {
        written as usize
    } else {
        buf.iter().position(|&b| b == 0).unwrap_or(buf.len())
    };
    String::from_utf8_lossy(&buf[..end]).trim().to_owned()
}

unsafe fn compile_shader(
    gl: &Gl3Dispatch,
    shader_type: c_uint,
    source: &str,
    stage: &str,
) -> PyResult<c_uint> {
    let handle = unsafe { (gl.gl_create_shader)(shader_type) };
    if handle == 0 {
        return Err(PyRuntimeError::new_err(format!(
            "Failed to allocate ImGui {stage} shader."
        )));
    }
    let csrc = CString::new(source)
        .map_err(|e| PyRuntimeError::new_err(format!("Invalid shader source: {e}")))?;
    let ptrs = [csrc.as_ptr()];
    unsafe {
        (gl.gl_shader_source)(handle, 1, ptrs.as_ptr(), ptr::null());
        (gl.gl_compile_shader)(handle);
    }
    let mut status: c_int = 0;
    unsafe { (gl.gl_get_shaderiv)(handle, GL_COMPILE_STATUS, &mut status) };
    if status == 0 {
        let log = unsafe { read_info_log(handle, gl.gl_get_shaderiv, gl.gl_get_shader_info_log) };
        unsafe { (gl.gl_delete_shader)(handle) };
        return Err(PyRuntimeError::new_err(format!(
            "Failed to compile ImGui {stage} shader:\n{log}"
        )));
    }
    Ok(handle)
}

unsafe fn require_location(
    program: c_uint,
    getter: unsafe extern "system" fn(c_uint, *const c_char) -> c_int,
    name: &str,
    kind: &str,
) -> PyResult<c_int> {
    let cname = CString::new(name)
        .map_err(|e| PyRuntimeError::new_err(format!("Invalid shader {kind} name: {e}")))?;
    let loc = unsafe { getter(program, cname.as_ptr()) };
    if loc < 0 {
        return Err(PyRuntimeError::new_err(format!(
            "Failed to locate ImGui shader {kind} '{name}'."
        )));
    }
    Ok(loc)
}

fn read_tex_pixels_from_py(
    vec_addr: usize,
    index: usize,
    tex: &Bound<'_, PyAny>,
) -> PyResult<usize> {
    let unique_id: i32 = tex.getattr("unique_id")?.extract()?;
    let status: i32 = tex.getattr("status")?.call_method0("__int__")?.extract()?;
    let tex_id: u32 = tex.getattr("tex_id")?.extract()?;
    let format: i32 = tex.getattr("format")?.call_method0("__int__")?.extract()?;
    let width: i32 = tex.getattr("width")?.extract()?;
    let height: i32 = tex.getattr("height")?.extract()?;
    let bpp: i32 = tex.getattr("bytes_per_pixel")?.extract()?;
    let first_byte: u8 = tex.getattr("pixels")?.extract()?;
    validate_texture_pixels_ptr(
        vec_addr,
        index,
        unique_id,
        status,
        tex_id,
        format,
        width,
        height,
        bpp,
        first_byte,
    )
}

#[pyclass(unsendable)]
pub struct NativeImGuiGL3 {
    gl: Gl3Dispatch,
    shader_handle: c_uint,
    attrib_tex: c_int,
    attrib_proj_mtx: c_int,
    vbo_handle: c_uint,
    elements_handle: c_uint,
    vao_handle: c_uint,
    vertex_size: c_int,
    index_size: usize,
    max_texture_size: c_int,
}

impl NativeImGuiGL3 {
    fn invalidate_device_objects(&mut self) {
        let gl = &self.gl;
        unsafe {
            if self.vao_handle > 0 {
                (gl.gl_delete_vertex_arrays)(1, &self.vao_handle);
            }
            if self.vbo_handle > 0 {
                (gl.gl_delete_buffers)(1, &self.vbo_handle);
            }
            if self.elements_handle > 0 {
                (gl.gl_delete_buffers)(1, &self.elements_handle);
            }
            if self.shader_handle > 0 {
                (gl.gl_delete_program)(self.shader_handle);
            }
        }
        self.vao_handle = 0;
        self.vbo_handle = 0;
        self.elements_handle = 0;
        self.shader_handle = 0;
    }

    fn update_single_texture(
        &self,
        vec_addr: usize,
        index: usize,
        tex: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        let status: i32 = tex.getattr("status")?.call_method0("__int__")?.extract()?;
        let gl = &self.gl;

        if status == IM_TEX_STATUS_WANT_CREATE {
            let format: i32 = tex.getattr("format")?.call_method0("__int__")?.extract()?;
            let (internal_fmt, upload_fmt, alignment) = texture_gl_params(format)?;
            let width: i32 = tex.getattr("width")?.extract()?;
            let height: i32 = tex.getattr("height")?.extract()?;
            if width <= 0 || height <= 0 {
                return Err(PyRuntimeError::new_err(format!(
                    "Invalid ImGui texture dimensions: {width}x{height}"
                )));
            }
            let pixels_ptr = read_tex_pixels_from_py(vec_addr, index, tex)?;

            struct CreatedTexGuard<'a> {
                gl: &'a Gl3Dispatch,
                id: c_uint,
            }
            impl Drop for CreatedTexGuard<'_> {
                fn drop(&mut self) {
                    if self.id != 0 {
                        unsafe { (self.gl.gl_delete_textures)(1, &self.id) };
                    }
                }
            }

            let _guard = unsafe { TexStateGuard::capture(gl) };
            let mut tex_guard = CreatedTexGuard { gl, id: 0 };
            unsafe {
                (gl.gl_gen_textures)(1, &mut tex_guard.id);
                (gl.gl_bind_texture)(GL_TEXTURE_2D, tex_guard.id);
                (gl.gl_tex_parameteri)(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
                (gl.gl_tex_parameteri)(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
                (gl.gl_tex_parameteri)(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
                (gl.gl_tex_parameteri)(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
                if format == IM_TEX_FORMAT_ALPHA8 {
                    (gl.gl_tex_parameteriv)(
                        GL_TEXTURE_2D,
                        GL_TEXTURE_SWIZZLE_RGBA,
                        SWIZZLE_ALPHA.as_ptr(),
                    );
                }
                (gl.gl_pixel_storei)(GL_UNPACK_ROW_LENGTH, 0);
                (gl.gl_pixel_storei)(GL_UNPACK_ALIGNMENT, alignment);
                (gl.gl_tex_image_2d)(
                    GL_TEXTURE_2D,
                    0,
                    internal_fmt,
                    width,
                    height,
                    0,
                    upload_fmt,
                    GL_UNSIGNED_BYTE,
                    pixels_ptr as *const c_void,
                );
            }
            tex.call_method1("set_tex_id", (tex_guard.id,))?;
            tex.call_method1("set_status", (IM_TEX_STATUS_OK,))?;
            tex_guard.id = 0;
        } else if status == IM_TEX_STATUS_WANT_UPDATES {
            let format: i32 = tex.getattr("format")?.call_method0("__int__")?.extract()?;
            let (_internal_fmt, upload_fmt, alignment) = texture_gl_params(format)?;
            let width: i32 = tex.getattr("width")?.extract()?;
            let height: i32 = tex.getattr("height")?.extract()?;
            let bpp: i32 = tex.getattr("bytes_per_pixel")?.extract()?;
            if width <= 0 || height <= 0 || bpp <= 0 {
                return Err(PyRuntimeError::new_err(format!(
                    "Invalid ImGui texture dimensions/bpp: {width}x{height} bpp={bpp}"
                )));
            }
            let pixels_ptr = read_tex_pixels_from_py(vec_addr, index, tex)?;
            let gl_tex_id: c_uint = tex.getattr("tex_id")?.extract()?;

            let _guard = unsafe { TexStateGuard::capture(gl) };
            unsafe {
                (gl.gl_bind_texture)(GL_TEXTURE_2D, gl_tex_id);
                (gl.gl_pixel_storei)(GL_UNPACK_ROW_LENGTH, width);
                (gl.gl_pixel_storei)(GL_UNPACK_ALIGNMENT, alignment);
            }

            let updates = tex.getattr("updates")?;
            for item in updates.try_iter()? {
                let rect = item?;
                let rx: i32 = rect.getattr("x")?.extract()?;
                let ry: i32 = rect.getattr("y")?.extract()?;
                let rw: i32 = rect.getattr("w")?.extract()?;
                let rh: i32 = rect.getattr("h")?.extract()?;
                if rx < 0 || ry < 0 || rw < 0 || rh < 0 {
                    return Err(PyRuntimeError::new_err(format!(
                        "Invalid negative ImGui texture update rect: ({rx}, {ry}, {rw}, {rh})"
                    )));
                }
                if rw == 0 || rh == 0 {
                    continue;
                }
                let x_end = i64::from(rx) + i64::from(rw);
                let y_end = i64::from(ry) + i64::from(rh);
                if x_end > i64::from(width) || y_end > i64::from(height) {
                    return Err(PyRuntimeError::new_err(format!(
                        "ImGui texture update rect ({rx}, {ry}, {rw}, {rh}) exceeds \
                         texture bounds ({width}x{height})"
                    )));
                }
                let offset = ((ry as usize) * (width as usize) + (rx as usize)) * (bpp as usize);
                unsafe {
                    (gl.gl_tex_sub_image_2d)(
                        GL_TEXTURE_2D,
                        0,
                        rx,
                        ry,
                        rw,
                        rh,
                        upload_fmt,
                        GL_UNSIGNED_BYTE,
                        (pixels_ptr + offset) as *const c_void,
                    );
                }
            }
            tex.call_method1("set_status", (IM_TEX_STATUS_OK,))?;
        } else if status == IM_TEX_STATUS_WANT_DESTROY {
            let gl_tex_id: c_uint = tex.getattr("tex_id")?.extract()?;
            if gl_tex_id != 0 {
                unsafe { (gl.gl_delete_textures)(1, &gl_tex_id) };
            }
            tex.call_method1("set_tex_id", (0u32,))?;
            // Assign status directly: ImTextureData::SetStatus(Destroyed) resets to
            // WantCreate (2) when Pixels is still non-null in Dear ImGui 1.93.
            tex.setattr("status", IM_TEX_STATUS_DESTROYED)?;
        }
        Ok(())
    }
}

#[pymethods]
impl NativeImGuiGL3 {
    #[new]
    fn new(
        gl_funcs: &Bound<'_, PyDict>,
        vertex_size: c_int,
        pos_offset: usize,
        uv_offset: usize,
        col_offset: usize,
        index_size: usize,
    ) -> PyResult<Self> {
        if index_size != 2 && index_size != 4 {
            return Err(PyRuntimeError::new_err(format!(
                "Unsupported ImGui index size: {index_size} (expected 2 or 4)"
            )));
        }
        let gl = Gl3Dispatch::from_py_dict(gl_funcs)?;

        let last_texture = unsafe { gl.get_int(GL_TEXTURE_BINDING_2D) as c_uint };
        let last_array_buffer = unsafe { gl.get_int(GL_ARRAY_BUFFER_BINDING) as c_uint };
        let last_vertex_array = unsafe { gl.get_int(GL_VERTEX_ARRAY_BINDING) as c_uint };

        let mut this = Self {
            gl,
            shader_handle: 0,
            attrib_tex: -1,
            attrib_proj_mtx: -1,
            vbo_handle: 0,
            elements_handle: 0,
            vao_handle: 0,
            vertex_size,
            index_size,
            max_texture_size: 0,
        };

        let mut vert_shader: c_uint = 0;
        let mut frag_shader: c_uint = 0;

        let init_result: PyResult<()> = (|| {
            vert_shader = unsafe { compile_shader(&this.gl, GL_VERTEX_SHADER, VERTEX_SHADER_SRC, "vertex")? };
            frag_shader =
                unsafe { compile_shader(&this.gl, GL_FRAGMENT_SHADER, FRAGMENT_SHADER_SRC, "fragment")? };

            let program = unsafe { (this.gl.gl_create_program)() };
            if program == 0 {
                return Err(PyRuntimeError::new_err(
                    "Failed to allocate ImGui shader program.",
                ));
            }
            this.shader_handle = program;
            unsafe {
                (this.gl.gl_attach_shader)(program, vert_shader);
                (this.gl.gl_attach_shader)(program, frag_shader);
                (this.gl.gl_link_program)(program);
            }
            let mut linked: c_int = 0;
            unsafe { (this.gl.gl_get_programiv)(program, GL_LINK_STATUS, &mut linked) };
            if linked == 0 {
                let log = unsafe {
                    read_info_log(
                        program,
                        this.gl.gl_get_programiv,
                        this.gl.gl_get_program_info_log,
                    )
                };
                return Err(PyRuntimeError::new_err(format!(
                    "Failed to link ImGui shader program:\n{log}"
                )));
            }

            this.attrib_tex = unsafe {
                require_location(program, this.gl.gl_get_uniform_location, "Texture", "uniform")?
            };
            this.attrib_proj_mtx = unsafe {
                require_location(program, this.gl.gl_get_uniform_location, "ProjMtx", "uniform")?
            };
            let loc_pos = unsafe {
                require_location(program, this.gl.gl_get_attrib_location, "Position", "attribute")?
                    as c_uint
            };
            let loc_uv = unsafe {
                require_location(program, this.gl.gl_get_attrib_location, "UV", "attribute")?
                    as c_uint
            };
            let loc_col = unsafe {
                require_location(program, this.gl.gl_get_attrib_location, "Color", "attribute")?
                    as c_uint
            };

            unsafe {
                (this.gl.gl_gen_buffers)(1, &mut this.vbo_handle);
                (this.gl.gl_gen_buffers)(1, &mut this.elements_handle);
                (this.gl.gl_gen_vertex_arrays)(1, &mut this.vao_handle);

                (this.gl.gl_bind_vertex_array)(this.vao_handle);
                (this.gl.gl_bind_buffer)(GL_ARRAY_BUFFER, this.vbo_handle);

                (this.gl.gl_enable_vertex_attrib_array)(loc_pos);
                (this.gl.gl_enable_vertex_attrib_array)(loc_uv);
                (this.gl.gl_enable_vertex_attrib_array)(loc_col);

                (this.gl.gl_vertex_attrib_pointer)(
                    loc_pos,
                    2,
                    GL_FLOAT,
                    GL_FALSE,
                    vertex_size,
                    pos_offset as *const c_void,
                );
                (this.gl.gl_vertex_attrib_pointer)(
                    loc_uv,
                    2,
                    GL_FLOAT,
                    GL_FALSE,
                    vertex_size,
                    uv_offset as *const c_void,
                );
                (this.gl.gl_vertex_attrib_pointer)(
                    loc_col,
                    4,
                    GL_UNSIGNED_BYTE,
                    GL_TRUE,
                    vertex_size,
                    col_offset as *const c_void,
                );
            }
            this.max_texture_size = unsafe { this.gl.get_int(GL_MAX_TEXTURE_SIZE) };
            Ok(())
        })();

        unsafe {
            if vert_shader != 0 {
                (this.gl.gl_delete_shader)(vert_shader);
            }
            if frag_shader != 0 {
                (this.gl.gl_delete_shader)(frag_shader);
            }
            (this.gl.gl_bind_texture)(GL_TEXTURE_2D, last_texture);
            (this.gl.gl_bind_buffer)(GL_ARRAY_BUFFER, last_array_buffer);
            (this.gl.gl_bind_vertex_array)(last_vertex_array);
        }

        if let Err(err) = init_result {
            this.invalidate_device_objects();
            return Err(err);
        }
        Ok(this)
    }

    #[getter]
    fn max_texture_size(&self) -> c_int {
        self.max_texture_size
    }

    fn update_textures(&self, textures: &Bound<'_, PyAny>) -> PyResult<()> {
        let count = textures.len()?;
        if count == 0 {
            return Ok(());
        }
        let vec_addr: usize = textures.call_method0("data_address")?.extract()?;
        for index in 0..count {
            let tex = textures.get_item(index)?;
            let status: i32 = tex.getattr("status")?.call_method0("__int__")?.extract()?;
            if status != IM_TEX_STATUS_OK {
                self.update_single_texture(vec_addr, index, &tex)?;
            }
        }
        Ok(())
    }

    fn render(
        &self,
        draw_data: &Bound<'_, PyAny>,
        textures: &Bound<'_, PyAny>,
        display_width: f32,
        display_height: f32,
        scale_x: f32,
        scale_y: f32,
    ) -> PyResult<()> {
        self.update_textures(textures)?;

        if !display_width.is_finite()
            || !display_height.is_finite()
            || !scale_x.is_finite()
            || !scale_y.is_finite()
        {
            return Ok(());
        }
        let fb_width = (display_width * scale_x) as c_int;
        let fb_height = (display_height * scale_y) as c_int;
        if fb_width <= 0 || fb_height <= 0 || display_width <= 0.0 || display_height <= 0.0 {
            return Ok(());
        }

        draw_data.call_method1("scale_clip_rects", ((scale_x, scale_y),))?;

        let gl = &self.gl;
        let _guard = unsafe { GlStateGuard::capture(gl) };

        let ortho: [c_float; 16] = [
            2.0 / display_width,
            0.0,
            0.0,
            0.0,
            0.0,
            2.0 / -display_height,
            0.0,
            0.0,
            0.0,
            0.0,
            -1.0,
            0.0,
            -1.0,
            1.0,
            0.0,
            1.0,
        ];

        unsafe {
            (gl.gl_enable)(GL_BLEND);
            (gl.gl_blend_equation)(GL_FUNC_ADD);
            (gl.gl_blend_func_separate)(
                GL_SRC_ALPHA,
                GL_ONE_MINUS_SRC_ALPHA,
                GL_ONE as c_uint,
                GL_ONE_MINUS_SRC_ALPHA,
            );
            (gl.gl_disable)(GL_CULL_FACE);
            (gl.gl_disable)(GL_DEPTH_TEST);
            (gl.gl_enable)(GL_SCISSOR_TEST);
            (gl.gl_polygon_mode)(GL_FRONT_AND_BACK, GL_FILL);
            (gl.gl_viewport)(0, 0, fb_width, fb_height);

            (gl.gl_use_program)(self.shader_handle);
            (gl.gl_uniform1i)(self.attrib_tex, 0);
            (gl.gl_uniform_matrix4fv)(self.attrib_proj_mtx, 1, GL_FALSE, ortho.as_ptr());
            (gl.gl_bind_vertex_array)(self.vao_handle);
        }

        let index_type = if self.index_size == 2 {
            GL_UNSIGNED_SHORT
        } else {
            GL_UNSIGNED_INT
        };
        let vertex_size = self.vertex_size as usize;
        let cmd_lists = draw_data.getattr("cmd_lists")?;

        for list_item in cmd_lists.try_iter()? {
            let commands = list_item?;
            let vtx_buf = commands.getattr("vtx_buffer")?;
            let idx_buf = commands.getattr("idx_buffer")?;
            let vtx_count: usize = vtx_buf.call_method0("size")?.extract()?;
            let idx_count: usize = idx_buf.call_method0("size")?.extract()?;
            if vtx_count == 0 || idx_count == 0 {
                continue;
            }
            let vtx_addr: usize = vtx_buf.call_method0("data_address")?.extract()?;
            let idx_addr: usize = idx_buf.call_method0("data_address")?.extract()?;

            unsafe {
                (gl.gl_bind_buffer)(GL_ARRAY_BUFFER, self.vbo_handle);
                (gl.gl_buffer_data)(
                    GL_ARRAY_BUFFER,
                    (vtx_count * vertex_size) as isize,
                    vtx_addr as *const c_void,
                    GL_STREAM_DRAW,
                );
                (gl.gl_bind_buffer)(GL_ELEMENT_ARRAY_BUFFER, self.elements_handle);
                (gl.gl_buffer_data)(
                    GL_ELEMENT_ARRAY_BUFFER,
                    (idx_count * self.index_size) as isize,
                    idx_addr as *const c_void,
                    GL_STREAM_DRAW,
                );
            }

            let cmd_buffer = commands.getattr("cmd_buffer")?;
            for cmd_item in cmd_buffer.try_iter()? {
                let cmd = cmd_item?;
                let elem_count: c_int = cmd.getattr("elem_count")?.extract()?;
                if elem_count == 0 {
                    continue;
                }
                let clip_rect = cmd.getattr("clip_rect")?;
                let x: f32 = clip_rect.getattr("x")?.extract()?;
                let y: f32 = clip_rect.getattr("y")?.extract()?;
                let z: f32 = clip_rect.getattr("z")?.extract()?;
                let w: f32 = clip_rect.getattr("w")?.extract()?;
                if !x.is_finite()
                    || !y.is_finite()
                    || !z.is_finite()
                    || !w.is_finite()
                    || z <= x
                    || w <= y
                {
                    continue;
                }
                let tex_id: c_uint = cmd
                    .getattr("tex_ref")?
                    .call_method0("get_tex_id")?
                    .extract()?;
                let idx_offset: usize = cmd.getattr("idx_offset")?.extract()?;
                let byte_offset = idx_offset.checked_mul(self.index_size).ok_or_else(|| {
                    PyRuntimeError::new_err("ImGui index buffer byte offset overflow")
                })?;

                unsafe {
                    (gl.gl_bind_texture)(GL_TEXTURE_2D, tex_id);
                    (gl.gl_scissor)(
                        x as c_int,
                        (fb_height as f32 - w) as c_int,
                        (z - x) as c_int,
                        (w - y) as c_int,
                    );
                    (gl.gl_draw_elements)(
                        GL_TRIANGLES,
                        elem_count,
                        index_type,
                        byte_offset as *const c_void,
                    );
                }
            }
        }
        Ok(())
    }

    fn destroy_all_textures(&self, textures: &Bound<'_, PyAny>) -> PyResult<()> {
        let count = textures.len()?;
        if count == 0 {
            return Ok(());
        }
        let vec_addr: usize = textures.call_method0("data_address")?.extract()?;
        for index in 0..count {
            let tex = textures.get_item(index)?;
            let ref_count: i32 = tex.getattr("ref_count")?.extract()?;
            if ref_count == 1 {
                tex.call_method1("set_status", (IM_TEX_STATUS_WANT_DESTROY,))?;
                self.update_single_texture(vec_addr, index, &tex)?;
            }
        }
        Ok(())
    }

    fn shutdown(&mut self, textures: &Bound<'_, PyAny>) -> PyResult<()> {
        let res = self.destroy_all_textures(textures);
        self.invalidate_device_objects();
        res
    }
}

#[pyfunction]
fn version() -> &'static str {
    "1.0.0-rust"
}

pub fn init_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeImGuiGL3>()?;
    m.add_function(wrap_pyfunction!(validate_texture_pixels_ptr, m)?)?;
    m.add_function(wrap_pyfunction!(version, m)?)?;
    Ok(())
}
