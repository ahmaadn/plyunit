//! Polymorphic `NativeBuffer`, shared read-only `NativeArrayView`, and RAII
//! Python Buffer Protocol helpers (`PyBufferGuard`).
//!
//! Safety invariants:
//! - `buf_shape` / `buf_strides` live inline in the heap-allocated `#[pyclass]`
//!   (or `Box`) so pointers written into `ffi::Py_buffer` remain valid until
//!   `__releasebuffer__`.
//! - `buffer_exports` tracks active `Py_buffer` exports; resizing/growing fails
//!   with `BufferError` while `buffer_exports > 0`.
//! - Read-only buffers reject `PyBUF_WRITABLE` requests with `BufferError`.

use std::ffi::CStr;
use std::os::raw::{c_char, c_int, c_void};
use std::ptr;

use pyo3::exceptions::{
    PyBufferError, PyIndexError, PyRuntimeError, PyStopIteration, PyTypeError, PyValueError,
};
use pyo3::ffi;
use pyo3::prelude::*;
use pyo3::types::{PySlice, PyTuple};

// ---------------------------------------------------------------------------
// DType
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DType {
    F32,
    F64,
    I32,
    U32,
    U8,
    Bool,
}

impl DType {
    pub fn parse(name: &str) -> PyResult<Self> {
        match name {
            "f32" | "float32" => Ok(Self::F32),
            "f64" | "float64" => Ok(Self::F64),
            "i32" | "int32" => Ok(Self::I32),
            "u32" | "uint32" => Ok(Self::U32),
            "u8" | "uint8" => Ok(Self::U8),
            "bool" | "bool_" => Ok(Self::Bool),
            _ => Err(PyValueError::new_err(format!(
                "unsupported NativeBuffer dtype {name:?}; expected one of 'f32', 'f64', 'i32', 'u32', 'u8', 'bool'"
            ))),
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Self::F32 => "f32",
            Self::F64 => "f64",
            Self::I32 => "i32",
            Self::U32 => "u32",
            Self::U8 => "u8",
            Self::Bool => "bool",
        }
    }

    pub fn itemsize(self) -> usize {
        match self {
            Self::F32 | Self::I32 | Self::U32 => 4,
            Self::F64 => 8,
            Self::U8 | Self::Bool => 1,
        }
    }

    pub fn format_cstr(self) -> &'static CStr {
        match self {
            Self::F32 => c"f",
            Self::F64 => c"d",
            Self::I32 => c"i",
            Self::U32 => c"I",
            Self::U8 => c"B",
            Self::Bool => c"?",
        }
    }
}

// ---------------------------------------------------------------------------
// Backing storage
// ---------------------------------------------------------------------------

#[derive(Clone)]
pub enum BufferData {
    F32(Vec<f32>),
    F64(Vec<f64>),
    I32(Vec<i32>),
    U32(Vec<u32>),
    U8(Vec<u8>),
    Bool(Vec<u8>),
}

impl BufferData {
    pub fn dtype(&self) -> DType {
        match self {
            Self::F32(_) => DType::F32,
            Self::F64(_) => DType::F64,
            Self::I32(_) => DType::I32,
            Self::U32(_) => DType::U32,
            Self::U8(_) => DType::U8,
            Self::Bool(_) => DType::Bool,
        }
    }

    pub fn len_elems(&self) -> usize {
        match self {
            Self::F32(v) => v.len(),
            Self::F64(v) => v.len(),
            Self::I32(v) => v.len(),
            Self::U32(v) => v.len(),
            Self::U8(v) => v.len(),
            Self::Bool(v) => v.len(),
        }
    }

    pub fn nbytes(&self) -> usize {
        self.len_elems() * self.dtype().itemsize()
    }

    pub fn as_bytes(&self) -> &[u8] {
        let (ptr, len) = match self {
            Self::F32(v) => (v.as_ptr() as *const u8, v.len() * 4),
            Self::F64(v) => (v.as_ptr() as *const u8, v.len() * 8),
            Self::I32(v) => (v.as_ptr() as *const u8, v.len() * 4),
            Self::U32(v) => (v.as_ptr() as *const u8, v.len() * 4),
            Self::U8(v) => (v.as_ptr(), v.len()),
            Self::Bool(v) => (v.as_ptr(), v.len()),
        };
        if len == 0 {
            &[]
        } else {
            unsafe { std::slice::from_raw_parts(ptr, len) }
        }
    }

    pub fn as_mut_ptr(&mut self) -> *mut c_void {
        match self {
            Self::F32(v) => v.as_mut_ptr() as *mut c_void,
            Self::F64(v) => v.as_mut_ptr() as *mut c_void,
            Self::I32(v) => v.as_mut_ptr() as *mut c_void,
            Self::U32(v) => v.as_mut_ptr() as *mut c_void,
            Self::U8(v) => v.as_mut_ptr() as *mut c_void,
            Self::Bool(v) => v.as_mut_ptr() as *mut c_void,
        }
    }

    pub fn zeros(dtype: DType, count: usize) -> Self {
        match dtype {
            DType::F32 => Self::F32(vec![0.0; count]),
            DType::F64 => Self::F64(vec![0.0; count]),
            DType::I32 => Self::I32(vec![0; count]),
            DType::U32 => Self::U32(vec![0; count]),
            DType::U8 => Self::U8(vec![0; count]),
            DType::Bool => Self::Bool(vec![0; count]),
        }
    }

    pub fn with_capacity(dtype: DType, cap: usize) -> Self {
        match dtype {
            DType::F32 => Self::F32(Vec::with_capacity(cap)),
            DType::F64 => Self::F64(Vec::with_capacity(cap)),
            DType::I32 => Self::I32(Vec::with_capacity(cap)),
            DType::U32 => Self::U32(Vec::with_capacity(cap)),
            DType::U8 => Self::U8(Vec::with_capacity(cap)),
            DType::Bool => Self::Bool(Vec::with_capacity(cap)),
        }
    }

    pub fn full(dtype: DType, count: usize, val: &Bound<'_, PyAny>) -> PyResult<Self> {
        Ok(match dtype {
            DType::F32 => Self::F32(vec![val.extract::<f32>()?; count]),
            DType::F64 => Self::F64(vec![val.extract::<f64>()?; count]),
            DType::I32 => Self::I32(vec![val.extract::<i32>()?; count]),
            DType::U32 => Self::U32(vec![val.extract::<u32>()?; count]),
            DType::U8 => Self::U8(vec![val.extract::<u8>()?; count]),
            DType::Bool => Self::Bool(vec![u8::from(val.is_truthy()?); count]),
        })
    }

    pub fn read_scalar(&self, py: Python<'_>, idx: usize) -> PyResult<Py<PyAny>> {
        match self {
            Self::F32(v) => Ok(v[idx].into_pyobject(py)?.into_any().unbind()),
            Self::F64(v) => Ok(v[idx].into_pyobject(py)?.into_any().unbind()),
            Self::I32(v) => Ok(v[idx].into_pyobject(py)?.into_any().unbind()),
            Self::U32(v) => Ok(v[idx].into_pyobject(py)?.into_any().unbind()),
            Self::U8(v) => Ok(v[idx].into_pyobject(py)?.into_any().unbind()),
            Self::Bool(v) => {
                let b = v[idx] != 0;
                Ok(b.into_pyobject(py)?.to_owned().into_any().unbind())
            }
        }
    }

    pub fn write_scalar(&mut self, idx: usize, val: &Bound<'_, PyAny>) -> PyResult<()> {
        match self {
            Self::F32(v) => v[idx] = val.extract::<f32>()?,
            Self::F64(v) => v[idx] = val.extract::<f64>()?,
            Self::I32(v) => v[idx] = val.extract::<i32>()?,
            Self::U32(v) => v[idx] = val.extract::<u32>()?,
            Self::U8(v) => v[idx] = val.extract::<u8>()?,
            Self::Bool(v) => v[idx] = u8::from(val.is_truthy()?),
        }
        Ok(())
    }

    pub fn clear(&mut self) {
        match self {
            Self::F32(v) => v.clear(),
            Self::F64(v) => v.clear(),
            Self::I32(v) => v.clear(),
            Self::U32(v) => v.clear(),
            Self::U8(v) => v.clear(),
            Self::Bool(v) => v.clear(),
        }
    }

    pub fn resize_elems(&mut self, new_len: usize) {
        match self {
            Self::F32(v) => v.resize(new_len, 0.0),
            Self::F64(v) => v.resize(new_len, 0.0),
            Self::I32(v) => v.resize(new_len, 0),
            Self::U32(v) => v.resize(new_len, 0),
            Self::U8(v) => v.resize(new_len, 0),
            Self::Bool(v) => v.resize(new_len, 0),
        }
    }

    pub fn slice_elems(&self, start: usize, end: usize) -> Self {
        match self {
            Self::F32(v) => Self::F32(v[start..end].to_vec()),
            Self::F64(v) => Self::F64(v[start..end].to_vec()),
            Self::I32(v) => Self::I32(v[start..end].to_vec()),
            Self::U32(v) => Self::U32(v[start..end].to_vec()),
            Self::U8(v) => Self::U8(v[start..end].to_vec()),
            Self::Bool(v) => Self::Bool(v[start..end].to_vec()),
        }
    }

    pub fn concat(&self, other: &Self) -> PyResult<Self> {
        Ok(match (self, other) {
            (Self::F32(a), Self::F32(b)) => {
                let mut v = Vec::with_capacity(a.len() + b.len());
                v.extend_from_slice(a);
                v.extend_from_slice(b);
                Self::F32(v)
            }
            (Self::F64(a), Self::F64(b)) => {
                let mut v = Vec::with_capacity(a.len() + b.len());
                v.extend_from_slice(a);
                v.extend_from_slice(b);
                Self::F64(v)
            }
            (Self::I32(a), Self::I32(b)) => {
                let mut v = Vec::with_capacity(a.len() + b.len());
                v.extend_from_slice(a);
                v.extend_from_slice(b);
                Self::I32(v)
            }
            (Self::U32(a), Self::U32(b)) => {
                let mut v = Vec::with_capacity(a.len() + b.len());
                v.extend_from_slice(a);
                v.extend_from_slice(b);
                Self::U32(v)
            }
            (Self::U8(a), Self::U8(b)) => {
                let mut v = Vec::with_capacity(a.len() + b.len());
                v.extend_from_slice(a);
                v.extend_from_slice(b);
                Self::U8(v)
            }
            (Self::Bool(a), Self::Bool(b)) => {
                let mut v = Vec::with_capacity(a.len() + b.len());
                v.extend_from_slice(a);
                v.extend_from_slice(b);
                Self::Bool(v)
            }
            _ => {
                return Err(PyTypeError::new_err(
                    "cannot concatenate NativeBuffers with different dtypes",
                ));
            }
        })
    }

    pub fn from_raw_bytes(dtype: DType, bytes: &[u8]) -> PyResult<Self> {
        let item = dtype.itemsize();
        if !bytes.len().is_multiple_of(item) {
            return Err(PyValueError::new_err(format!(
                "buffer byte length {} is not a multiple of itemsize {} for dtype {}",
                bytes.len(),
                item,
                dtype.name()
            )));
        }
        let n = bytes.len() / item;
        Ok(match dtype {
            DType::F32 => {
                let mut v = vec![0.0f32; n];
                if !bytes.is_empty() {
                    unsafe {
                        ptr::copy_nonoverlapping(bytes.as_ptr(), v.as_mut_ptr() as *mut u8, bytes.len());
                    }
                }
                Self::F32(v)
            }
            DType::F64 => {
                let mut v = vec![0.0f64; n];
                if !bytes.is_empty() {
                    unsafe {
                        ptr::copy_nonoverlapping(bytes.as_ptr(), v.as_mut_ptr() as *mut u8, bytes.len());
                    }
                }
                Self::F64(v)
            }
            DType::I32 => {
                let mut v = vec![0i32; n];
                if !bytes.is_empty() {
                    unsafe {
                        ptr::copy_nonoverlapping(bytes.as_ptr(), v.as_mut_ptr() as *mut u8, bytes.len());
                    }
                }
                Self::I32(v)
            }
            DType::U32 => {
                let mut v = vec![0u32; n];
                if !bytes.is_empty() {
                    unsafe {
                        ptr::copy_nonoverlapping(bytes.as_ptr(), v.as_mut_ptr() as *mut u8, bytes.len());
                    }
                }
                Self::U32(v)
            }
            DType::U8 => Self::U8(bytes.to_vec()),
            DType::Bool => Self::Bool(bytes.iter().map(|&b| u8::from(b != 0)).collect()),
        })
    }
}

fn parse_shape(shape: &Bound<'_, PyAny>) -> PyResult<(usize, usize, usize)> {
    if let Ok(n) = shape.extract::<isize>() {
        if n < 0 {
            return Err(PyValueError::new_err("shape dimensions must be >= 0"));
        }
        return Ok((n as usize, 1, 1));
    }
    if let Ok(tup) = shape.cast::<PyTuple>() {
        match tup.len() {
            1 => {
                let n = tup.get_item(0)?.extract::<isize>()?;
                if n < 0 {
                    return Err(PyValueError::new_err("shape dimensions must be >= 0"));
                }
                return Ok((n as usize, 1, 1));
            }
            2 => {
                let r = tup.get_item(0)?.extract::<isize>()?;
                let c = tup.get_item(1)?.extract::<isize>()?;
                if r < 0 || c <= 0 {
                    return Err(PyValueError::new_err(
                        "2D shape requires rows >= 0 and cols >= 1",
                    ));
                }
                return Ok((r as usize, c as usize, 2));
            }
            _ => {
                return Err(PyValueError::new_err(
                    "NativeBuffer only supports 1D or 2D shapes",
                ));
            }
        }
    }
    Err(PyTypeError::new_err(
        "shape must be an int or a (rows, cols) tuple",
    ))
}

fn normalize_index(idx: isize, len: usize) -> PyResult<usize> {
    let i = if idx < 0 { idx + len as isize } else { idx };
    if i < 0 || i >= len as isize {
        return Err(PyIndexError::new_err(format!(
            "index {idx} out of range for length {len}"
        )));
    }
    Ok(i as usize)
}

pub(crate) unsafe fn fill_py_buffer(
    view: *mut ffi::Py_buffer,
    obj_ptr: *mut ffi::PyObject,
    data_ptr: *mut c_void,
    total_bytes: usize,
    itemsize: usize,
    fmt: &'static CStr,
    readonly: bool,
    ndim: usize,
    shape_buf: &mut [isize; 2],
    strides_buf: &mut [isize; 2],
    rows: usize,
    cols: usize,
    flags: c_int,
) -> PyResult<()> {
    if view.is_null() {
        return Err(PyBufferError::new_err("Py_buffer pointer is null"));
    }
    if !readonly && (flags & ffi::PyBUF_WRITABLE) != 0 {
        // allowed
    } else if readonly && (flags & ffi::PyBUF_WRITABLE) != 0 {
        return Err(PyBufferError::new_err("buffer is read-only"));
    }
    if (flags & ffi::PyBUF_F_CONTIGUOUS) == ffi::PyBUF_F_CONTIGUOUS
        && ndim == 2
        && rows > 1
        && cols > 1
    {
        return Err(PyBufferError::new_err("buffer is not Fortran-contiguous"));
    }

    if ndim == 2 {
        shape_buf[0] = rows as isize;
        shape_buf[1] = cols as isize;
        strides_buf[0] = (cols * itemsize) as isize;
        strides_buf[1] = itemsize as isize;
    } else {
        shape_buf[0] = rows as isize;
        shape_buf[1] = 1;
        strides_buf[0] = itemsize as isize;
        strides_buf[1] = itemsize as isize;
    }

    unsafe {
        (*view).buf = data_ptr;
        (*view).obj = obj_ptr;
        ffi::Py_INCREF(obj_ptr);
        (*view).len = total_bytes as isize;
        (*view).readonly = c_int::from(readonly);
        (*view).itemsize = itemsize as isize;
        (*view).format = if (flags & ffi::PyBUF_FORMAT) != 0 {
            fmt.as_ptr() as *mut c_char
        } else {
            ptr::null_mut()
        };
        (*view).ndim = if (flags & ffi::PyBUF_ND) != 0 {
            ndim as c_int
        } else {
            1
        };
        (*view).shape = if (flags & ffi::PyBUF_ND) != 0 {
            shape_buf.as_mut_ptr()
        } else {
            ptr::null_mut()
        };
        (*view).strides = if (flags & ffi::PyBUF_STRIDES) != 0 {
            strides_buf.as_mut_ptr()
        } else {
            ptr::null_mut()
        };
        (*view).suboffsets = ptr::null_mut();
        (*view).internal = ptr::null_mut();
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// RAII Buffer Consumer Guard & PEP 3118 Typed/Strided Readers
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Endian {
    Native,
    Little,
    Big,
}

impl Endian {
    #[inline]
    fn is_native(self) -> bool {
        match self {
            Self::Native => true,
            Self::Little => cfg!(target_endian = "little"),
            Self::Big => cfg!(target_endian = "big"),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ElemFmt {
    F16,
    F32,
    F64,
    I8,
    U8,
    Bool,
    I16,
    U16,
    I32,
    U32,
    I64,
    U64,
}

fn parse_py_buffer_format(fmt_ptr: *const c_char, itemsize: isize) -> PyResult<(Endian, ElemFmt)> {
    if fmt_ptr.is_null() {
        return Ok((Endian::Native, ElemFmt::U8));
    }
    let raw = unsafe { CStr::from_ptr(fmt_ptr) }
        .to_str()
        .map_err(|_| PyValueError::new_err("buffer format string is not valid UTF-8"))?;
    let s = raw.trim_matches(|c: char| c.is_ascii_whitespace());
    if s.is_empty() {
        return Ok((Endian::Native, ElemFmt::U8));
    }
    let mut chars = s.chars();
    let first = chars.next().unwrap();
    let (endian, code_ch) = match first {
        '@' | '=' => (
            Endian::Native,
            chars.next().ok_or_else(|| {
                PyValueError::new_err(format!("unsupported buffer format {raw:?}"))
            })?,
        ),
        '<' => (
            Endian::Little,
            chars.next().ok_or_else(|| {
                PyValueError::new_err(format!("unsupported buffer format {raw:?}"))
            })?,
        ),
        '>' | '!' => (
            Endian::Big,
            chars.next().ok_or_else(|| {
                PyValueError::new_err(format!("unsupported buffer format {raw:?}"))
            })?,
        ),
        c => (Endian::Native, c),
    };
    if chars.any(|c| !c.is_ascii_whitespace()) {
        return Err(PyValueError::new_err(format!(
            "unsupported structured/multi-item buffer format {raw:?}"
        )));
    }
    let fmt = match code_ch {
        'e' => ElemFmt::F16,
        'f' => ElemFmt::F32,
        'd' => ElemFmt::F64,
        'b' => ElemFmt::I8,
        'B' => ElemFmt::U8,
        '?' => ElemFmt::Bool,
        'h' => ElemFmt::I16,
        'H' => ElemFmt::U16,
        'i' => ElemFmt::I32,
        'I' => ElemFmt::U32,
        'q' => ElemFmt::I64,
        'Q' => ElemFmt::U64,
        'l' | 'n' => match itemsize {
            4 => ElemFmt::I32,
            8 => ElemFmt::I64,
            _ => {
                return Err(PyValueError::new_err(format!(
                    "unsupported integer itemsize {itemsize} for format {raw:?}"
                )));
            }
        },
        'L' | 'N' => match itemsize {
            4 => ElemFmt::U32,
            8 => ElemFmt::U64,
            _ => {
                return Err(PyValueError::new_err(format!(
                    "unsupported unsigned integer itemsize {itemsize} for format {raw:?}"
                )));
            }
        },
        _ => {
            return Err(PyValueError::new_err(format!(
                "unsupported buffer element format {raw:?}"
            )));
        }
    };
    Ok((endian, fmt))
}

#[inline]
fn f16_to_f32(bits: u16) -> f32 {
    let sign = ((bits & 0x8000) as u32) << 16;
    let exp = (bits >> 10) & 0x1F;
    let mant = (bits & 0x03FF) as u32;
    let f32_bits = if exp == 0 {
        if mant == 0 {
            sign
        } else {
            let mut m = mant;
            let mut e: i32 = -14;
            while (m & 0x0400) == 0 {
                m <<= 1;
                e -= 1;
            }
            m &= 0x03FF;
            sign | (((e + 127) as u32) << 23) | (m << 13)
        }
    } else if exp == 31 {
        sign | 0x7F80_0000 | (mant << 13)
    } else {
        sign | (((exp as i32 - 15 + 127) as u32) << 23) | (mant << 13)
    };
    f32::from_bits(f32_bits)
}

#[inline]
unsafe fn read_u16_e(ptr: *const u8, endian: Endian) -> u16 {
    let mut b = [0u8; 2];
    unsafe { ptr::copy_nonoverlapping(ptr, b.as_mut_ptr(), 2) };
    match endian {
        Endian::Native => u16::from_ne_bytes(b),
        Endian::Little => u16::from_le_bytes(b),
        Endian::Big => u16::from_be_bytes(b),
    }
}

#[inline]
unsafe fn read_u32_e(ptr: *const u8, endian: Endian) -> u32 {
    let mut b = [0u8; 4];
    unsafe { ptr::copy_nonoverlapping(ptr, b.as_mut_ptr(), 4) };
    match endian {
        Endian::Native => u32::from_ne_bytes(b),
        Endian::Little => u32::from_le_bytes(b),
        Endian::Big => u32::from_be_bytes(b),
    }
}

#[inline]
unsafe fn read_u64_e(ptr: *const u8, endian: Endian) -> u64 {
    let mut b = [0u8; 8];
    unsafe { ptr::copy_nonoverlapping(ptr, b.as_mut_ptr(), 8) };
    match endian {
        Endian::Native => u64::from_ne_bytes(b),
        Endian::Little => u64::from_le_bytes(b),
        Endian::Big => u64::from_be_bytes(b),
    }
}

#[inline]
unsafe fn read_elem_as_f64(ptr: *const u8, fmt: ElemFmt, endian: Endian) -> f64 {
    unsafe {
        match fmt {
            ElemFmt::F16 => f16_to_f32(read_u16_e(ptr, endian)) as f64,
            ElemFmt::F32 => f32::from_bits(read_u32_e(ptr, endian)) as f64,
            ElemFmt::F64 => f64::from_bits(read_u64_e(ptr, endian)),
            ElemFmt::I8 => (*ptr as i8) as f64,
            ElemFmt::U8 => (*ptr) as f64,
            ElemFmt::Bool => f64::from(u8::from(*ptr != 0)),
            ElemFmt::I16 => (read_u16_e(ptr, endian) as i16) as f64,
            ElemFmt::U16 => read_u16_e(ptr, endian) as f64,
            ElemFmt::I32 => (read_u32_e(ptr, endian) as i32) as f64,
            ElemFmt::U32 => read_u32_e(ptr, endian) as f64,
            ElemFmt::I64 => (read_u64_e(ptr, endian) as i64) as f64,
            ElemFmt::U64 => read_u64_e(ptr, endian) as f64,
        }
    }
}

#[inline]
unsafe fn read_elem_as_f32(ptr: *const u8, fmt: ElemFmt, endian: Endian) -> f32 {
    unsafe {
        match fmt {
            ElemFmt::F16 => f16_to_f32(read_u16_e(ptr, endian)),
            ElemFmt::F32 => f32::from_bits(read_u32_e(ptr, endian)),
            ElemFmt::F64 => f64::from_bits(read_u64_e(ptr, endian)) as f32,
            ElemFmt::I8 => (*ptr as i8) as f32,
            ElemFmt::U8 => (*ptr) as f32,
            ElemFmt::Bool => f32::from(u8::from(*ptr != 0)),
            ElemFmt::I16 => (read_u16_e(ptr, endian) as i16) as f32,
            ElemFmt::U16 => read_u16_e(ptr, endian) as f32,
            ElemFmt::I32 => (read_u32_e(ptr, endian) as i32) as f32,
            ElemFmt::U32 => read_u32_e(ptr, endian) as f32,
            ElemFmt::I64 => (read_u64_e(ptr, endian) as i64) as f32,
            ElemFmt::U64 => read_u64_e(ptr, endian) as f32,
        }
    }
}

#[inline]
unsafe fn read_elem_as_i32(ptr: *const u8, fmt: ElemFmt, endian: Endian) -> i32 {
    unsafe {
        match fmt {
            ElemFmt::F16 => f16_to_f32(read_u16_e(ptr, endian)) as i32,
            ElemFmt::F32 => f32::from_bits(read_u32_e(ptr, endian)) as i32,
            ElemFmt::F64 => f64::from_bits(read_u64_e(ptr, endian)) as i32,
            ElemFmt::I8 => (*ptr as i8) as i32,
            ElemFmt::U8 => (*ptr) as i32,
            ElemFmt::Bool => i32::from(*ptr != 0),
            ElemFmt::I16 => (read_u16_e(ptr, endian) as i16) as i32,
            ElemFmt::U16 => read_u16_e(ptr, endian) as i32,
            ElemFmt::I32 => read_u32_e(ptr, endian) as i32,
            ElemFmt::U32 => read_u32_e(ptr, endian) as i32,
            ElemFmt::I64 => (read_u64_e(ptr, endian) as i64) as i32,
            ElemFmt::U64 => read_u64_e(ptr, endian) as i32,
        }
    }
}

#[inline]
unsafe fn read_elem_as_u32(ptr: *const u8, fmt: ElemFmt, endian: Endian) -> u32 {
    unsafe {
        match fmt {
            ElemFmt::F16 => f16_to_f32(read_u16_e(ptr, endian)) as u32,
            ElemFmt::F32 => f32::from_bits(read_u32_e(ptr, endian)) as u32,
            ElemFmt::F64 => f64::from_bits(read_u64_e(ptr, endian)) as u32,
            ElemFmt::I8 => (*ptr as i8) as u32,
            ElemFmt::U8 => (*ptr) as u32,
            ElemFmt::Bool => u32::from(*ptr != 0),
            ElemFmt::I16 => (read_u16_e(ptr, endian) as i16) as u32,
            ElemFmt::U16 => read_u16_e(ptr, endian) as u32,
            ElemFmt::I32 => (read_u32_e(ptr, endian) as i32) as u32,
            ElemFmt::U32 => read_u32_e(ptr, endian),
            ElemFmt::I64 => (read_u64_e(ptr, endian) as i64) as u32,
            ElemFmt::U64 => read_u64_e(ptr, endian) as u32,
        }
    }
}

#[inline]
unsafe fn read_elem_as_u8(ptr: *const u8, fmt: ElemFmt, endian: Endian) -> u8 {
    unsafe {
        match fmt {
            ElemFmt::F16 => f16_to_f32(read_u16_e(ptr, endian)).clamp(0.0, 255.0) as u8,
            ElemFmt::F32 => f32::from_bits(read_u32_e(ptr, endian)).clamp(0.0, 255.0) as u8,
            ElemFmt::F64 => f64::from_bits(read_u64_e(ptr, endian)).clamp(0.0, 255.0) as u8,
            ElemFmt::I8 => (*ptr as i8).clamp(0, 127) as u8,
            ElemFmt::U8 => *ptr,
            ElemFmt::Bool => u8::from(*ptr != 0),
            ElemFmt::I16 => (read_u16_e(ptr, endian) as i16).clamp(0, 255) as u8,
            ElemFmt::U16 => read_u16_e(ptr, endian).min(255) as u8,
            ElemFmt::I32 => (read_u32_e(ptr, endian) as i32).clamp(0, 255) as u8,
            ElemFmt::U32 => read_u32_e(ptr, endian).min(255) as u8,
            ElemFmt::I64 => (read_u64_e(ptr, endian) as i64).clamp(0, 255) as u8,
            ElemFmt::U64 => read_u64_e(ptr, endian).min(255) as u8,
        }
    }
}

#[inline]
unsafe fn read_elem_as_bool(ptr: *const u8, fmt: ElemFmt, endian: Endian) -> u8 {
    unsafe {
        let nonzero = match fmt {
            ElemFmt::F16 => f16_to_f32(read_u16_e(ptr, endian)) != 0.0,
            ElemFmt::F32 => f32::from_bits(read_u32_e(ptr, endian)) != 0.0,
            ElemFmt::F64 => f64::from_bits(read_u64_e(ptr, endian)) != 0.0,
            ElemFmt::I8 | ElemFmt::U8 | ElemFmt::Bool => *ptr != 0,
            ElemFmt::I16 | ElemFmt::U16 => read_u16_e(ptr, endian) != 0,
            ElemFmt::I32 | ElemFmt::U32 => read_u32_e(ptr, endian) != 0,
            ElemFmt::I64 | ElemFmt::U64 => read_u64_e(ptr, endian) != 0,
        };
        u8::from(nonzero)
    }
}

fn is_c_contiguous(buf: &ffi::Py_buffer) -> bool {
    if !buf.suboffsets.is_null() {
        return false;
    }
    if buf.len == 0 || buf.ndim <= 0 || buf.strides.is_null() || buf.shape.is_null() {
        return true;
    }
    let ndim = buf.ndim as usize;
    let mut expected = buf.itemsize;
    for d in (0..ndim).rev() {
        let dim = unsafe { *buf.shape.add(d) };
        let stride = unsafe { *buf.strides.add(d) };
        if dim <= 0 {
            return true;
        }
        if dim > 1 && stride != expected {
            return false;
        }
        expected = expected.saturating_mul(dim);
    }
    true
}

fn total_elements(buf: &ffi::Py_buffer) -> PyResult<usize> {
    if buf.ndim == 0 {
        return Ok(usize::from(buf.len > 0));
    }
    if buf.shape.is_null() {
        let item = buf.itemsize.max(1) as usize;
        return Ok((buf.len.max(0) as usize) / item);
    }
    let ndim = buf.ndim as usize;
    let mut total: usize = 1;
    for d in 0..ndim {
        let dim = unsafe { *buf.shape.add(d) };
        if dim < 0 {
            return Err(PyValueError::new_err("buffer shape contains negative dimension"));
        }
        if dim == 0 {
            return Ok(0);
        }
        total = total
            .checked_mul(dim as usize)
            .ok_or_else(|| PyValueError::new_err("buffer element count overflow"))?;
    }
    Ok(total)
}

#[inline]
fn is_raw_byte_blob(buf: &ffi::Py_buffer, fmt: ElemFmt, contig: bool) -> bool {
    fmt == ElemFmt::U8
        && buf.itemsize == 1
        && buf.ndim <= 1
        && contig
        && buf.suboffsets.is_null()
}

fn visit_buffer_elems(buf: &ffi::Py_buffer, total: usize, contig: bool, mut f: impl FnMut(*const u8)) {
    if total == 0 || buf.buf.is_null() {
        return;
    }
    let base = buf.buf as *const u8;
    if contig {
        let item = buf.itemsize as usize;
        for i in 0..total {
            unsafe { f(base.add(i * item)) };
        }
        return;
    }
    let ndim = buf.ndim as usize;
    let shape = unsafe { std::slice::from_raw_parts(buf.shape, ndim) };
    let strides = unsafe { std::slice::from_raw_parts(buf.strides, ndim) };
    let mut coords = vec![0isize; ndim];
    let mut byte_offset: isize = 0;
    for _ in 0..total {
        unsafe { f(base.offset(byte_offset)) };
        for d in (0..ndim).rev() {
            coords[d] += 1;
            byte_offset += strides[d];
            if coords[d] < shape[d] {
                break;
            }
            byte_offset -= coords[d] * strides[d];
            coords[d] = 0;
        }
    }
}

pub struct PyBufferGuard {
    buf: ffi::Py_buffer,
    active: bool,
}

impl PyBufferGuard {
    pub fn acquire_strided_ro(obj: &Bound<'_, PyAny>) -> PyResult<Self> {
        let mut buf: ffi::Py_buffer = unsafe { std::mem::zeroed() };
        let rc = unsafe {
            ffi::PyObject_GetBuffer(
                obj.as_ptr(),
                &mut buf,
                ffi::PyBUF_STRIDES | ffi::PyBUF_FORMAT,
            )
        };
        if rc != 0 {
            unsafe { ffi::PyErr_Clear() };
            buf = unsafe { std::mem::zeroed() };
            let rc2 = unsafe { ffi::PyObject_GetBuffer(obj.as_ptr(), &mut buf, ffi::PyBUF_SIMPLE) };
            if rc2 != 0 {
                return Err(PyErr::fetch(obj.py()));
            }
        }
        Ok(Self { buf, active: true })
    }

    pub fn raw(&self) -> &ffi::Py_buffer {
        &self.buf
    }

    pub fn as_bytes(&self) -> &[u8] {
        if self.buf.len <= 0 || self.buf.buf.is_null() {
            &[]
        } else {
            unsafe { std::slice::from_raw_parts(self.buf.buf as *const u8, self.buf.len as usize) }
        }
    }
}

impl Drop for PyBufferGuard {
    fn drop(&mut self) {
        if self.active {
            unsafe {
                ffi::PyBuffer_Release(&mut self.buf);
            }
            self.active = false;
        }
    }
}

fn check_min_elems(got: usize, min_elems: usize, label: &str) -> PyResult<()> {
    if got < min_elems {
        return Err(PyValueError::new_err(format!(
            "{label} buffer too small: {got} elements < {min_elems} required"
        )));
    }
    Ok(())
}

fn convert_buffer_data_to_f32(data: &BufferData) -> Vec<f32> {
    match data {
        BufferData::F32(v) => v.clone(),
        BufferData::F64(v) => v.iter().map(|&x| x as f32).collect(),
        BufferData::I32(v) => v.iter().map(|&x| x as f32).collect(),
        BufferData::U32(v) => v.iter().map(|&x| x as f32).collect(),
        BufferData::U8(v) => v.iter().map(|&x| x as f32).collect(),
        BufferData::Bool(v) => v.iter().map(|&x| f32::from(u8::from(x != 0))).collect(),
    }
}

fn convert_buffer_data_to_i32(data: &BufferData) -> Vec<i32> {
    match data {
        BufferData::F32(v) => v.iter().map(|&x| x as i32).collect(),
        BufferData::F64(v) => v.iter().map(|&x| x as i32).collect(),
        BufferData::I32(v) => v.clone(),
        BufferData::U32(v) => v.iter().map(|&x| x as i32).collect(),
        BufferData::U8(v) => v.iter().map(|&x| x as i32).collect(),
        BufferData::Bool(v) => v.iter().map(|&x| i32::from(x != 0)).collect(),
    }
}

fn convert_buffer_data_to_u32(data: &BufferData) -> Vec<u32> {
    match data {
        BufferData::F32(v) => v.iter().map(|&x| x as u32).collect(),
        BufferData::F64(v) => v.iter().map(|&x| x as u32).collect(),
        BufferData::I32(v) => v.iter().map(|&x| x as u32).collect(),
        BufferData::U32(v) => v.clone(),
        BufferData::U8(v) => v.iter().map(|&x| x as u32).collect(),
        BufferData::Bool(v) => v.iter().map(|&x| u32::from(x != 0)).collect(),
    }
}

fn convert_buffer_data_to_u8(data: &BufferData) -> Vec<u8> {
    match data {
        BufferData::F32(v) => v.iter().map(|&x| x.clamp(0.0, 255.0) as u8).collect(),
        BufferData::F64(v) => v.iter().map(|&x| x.clamp(0.0, 255.0) as u8).collect(),
        BufferData::I32(v) => v.iter().map(|&x| x.clamp(0, 255) as u8).collect(),
        BufferData::U32(v) => v.iter().map(|&x| x.min(255) as u8).collect(),
        BufferData::U8(v) => v.clone(),
        BufferData::Bool(v) => v.iter().map(|&x| u8::from(x != 0)).collect(),
    }
}

fn dtype_to_elem_fmt(dt: DType) -> ElemFmt {
    match dt {
        DType::F32 => ElemFmt::F32,
        DType::F64 => ElemFmt::F64,
        DType::I32 => ElemFmt::I32,
        DType::U32 => ElemFmt::U32,
        DType::U8 => ElemFmt::U8,
        DType::Bool => ElemFmt::Bool,
    }
}

fn convert_raw_ptr_to_dtype(ptr: *const u8, total: usize, src_dt: DType, dst_dt: DType) -> BufferData {
    let fmt = dtype_to_elem_fmt(src_dt);
    let item = src_dt.itemsize();
    let mut out = BufferData::with_capacity(dst_dt, total);
    match &mut out {
        BufferData::F32(v) => {
            for i in 0..total {
                v.push(unsafe { read_elem_as_f32(ptr.add(i * item), fmt, Endian::Native) });
            }
        }
        BufferData::F64(v) => {
            for i in 0..total {
                v.push(unsafe { read_elem_as_f64(ptr.add(i * item), fmt, Endian::Native) });
            }
        }
        BufferData::I32(v) => {
            for i in 0..total {
                v.push(unsafe { read_elem_as_i32(ptr.add(i * item), fmt, Endian::Native) });
            }
        }
        BufferData::U32(v) => {
            for i in 0..total {
                v.push(unsafe { read_elem_as_u32(ptr.add(i * item), fmt, Endian::Native) });
            }
        }
        BufferData::U8(v) => {
            for i in 0..total {
                v.push(unsafe { read_elem_as_u8(ptr.add(i * item), fmt, Endian::Native) });
            }
        }
        BufferData::Bool(v) => {
            for i in 0..total {
                v.push(unsafe { read_elem_as_bool(ptr.add(i * item), fmt, Endian::Native) });
            }
        }
    }
    out
}

fn convert_buffer_data_to_dtype(data: &BufferData, dst_dt: DType) -> BufferData {
    if data.dtype() == dst_dt {
        return data.clone();
    }
    match dst_dt {
        DType::F32 => BufferData::F32(convert_buffer_data_to_f32(data)),
        DType::I32 => BufferData::I32(convert_buffer_data_to_i32(data)),
        DType::U32 => BufferData::U32(convert_buffer_data_to_u32(data)),
        DType::U8 => BufferData::U8(convert_buffer_data_to_u8(data)),
        DType::F64 => BufferData::F64(match data {
            BufferData::F32(v) => v.iter().map(|&x| x as f64).collect(),
            BufferData::F64(v) => v.clone(),
            BufferData::I32(v) => v.iter().map(|&x| x as f64).collect(),
            BufferData::U32(v) => v.iter().map(|&x| x as f64).collect(),
            BufferData::U8(v) => v.iter().map(|&x| x as f64).collect(),
            BufferData::Bool(v) => v.iter().map(|&x| f64::from(u8::from(x != 0))).collect(),
        }),
        DType::Bool => BufferData::Bool(match data {
            BufferData::F32(v) => v.iter().map(|&x| u8::from(x != 0.0)).collect(),
            BufferData::F64(v) => v.iter().map(|&x| u8::from(x != 0.0)).collect(),
            BufferData::I32(v) => v.iter().map(|&x| u8::from(x != 0)).collect(),
            BufferData::U32(v) => v.iter().map(|&x| u8::from(x != 0)).collect(),
            BufferData::U8(v) | BufferData::Bool(v) => v.iter().map(|&x| u8::from(x != 0)).collect(),
        }),
    }
}

/// Typed read-only access to `f32` elements from `NativeBuffer`, `NativeArrayView`,
/// or any PEP 3118 `Buffer` (including NumPy `ndarray` of any dtype or stride).
pub fn with_f32_slice<R>(
    obj: &Bound<'_, PyAny>,
    min_elems: usize,
    label: &str,
    f: impl FnOnce(&[f32]) -> PyResult<R>,
) -> PyResult<R> {
    if let Ok(nb) = obj.cast::<NativeBuffer>() {
        let borrow = nb.borrow();
        if let BufferData::F32(ref v) = borrow.data {
            check_min_elems(v.len(), min_elems, label)?;
            return f(v);
        }
        let converted = convert_buffer_data_to_f32(&borrow.data);
        check_min_elems(converted.len(), min_elems, label)?;
        return f(&converted);
    }
    if let Ok(nv) = obj.cast::<NativeArrayView>() {
        let py = obj.py();
        let borrow = nv.borrow();
        let (ptr, rows, cols, _ndim, dt) = (borrow.resolve_fn)(&borrow.owner, py, borrow.field_id);
        let total = rows * cols;
        check_min_elems(total, min_elems, label)?;
        if dt == DType::F32 {
            let slice = if total == 0 || ptr.is_null() {
                &[]
            } else {
                unsafe { std::slice::from_raw_parts(ptr as *const f32, total) }
            };
            return f(slice);
        }
        let fmt = dtype_to_elem_fmt(dt);
        let item = dt.itemsize();
        let mut out = Vec::with_capacity(total);
        for i in 0..total {
            out.push(unsafe { read_elem_as_f32(ptr.add(i * item), fmt, Endian::Native) });
        }
        return f(&out);
    }
    let guard = PyBufferGuard::acquire_strided_ro(obj)?;
    let buf = guard.raw();
    let contig = is_c_contiguous(buf);
    let (endian, fmt) = parse_py_buffer_format(buf.format, buf.itemsize)?;
    if is_raw_byte_blob(buf, fmt, contig) {
        let bytes = guard.as_bytes();
        let n = bytes.len() / 4;
        check_min_elems(n, min_elems, label)?;
        if n == 0 {
            return f(&[]);
        }
        if (bytes.as_ptr() as usize).is_multiple_of(std::mem::align_of::<f32>()) {
            let slice = unsafe { std::slice::from_raw_parts(bytes.as_ptr() as *const f32, n) };
            return f(slice);
        }
        let mut aligned = vec![0.0f32; n];
        unsafe {
            ptr::copy_nonoverlapping(bytes.as_ptr(), aligned.as_mut_ptr() as *mut u8, n * 4);
        }
        return f(&aligned);
    }
    let total = total_elements(buf)?;
    check_min_elems(total, min_elems, label)?;
    if total == 0 {
        return f(&[]);
    }
    if contig
        && endian.is_native()
        && fmt == ElemFmt::F32
        && !buf.buf.is_null()
        && (buf.buf as usize).is_multiple_of(std::mem::align_of::<f32>())
    {
        let slice = unsafe { std::slice::from_raw_parts(buf.buf as *const f32, total) };
        return f(slice);
    }
    let mut out = Vec::with_capacity(total);
    visit_buffer_elems(buf, total, contig, |elem_ptr| {
        out.push(unsafe { read_elem_as_f32(elem_ptr, fmt, endian) });
    });
    f(&out)
}

/// Typed read-only access to `i32` elements from `NativeBuffer`, `NativeArrayView`,
/// or any PEP 3118 `Buffer` (including NumPy `ndarray` of any dtype or stride).
pub fn with_i32_slice<R>(
    obj: &Bound<'_, PyAny>,
    min_elems: usize,
    label: &str,
    f: impl FnOnce(&[i32]) -> PyResult<R>,
) -> PyResult<R> {
    if let Ok(nb) = obj.cast::<NativeBuffer>() {
        let borrow = nb.borrow();
        if let BufferData::I32(ref v) = borrow.data {
            check_min_elems(v.len(), min_elems, label)?;
            return f(v);
        }
        let converted = convert_buffer_data_to_i32(&borrow.data);
        check_min_elems(converted.len(), min_elems, label)?;
        return f(&converted);
    }
    if let Ok(nv) = obj.cast::<NativeArrayView>() {
        let py = obj.py();
        let borrow = nv.borrow();
        let (ptr, rows, cols, _ndim, dt) = (borrow.resolve_fn)(&borrow.owner, py, borrow.field_id);
        let total = rows * cols;
        check_min_elems(total, min_elems, label)?;
        if dt == DType::I32 {
            let slice = if total == 0 || ptr.is_null() {
                &[]
            } else {
                unsafe { std::slice::from_raw_parts(ptr as *const i32, total) }
            };
            return f(slice);
        }
        let fmt = dtype_to_elem_fmt(dt);
        let item = dt.itemsize();
        let mut out = Vec::with_capacity(total);
        for i in 0..total {
            out.push(unsafe { read_elem_as_i32(ptr.add(i * item), fmt, Endian::Native) });
        }
        return f(&out);
    }
    let guard = PyBufferGuard::acquire_strided_ro(obj)?;
    let buf = guard.raw();
    let contig = is_c_contiguous(buf);
    let (endian, fmt) = parse_py_buffer_format(buf.format, buf.itemsize)?;
    if is_raw_byte_blob(buf, fmt, contig) {
        let bytes = guard.as_bytes();
        let n = bytes.len() / 4;
        check_min_elems(n, min_elems, label)?;
        if n == 0 {
            return f(&[]);
        }
        if (bytes.as_ptr() as usize).is_multiple_of(std::mem::align_of::<i32>()) {
            let slice = unsafe { std::slice::from_raw_parts(bytes.as_ptr() as *const i32, n) };
            return f(slice);
        }
        let mut aligned = vec![0i32; n];
        unsafe {
            ptr::copy_nonoverlapping(bytes.as_ptr(), aligned.as_mut_ptr() as *mut u8, n * 4);
        }
        return f(&aligned);
    }
    let total = total_elements(buf)?;
    check_min_elems(total, min_elems, label)?;
    if total == 0 {
        return f(&[]);
    }
    if contig
        && endian.is_native()
        && fmt == ElemFmt::I32
        && !buf.buf.is_null()
        && (buf.buf as usize).is_multiple_of(std::mem::align_of::<i32>())
    {
        let slice = unsafe { std::slice::from_raw_parts(buf.buf as *const i32, total) };
        return f(slice);
    }
    let mut out = Vec::with_capacity(total);
    visit_buffer_elems(buf, total, contig, |elem_ptr| {
        out.push(unsafe { read_elem_as_i32(elem_ptr, fmt, endian) });
    });
    f(&out)
}

/// Typed read-only access to `u32` elements from `NativeBuffer`, `NativeArrayView`,
/// or any PEP 3118 `Buffer` (including NumPy `ndarray` of any dtype or stride).
pub fn with_u32_slice<R>(
    obj: &Bound<'_, PyAny>,
    min_elems: usize,
    label: &str,
    f: impl FnOnce(&[u32]) -> PyResult<R>,
) -> PyResult<R> {
    if let Ok(nb) = obj.cast::<NativeBuffer>() {
        let borrow = nb.borrow();
        if let BufferData::U32(ref v) = borrow.data {
            check_min_elems(v.len(), min_elems, label)?;
            return f(v);
        }
        let converted = convert_buffer_data_to_u32(&borrow.data);
        check_min_elems(converted.len(), min_elems, label)?;
        return f(&converted);
    }
    if let Ok(nv) = obj.cast::<NativeArrayView>() {
        let py = obj.py();
        let borrow = nv.borrow();
        let (ptr, rows, cols, _ndim, dt) = (borrow.resolve_fn)(&borrow.owner, py, borrow.field_id);
        let total = rows * cols;
        check_min_elems(total, min_elems, label)?;
        if dt == DType::U32 {
            let slice = if total == 0 || ptr.is_null() {
                &[]
            } else {
                unsafe { std::slice::from_raw_parts(ptr as *const u32, total) }
            };
            return f(slice);
        }
        let fmt = dtype_to_elem_fmt(dt);
        let item = dt.itemsize();
        let mut out = Vec::with_capacity(total);
        for i in 0..total {
            out.push(unsafe { read_elem_as_u32(ptr.add(i * item), fmt, Endian::Native) });
        }
        return f(&out);
    }
    let guard = PyBufferGuard::acquire_strided_ro(obj)?;
    let buf = guard.raw();
    let contig = is_c_contiguous(buf);
    let (endian, fmt) = parse_py_buffer_format(buf.format, buf.itemsize)?;
    if is_raw_byte_blob(buf, fmt, contig) {
        let bytes = guard.as_bytes();
        let n = bytes.len() / 4;
        check_min_elems(n, min_elems, label)?;
        if n == 0 {
            return f(&[]);
        }
        if (bytes.as_ptr() as usize).is_multiple_of(std::mem::align_of::<u32>()) {
            let slice = unsafe { std::slice::from_raw_parts(bytes.as_ptr() as *const u32, n) };
            return f(slice);
        }
        let mut aligned = vec![0u32; n];
        unsafe {
            ptr::copy_nonoverlapping(bytes.as_ptr(), aligned.as_mut_ptr() as *mut u8, n * 4);
        }
        return f(&aligned);
    }
    let total = total_elements(buf)?;
    check_min_elems(total, min_elems, label)?;
    if total == 0 {
        return f(&[]);
    }
    if contig
        && endian.is_native()
        && fmt == ElemFmt::U32
        && !buf.buf.is_null()
        && (buf.buf as usize).is_multiple_of(std::mem::align_of::<u32>())
    {
        let slice = unsafe { std::slice::from_raw_parts(buf.buf as *const u32, total) };
        return f(slice);
    }
    let mut out = Vec::with_capacity(total);
    visit_buffer_elems(buf, total, contig, |elem_ptr| {
        out.push(unsafe { read_elem_as_u32(elem_ptr, fmt, endian) });
    });
    f(&out)
}

/// Typed read-only access to `u8` elements from `NativeBuffer`, `NativeArrayView`,
/// or any PEP 3118 `Buffer` (including NumPy `ndarray` of any dtype or stride).
pub fn with_u8_slice<R>(
    obj: &Bound<'_, PyAny>,
    min_elems: usize,
    label: &str,
    f: impl FnOnce(&[u8]) -> PyResult<R>,
) -> PyResult<R> {
    if let Ok(nb) = obj.cast::<NativeBuffer>() {
        let borrow = nb.borrow();
        match &borrow.data {
            BufferData::U8(v) | BufferData::Bool(v) => {
                check_min_elems(v.len(), min_elems, label)?;
                return f(v);
            }
            other => {
                let converted = convert_buffer_data_to_u8(other);
                check_min_elems(converted.len(), min_elems, label)?;
                return f(&converted);
            }
        }
    }
    if let Ok(nv) = obj.cast::<NativeArrayView>() {
        let py = obj.py();
        let borrow = nv.borrow();
        let (ptr, rows, cols, _ndim, dt) = (borrow.resolve_fn)(&borrow.owner, py, borrow.field_id);
        let total = rows * cols;
        check_min_elems(total, min_elems, label)?;
        if dt == DType::U8 || dt == DType::Bool {
            let slice = if total == 0 || ptr.is_null() {
                &[]
            } else {
                unsafe { std::slice::from_raw_parts(ptr, total) }
            };
            return f(slice);
        }
        let fmt = dtype_to_elem_fmt(dt);
        let item = dt.itemsize();
        let mut out = Vec::with_capacity(total);
        for i in 0..total {
            out.push(unsafe { read_elem_as_u8(ptr.add(i * item), fmt, Endian::Native) });
        }
        return f(&out);
    }
    let guard = PyBufferGuard::acquire_strided_ro(obj)?;
    let buf = guard.raw();
    let contig = is_c_contiguous(buf);
    let (endian, fmt) = parse_py_buffer_format(buf.format, buf.itemsize)?;
    let total = total_elements(buf)?;
    check_min_elems(total, min_elems, label)?;
    if total == 0 {
        return f(&[]);
    }
    if contig && (fmt == ElemFmt::U8 || fmt == ElemFmt::Bool) && !buf.buf.is_null() {
        let slice = unsafe { std::slice::from_raw_parts(buf.buf as *const u8, total) };
        return f(slice);
    }
    let mut out = Vec::with_capacity(total);
    visit_buffer_elems(buf, total, contig, |elem_ptr| {
        out.push(unsafe { read_elem_as_u8(elem_ptr, fmt, endian) });
    });
    f(&out)
}

// ---------------------------------------------------------------------------
// NativeBuffer (1 polymorphic class for all dtypes)
// ---------------------------------------------------------------------------

#[pyclass(unsendable)]
pub struct NativeBuffer {
    pub(crate) data: BufferData,
    pub(crate) rows: usize,
    pub(crate) cols: usize,
    pub(crate) ndim: usize,
    pub(crate) readonly: bool,
    pub(crate) buffer_exports: usize,
    pub(crate) buf_shape: [isize; 2],
    pub(crate) buf_strides: [isize; 2],
}

impl NativeBuffer {
    pub fn new_raw(data: BufferData, rows: usize, cols: usize, ndim: usize) -> Self {
        Self {
            data,
            rows,
            cols,
            ndim,
            readonly: false,
            buffer_exports: 0,
            buf_shape: [rows as isize, cols as isize],
            buf_strides: [0, 0],
        }
    }

    pub fn from_i32_vec(v: Vec<i32>) -> Self {
        let len = v.len();
        Self::new_raw(BufferData::I32(v), len, 1, 1)
    }

    pub fn from_i32_2d(v: Vec<i32>, rows: usize, cols: usize) -> Self {
        Self::new_raw(BufferData::I32(v), rows, cols, 2)
    }

    pub fn from_f32_vec(v: Vec<f32>, rows: usize, cols: usize, ndim: usize) -> Self {
        Self::new_raw(BufferData::F32(v), rows, cols, ndim)
    }

    fn ensure_writable(&self) -> PyResult<()> {
        if self.readonly {
            Err(PyValueError::new_err("NativeBuffer is read-only (frozen)"))
        } else {
            Ok(())
        }
    }

    fn ensure_resizable(&self) -> PyResult<()> {
        self.ensure_writable()?;
        if self.buffer_exports > 0 {
            return Err(PyBufferError::new_err(
                "cannot resize NativeBuffer while buffer views are exported",
            ));
        }
        Ok(())
    }

    fn read_row(&self, py: Python<'_>, row: usize) -> PyResult<Py<PyAny>> {
        if self.ndim == 1 {
            self.data.read_scalar(py, row)
        } else {
            let base = row * self.cols;
            let mut items = Vec::with_capacity(self.cols);
            for c in 0..self.cols {
                items.push(self.data.read_scalar(py, base + c)?);
            }
            Ok(PyTuple::new(py, items)?.into_any().unbind())
        }
    }

    fn write_row(&mut self, row: usize, val: &Bound<'_, PyAny>) -> PyResult<()> {
        if self.ndim == 1 {
            self.data.write_scalar(row, val)
        } else {
            let base = row * self.cols;
            for c in 0..self.cols {
                let elem = val.get_item(c)?;
                self.data.write_scalar(base + c, &elem)?;
            }
            Ok(())
        }
    }

    pub(crate) fn as_f32_mut(&mut self) -> PyResult<&mut [f32]> {
        self.ensure_writable()?;
        let dt_name = self.data.dtype().name();
        match &mut self.data {
            BufferData::F32(v) => Ok(v.as_mut_slice()),
            _ => Err(PyTypeError::new_err(format!(
                "expected f32 NativeBuffer, got {dt_name}"
            ))),
        }
    }
}

#[pymethods]
impl NativeBuffer {
    #[new]
    #[pyo3(signature = (dtype, shape, fill=None))]
    fn new(dtype: &str, shape: &Bound<'_, PyAny>, fill: Option<&Bound<'_, PyAny>>) -> PyResult<Self> {
        let dt = DType::parse(dtype)?;
        let (rows, cols, ndim) = parse_shape(shape)?;
        let total = rows
            .checked_mul(cols)
            .ok_or_else(|| PyValueError::new_err("NativeBuffer shape overflow"))?;
        let data = match fill {
            Some(v) => BufferData::full(dt, total, v)?,
            None => BufferData::zeros(dt, total),
        };
        Ok(Self::new_raw(data, rows, cols, ndim))
    }

    #[staticmethod]
    fn zeros(dtype: &str, shape: &Bound<'_, PyAny>) -> PyResult<Self> {
        Self::new(dtype, shape, None)
    }

    #[staticmethod]
    fn full(dtype: &str, shape: &Bound<'_, PyAny>, value: &Bound<'_, PyAny>) -> PyResult<Self> {
        Self::new(dtype, shape, Some(value))
    }

    #[staticmethod]
    #[pyo3(signature = (dtype, cols=1, capacity=64))]
    fn empty_resizable(dtype: &str, cols: usize, capacity: usize) -> PyResult<Self> {
        let dt = DType::parse(dtype)?;
        if cols == 0 {
            return Err(PyValueError::new_err("cols must be >= 1"));
        }
        let ndim = if cols == 1 { 1 } else { 2 };
        let cap_elems = capacity.saturating_mul(cols);
        Ok(Self::new_raw(BufferData::with_capacity(dt, cap_elems), 0, cols, ndim))
    }

    #[staticmethod]
    #[pyo3(signature = (dtype, data, cols=None))]
    fn from_sequence(
        dtype: &str,
        data: &Bound<'_, PyAny>,
        cols: Option<usize>,
    ) -> PyResult<Self> {
        let dt = DType::parse(dtype)?;
        let n = data.len()?;
        let (actual_cols, ndim) = match cols {
            Some(0) => return Err(PyValueError::new_err("cols must be >= 1")),
            Some(c) => (c, if c == 1 { 1 } else { 2 }),
            None => (1, 1),
        };
        let total = n
            .checked_mul(actual_cols)
            .ok_or_else(|| PyValueError::new_err("NativeBuffer size overflow"))?;
        let mut buf = BufferData::zeros(dt, total);
        if ndim == 1 {
            for (i, item) in data.try_iter()?.enumerate() {
                if i >= n {
                    break;
                }
                buf.write_scalar(i, &item?)?;
            }
        } else {
            for (r, row_obj) in data.try_iter()?.enumerate() {
                if r >= n {
                    break;
                }
                let row = row_obj?;
                let base = r * actual_cols;
                for c in 0..actual_cols {
                    let elem = row.get_item(c)?;
                    buf.write_scalar(base + c, &elem)?;
                }
            }
        }
        Ok(Self::new_raw(buf, n, actual_cols, ndim))
    }

    #[staticmethod]
    #[pyo3(signature = (dtype, obj, cols=None))]
    fn from_buffer(
        dtype: &str,
        obj: &Bound<'_, PyAny>,
        cols: Option<usize>,
    ) -> PyResult<Self> {
        let dt = DType::parse(dtype)?;
        let (data, src_shape_2d) = if let Ok(nb) = obj.cast::<NativeBuffer>() {
            let borrow = nb.borrow();
            let d = convert_buffer_data_to_dtype(&borrow.data, dt);
            let s2d = if borrow.ndim == 2 {
                Some((borrow.rows, borrow.cols))
            } else {
                None
            };
            (d, s2d)
        } else if let Ok(nv) = obj.cast::<NativeArrayView>() {
            let py = obj.py();
            let borrow = nv.borrow();
            let (ptr, rows, nv_cols, ndim, src_dt) =
                (borrow.resolve_fn)(&borrow.owner, py, borrow.field_id);
            let total = rows * nv_cols;
            let d = convert_raw_ptr_to_dtype(ptr, total, src_dt, dt);
            let s2d = if ndim == 2 {
                Some((rows, nv_cols))
            } else {
                None
            };
            (d, s2d)
        } else {
            let guard = PyBufferGuard::acquire_strided_ro(obj)?;
            let buf = guard.raw();
            let contig = is_c_contiguous(buf);
            let (endian, fmt) = parse_py_buffer_format(buf.format, buf.itemsize)?;
            if is_raw_byte_blob(buf, fmt, contig) && dt != DType::U8 {
                (BufferData::from_raw_bytes(dt, guard.as_bytes())?, None)
            } else {
                let total = total_elements(buf)?;
                let mut d = BufferData::with_capacity(dt, total);
                match &mut d {
                    BufferData::F32(v) => {
                        visit_buffer_elems(buf, total, contig, |ep| {
                            v.push(unsafe { read_elem_as_f32(ep, fmt, endian) });
                        });
                    }
                    BufferData::F64(v) => {
                        visit_buffer_elems(buf, total, contig, |ep| {
                            v.push(unsafe { read_elem_as_f64(ep, fmt, endian) });
                        });
                    }
                    BufferData::I32(v) => {
                        visit_buffer_elems(buf, total, contig, |ep| {
                            v.push(unsafe { read_elem_as_i32(ep, fmt, endian) });
                        });
                    }
                    BufferData::U32(v) => {
                        visit_buffer_elems(buf, total, contig, |ep| {
                            v.push(unsafe { read_elem_as_u32(ep, fmt, endian) });
                        });
                    }
                    BufferData::U8(v) => {
                        visit_buffer_elems(buf, total, contig, |ep| {
                            v.push(unsafe { read_elem_as_u8(ep, fmt, endian) });
                        });
                    }
                    BufferData::Bool(v) => {
                        visit_buffer_elems(buf, total, contig, |ep| {
                            v.push(unsafe { read_elem_as_bool(ep, fmt, endian) });
                        });
                    }
                }
                let s2d = if buf.ndim == 2 && !buf.shape.is_null() {
                    let r = unsafe { *buf.shape.add(0) };
                    let c = unsafe { *buf.shape.add(1) };
                    if r >= 0 && c > 0 {
                        Some((r as usize, c as usize))
                    } else {
                        None
                    }
                } else {
                    None
                };
                (d, s2d)
            }
        };
        let total = data.len_elems();
        let (rows, actual_cols, ndim) = match cols {
            Some(0) => return Err(PyValueError::new_err("cols must be >= 1")),
            Some(c) => {
                if !total.is_multiple_of(c) {
                    return Err(PyValueError::new_err(format!(
                        "element count {total} is not divisible by cols {c}"
                    )));
                }
                (total / c, c, if c == 1 { 1 } else { 2 })
            }
            None => match src_shape_2d {
                Some((r, c)) => (r, c, 2),
                None => (total, 1, 1),
            },
        };
        Ok(Self::new_raw(data, rows, actual_cols, ndim))
    }

    #[getter]
    fn dtype(&self) -> &'static str {
        self.data.dtype().name()
    }

    #[getter]
    fn shape(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        if self.ndim == 1 {
            Ok((self.rows,).into_pyobject(py)?.into_any().unbind())
        } else {
            Ok((self.rows, self.cols).into_pyobject(py)?.into_any().unbind())
        }
    }

    #[getter]
    fn ndim(&self) -> usize {
        self.ndim
    }

    #[getter]
    fn rows(&self) -> usize {
        self.rows
    }

    #[getter]
    fn cols(&self) -> usize {
        self.cols
    }

    #[getter]
    fn size(&self) -> usize {
        self.data.len_elems()
    }

    #[getter]
    fn nbytes(&self) -> usize {
        self.data.nbytes()
    }

    #[getter]
    fn readonly(&self) -> bool {
        self.readonly
    }

    fn freeze(slf: Py<Self>, py: Python<'_>) -> Py<Self> {
        slf.borrow_mut(py).readonly = true;
        slf
    }

    fn copy(&self) -> Self {
        Self::new_raw(self.data.clone(), self.rows, self.cols, self.ndim)
    }

    fn clear(&mut self) -> PyResult<()> {
        self.ensure_resizable()?;
        self.data.clear();
        self.rows = 0;
        Ok(())
    }

    fn resize_rows(&mut self, new_rows: usize) -> PyResult<()> {
        self.ensure_resizable()?;
        let new_len = new_rows
            .checked_mul(self.cols)
            .ok_or_else(|| PyValueError::new_err("resize_rows overflow"))?;
        self.data.resize_elems(new_len);
        self.rows = new_rows;
        Ok(())
    }

    fn slice_rows(&self, start: isize, stop: isize) -> PyResult<Self> {
        let len = self.rows as isize;
        let s = if start < 0 { (start + len).max(0) } else { start.min(len) } as usize;
        let e = if stop < 0 { (stop + len).max(0) } else { stop.min(len) } as usize;
        let (s, e) = if e < s { (s, s) } else { (s, e) };
        let data = self.data.slice_elems(s * self.cols, e * self.cols);
        Ok(Self::new_raw(data, e - s, self.cols, self.ndim))
    }

    fn concat_rows(&self, other: &NativeBuffer) -> PyResult<Self> {
        if self.cols != other.cols || self.ndim != other.ndim {
            return Err(PyValueError::new_err(
                "concat_rows requires matching ndim and cols",
            ));
        }
        let data = self.data.concat(&other.data)?;
        Ok(Self::new_raw(data, self.rows + other.rows, self.cols, self.ndim))
    }

    fn push_1(&mut self, val: &Bound<'_, PyAny>) -> PyResult<()> {
        self.ensure_resizable()?;
        if self.cols != 1 {
            return Err(PyValueError::new_err("push_1 requires cols == 1"));
        }
        match &mut self.data {
            BufferData::F32(v) => v.push(val.extract::<f32>()?),
            BufferData::F64(v) => v.push(val.extract::<f64>()?),
            BufferData::I32(v) => v.push(val.extract::<i32>()?),
            BufferData::U32(v) => v.push(val.extract::<u32>()?),
            BufferData::U8(v) => v.push(val.extract::<u8>()?),
            BufferData::Bool(v) => v.push(u8::from(val.is_truthy()?)),
        }
        self.rows += 1;
        Ok(())
    }

    fn push_2(&mut self, a: f32, b: f32) -> PyResult<()> {
        self.ensure_resizable()?;
        if self.cols != 2 {
            return Err(PyValueError::new_err("push_2 requires cols == 2"));
        }
        match &mut self.data {
            BufferData::F32(v) => {
                v.push(a);
                v.push(b);
            }
            BufferData::F64(v) => {
                v.push(a as f64);
                v.push(b as f64);
            }
            _ => return Err(PyTypeError::new_err("push_2 requires float buffer")),
        }
        self.rows += 1;
        Ok(())
    }

    fn push_4(&mut self, a: f32, b: f32, c: f32, d: f32) -> PyResult<()> {
        self.ensure_resizable()?;
        if self.cols != 4 {
            return Err(PyValueError::new_err("push_4 requires cols == 4"));
        }
        match &mut self.data {
            BufferData::F32(v) => {
                v.push(a);
                v.push(b);
                v.push(c);
                v.push(d);
            }
            BufferData::F64(v) => {
                v.push(a as f64);
                v.push(b as f64);
                v.push(c as f64);
                v.push(d as f64);
            }
            _ => return Err(PyTypeError::new_err("push_4 requires float buffer")),
        }
        self.rows += 1;
        Ok(())
    }

    fn set_row_2(&mut self, row: isize, a: f32, b: f32) -> PyResult<()> {
        self.ensure_writable()?;
        if self.cols != 2 {
            return Err(PyValueError::new_err("set_row_2 requires cols == 2"));
        }
        let r = normalize_index(row, self.rows)?;
        let base = r * 2;
        match &mut self.data {
            BufferData::F32(v) => {
                v[base] = a;
                v[base + 1] = b;
            }
            BufferData::F64(v) => {
                v[base] = a as f64;
                v[base + 1] = b as f64;
            }
            _ => return Err(PyTypeError::new_err("set_row_2 requires float buffer")),
        }
        Ok(())
    }

    fn set_row_4_u8(&mut self, row: isize, a: u8, b: u8, c: u8, d: u8) -> PyResult<()> {
        self.ensure_writable()?;
        if self.cols != 4 {
            return Err(PyValueError::new_err("set_row_4_u8 requires cols == 4"));
        }
        let r = normalize_index(row, self.rows)?;
        let base = r * 4;
        match &mut self.data {
            BufferData::U8(v) => {
                v[base] = a;
                v[base + 1] = b;
                v[base + 2] = c;
                v[base + 3] = d;
                Ok(())
            }
            _ => Err(PyTypeError::new_err("set_row_4_u8 requires u8 buffer")),
        }
    }

    fn get_2d(&self, py: Python<'_>, row: isize, col: isize) -> PyResult<Py<PyAny>> {
        let r = normalize_index(row, self.rows)?;
        let c = normalize_index(col, self.cols)?;
        self.data.read_scalar(py, r * self.cols + c)
    }

    fn set_2d(&mut self, row: isize, col: isize, value: &Bound<'_, PyAny>) -> PyResult<()> {
        self.ensure_writable()?;
        let r = normalize_index(row, self.rows)?;
        let c = normalize_index(col, self.cols)?;
        self.data.write_scalar(r * self.cols + c, value)
    }

    /// General-purpose 2D position integration + AABB clamp with velocity reflection.
    fn clamp_reflect_2d(
        &mut self,
        vel: &mut NativeBuffer,
        min_x: f32,
        max_x: f32,
        min_y: f32,
        max_y: f32,
    ) -> PyResult<()> {
        if self.cols != 2 || vel.cols != 2 || self.rows != vel.rows {
            return Err(PyValueError::new_err(
                "clamp_reflect_2d requires matching (N, 2) f32 buffers",
            ));
        }
        let n = self.rows;
        let pos = self.as_f32_mut()?;
        let v = vel.as_f32_mut()?;
        for i in 0..n {
            let ix = i * 2;
            let iy = ix + 1;
            let mut px = pos[ix] + v[ix];
            let mut py = pos[iy] + v[iy];
            let mut vx = v[ix];
            let mut vy = v[iy];
            if px < min_x {
                px = min_x;
                vx = vx.abs();
            } else if px > max_x {
                px = max_x;
                vx = -vx.abs();
            }
            if py < min_y {
                py = min_y;
                vy = vy.abs();
            } else if py > max_y {
                py = max_y;
                vy = -vy.abs();
            }
            pos[ix] = px;
            pos[iy] = py;
            v[ix] = vx;
            v[iy] = vy;
        }
        Ok(())
    }

    fn __len__(&self) -> usize {
        self.rows
    }

    fn __getitem__(&self, py: Python<'_>, key: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        if let Ok(idx) = key.extract::<isize>() {
            let r = normalize_index(idx, self.rows)?;
            return self.read_row(py, r);
        }
        if let Ok(tup) = key.cast::<PyTuple>() {
            if self.ndim == 2 && tup.len() == 2 {
                let r = normalize_index(tup.get_item(0)?.extract::<isize>()?, self.rows)?;
                let c = normalize_index(tup.get_item(1)?.extract::<isize>()?, self.cols)?;
                return self.data.read_scalar(py, r * self.cols + c);
            }
            return Err(PyIndexError::new_err("invalid tuple index for NativeBuffer"));
        }
        if let Ok(sl) = key.cast::<PySlice>() {
            let indices = sl.indices(self.rows as isize)?;
            if indices.step == 1 {
                let s = indices.start.max(0) as usize;
                let e = indices.stop.max(s as isize) as usize;
                let data = self.data.slice_elems(s * self.cols, e * self.cols);
                let out = Self::new_raw(data, e - s, self.cols, self.ndim);
                return Ok(Py::new(py, out)?.into_any());
            }
            let out_rows = indices.slicelength;
            let mut out = BufferData::zeros(self.data.dtype(), out_rows * self.cols);
            let mut cur = indices.start;
            for i in 0..out_rows {
                let src_base = (cur as usize) * self.cols;
                let dst_base = i * self.cols;
                let item = self.data.dtype().itemsize();
                let byte_len = self.cols * item;
                let src_bytes = self.data.as_bytes();
                unsafe {
                    ptr::copy_nonoverlapping(
                        src_bytes.as_ptr().add(src_base * item),
                        (out.as_mut_ptr() as *mut u8).add(dst_base * item),
                        byte_len,
                    );
                }
                cur += indices.step;
            }
            let nb = Self::new_raw(out, out_rows, self.cols, self.ndim);
            return Ok(Py::new(py, nb)?.into_any());
        }
        Err(PyTypeError::new_err(
            "NativeBuffer indices must be int, (row, col), or slice",
        ))
    }

    fn __setitem__(&mut self, key: &Bound<'_, PyAny>, val: &Bound<'_, PyAny>) -> PyResult<()> {
        self.ensure_writable()?;
        if let Ok(idx) = key.extract::<isize>() {
            let r = normalize_index(idx, self.rows)?;
            return self.write_row(r, val);
        }
        if let Ok(tup) = key.cast::<PyTuple>() {
            if self.ndim == 2 && tup.len() == 2 {
                let r = normalize_index(tup.get_item(0)?.extract::<isize>()?, self.rows)?;
                let c = normalize_index(tup.get_item(1)?.extract::<isize>()?, self.cols)?;
                return self.data.write_scalar(r * self.cols + c, val);
            }
            return Err(PyIndexError::new_err("invalid tuple index for NativeBuffer"));
        }
        if let Ok(sl) = key.cast::<PySlice>() {
            let indices = sl.indices(self.rows as isize)?;
            let mut cur = indices.start;
            for _ in 0..indices.slicelength {
                self.write_row(cur as usize, val)?;
                cur += indices.step;
            }
            return Ok(());
        }
        Err(PyTypeError::new_err(
            "NativeBuffer indices must be int, (row, col), or slice",
        ))
    }

    fn __iter__(slf: Py<Self>) -> NativeBufferIter {
        NativeBufferIter { buf: slf, pos: 0 }
    }

    fn __repr__(&self) -> String {
        if self.ndim == 1 {
            format!(
                "NativeBuffer(dtype='{}', shape=({},), readonly={})",
                self.data.dtype().name(),
                self.rows,
                self.readonly
            )
        } else {
            format!(
                "NativeBuffer(dtype='{}', shape=({}, {}), readonly={})",
                self.data.dtype().name(),
                self.rows,
                self.cols,
                self.readonly
            )
        }
    }

    unsafe fn __getbuffer__(
        mut slf: PyRefMut<'_, Self>,
        view: *mut ffi::Py_buffer,
        flags: c_int,
    ) -> PyResult<()> {
        let obj_ptr = slf.as_ptr();
        let total_bytes = slf.data.nbytes();
        let dt = slf.data.dtype();
        let readonly = slf.readonly;
        let ndim = slf.ndim;
        let rows = slf.rows;
        let cols = slf.cols;
        let ptr = slf.data.as_mut_ptr();
        let mut shape = slf.buf_shape;
        let mut strides = slf.buf_strides;
        unsafe {
            fill_py_buffer(
                view,
                obj_ptr,
                ptr,
                total_bytes,
                dt.itemsize(),
                dt.format_cstr(),
                readonly,
                ndim,
                &mut shape,
                &mut strides,
                rows,
                cols,
                flags,
            )?;
        }
        slf.buf_shape = shape;
        slf.buf_strides = strides;
        unsafe {
            if !(*view).shape.is_null() {
                (*view).shape = slf.buf_shape.as_mut_ptr();
            }
            if !(*view).strides.is_null() {
                (*view).strides = slf.buf_strides.as_mut_ptr();
            }
        }
        slf.buffer_exports += 1;
        Ok(())
    }

    unsafe fn __releasebuffer__(mut slf: PyRefMut<'_, Self>, _view: *mut ffi::Py_buffer) {
        if slf.buffer_exports > 0 {
            slf.buffer_exports -= 1;
        }
    }
}

#[pyclass(unsendable)]
pub struct NativeBufferIter {
    buf: Py<NativeBuffer>,
    pos: usize,
}

#[pymethods]
impl NativeBufferIter {
    fn __iter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    fn __next__(&mut self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        let borrow = self.buf.borrow(py);
        if self.pos >= borrow.rows {
            return Err(PyStopIteration::new_err(()));
        }
        let val = borrow.read_row(py, self.pos)?;
        self.pos += 1;
        Ok(val)
    }
}

// ---------------------------------------------------------------------------
// Shared read-only NativeArrayView (zero-copy view over owner SoA column)
// ---------------------------------------------------------------------------

pub type ResolveViewFn = fn(&Py<PyAny>, Python<'_>, usize) -> (*const u8, usize, usize, usize, DType);
pub type ExportDeltaFn = fn(&Py<PyAny>, Python<'_>, isize);

#[pyclass(unsendable)]
pub struct NativeArrayView {
    owner: Py<PyAny>,
    field_id: usize,
    resolve_fn: ResolveViewFn,
    export_delta_fn: ExportDeltaFn,
    buf_shape: [isize; 2],
    buf_strides: [isize; 2],
}

impl NativeArrayView {
    pub fn new(
        owner: Py<PyAny>,
        field_id: usize,
        resolve_fn: ResolveViewFn,
        export_delta_fn: ExportDeltaFn,
    ) -> Self {
        Self {
            owner,
            field_id,
            resolve_fn,
            export_delta_fn,
            buf_shape: [0, 0],
            buf_strides: [0, 0],
        }
    }

    fn read_elem(&self, py: Python<'_>, ptr: *const u8, dt: DType, idx: usize) -> PyResult<Py<PyAny>> {
        unsafe {
            match dt {
                DType::F32 => {
                    let v = *(ptr as *const f32).add(idx);
                    Ok(v.into_pyobject(py)?.into_any().unbind())
                }
                DType::F64 => {
                    let v = *(ptr as *const f64).add(idx);
                    Ok(v.into_pyobject(py)?.into_any().unbind())
                }
                DType::I32 => {
                    let v = *(ptr as *const i32).add(idx);
                    Ok(v.into_pyobject(py)?.into_any().unbind())
                }
                DType::U32 => {
                    let v = *(ptr as *const u32).add(idx);
                    Ok(v.into_pyobject(py)?.into_any().unbind())
                }
                DType::U8 => {
                    let v = *ptr.add(idx);
                    Ok(v.into_pyobject(py)?.into_any().unbind())
                }
                DType::Bool => {
                    let v = *ptr.add(idx) != 0;
                    Ok(v.into_pyobject(py)?.to_owned().into_any().unbind())
                }
            }
        }
    }

    fn read_row(&self, py: Python<'_>, ptr: *const u8, rows: usize, cols: usize, ndim: usize, dt: DType, row: isize) -> PyResult<Py<PyAny>> {
        let r = normalize_index(row, rows)?;
        if ndim == 1 {
            self.read_elem(py, ptr, dt, r)
        } else {
            let base = r * cols;
            let mut items = Vec::with_capacity(cols);
            for c in 0..cols {
                items.push(self.read_elem(py, ptr, dt, base + c)?);
            }
            Ok(PyTuple::new(py, items)?.into_any().unbind())
        }
    }
}

#[pymethods]
impl NativeArrayView {
    #[getter]
    fn dtype(&self, py: Python<'_>) -> &'static str {
        let (_, _, _, _, dt) = (self.resolve_fn)(&self.owner, py, self.field_id);
        dt.name()
    }

    #[getter]
    fn shape(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        let (_, rows, cols, ndim, _) = (self.resolve_fn)(&self.owner, py, self.field_id);
        if ndim == 1 {
            Ok((rows,).into_pyobject(py)?.into_any().unbind())
        } else {
            Ok((rows, cols).into_pyobject(py)?.into_any().unbind())
        }
    }

    #[getter]
    fn ndim(&self, py: Python<'_>) -> usize {
        let (_, _, _, ndim, _) = (self.resolve_fn)(&self.owner, py, self.field_id);
        ndim
    }

    #[getter]
    fn rows(&self, py: Python<'_>) -> usize {
        let (_, rows, _, _, _) = (self.resolve_fn)(&self.owner, py, self.field_id);
        rows
    }

    #[getter]
    fn cols(&self, py: Python<'_>) -> usize {
        let (_, _, cols, _, _) = (self.resolve_fn)(&self.owner, py, self.field_id);
        cols
    }

    #[getter]
    fn size(&self, py: Python<'_>) -> usize {
        let (_, rows, cols, _, _) = (self.resolve_fn)(&self.owner, py, self.field_id);
        rows * cols
    }

    #[getter]
    fn nbytes(&self, py: Python<'_>) -> usize {
        let (_, rows, cols, _, dt) = (self.resolve_fn)(&self.owner, py, self.field_id);
        rows * cols * dt.itemsize()
    }

    #[getter]
    fn readonly(&self) -> bool {
        true
    }

    fn __len__(&self, py: Python<'_>) -> usize {
        let (_, rows, _, _, _) = (self.resolve_fn)(&self.owner, py, self.field_id);
        rows
    }

    fn __getitem__(&self, py: Python<'_>, key: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        let (ptr, rows, cols, ndim, dt) = (self.resolve_fn)(&self.owner, py, self.field_id);
        if ptr.is_null() {
            return Err(PyRuntimeError::new_err("NativeArrayView owner is unavailable"));
        }
        if let Ok(idx) = key.extract::<isize>() {
            return self.read_row(py, ptr, rows, cols, ndim, dt, idx);
        }
        if let Ok(tup) = key.cast::<PyTuple>() {
            if ndim == 2 && tup.len() == 2 {
                let r = normalize_index(tup.get_item(0)?.extract::<isize>()?, rows)?;
                let c = normalize_index(tup.get_item(1)?.extract::<isize>()?, cols)?;
                return self.read_elem(py, ptr, dt, r * cols + c);
            }
            return Err(PyIndexError::new_err("invalid tuple index for NativeArrayView"));
        }
        if let Ok(sl) = key.cast::<PySlice>() {
            let indices = sl.indices(rows as isize)?;
            let out_rows = indices.slicelength;
            let mut out = BufferData::zeros(dt, out_rows * cols);
            let item = dt.itemsize();
            let row_bytes = cols * item;
            let mut cur = indices.start;
            for i in 0..out_rows {
                unsafe {
                    ptr::copy_nonoverlapping(
                        ptr.add((cur as usize) * row_bytes),
                        (out.as_mut_ptr() as *mut u8).add(i * row_bytes),
                        row_bytes,
                    );
                }
                cur += indices.step;
            }
            let nb = NativeBuffer::new_raw(out, out_rows, cols, ndim);
            return Ok(Py::new(py, nb)?.into_any());
        }
        Err(PyTypeError::new_err(
            "NativeArrayView indices must be int, (row, col), or slice",
        ))
    }

    fn __iter__(slf: Py<Self>) -> NativeArrayViewIter {
        NativeArrayViewIter { view: slf, pos: 0 }
    }

    unsafe fn __getbuffer__(
        mut slf: PyRefMut<'_, Self>,
        view: *mut ffi::Py_buffer,
        flags: c_int,
    ) -> PyResult<()> {
        let py = slf.py();
        let obj_ptr = slf.as_ptr();
        let (ptr, rows, cols, ndim, dt) = (slf.resolve_fn)(&slf.owner, py, slf.field_id);
        if ptr.is_null() && rows * cols > 0 {
            return Err(PyBufferError::new_err("NativeArrayView backing pointer is null"));
        }
        let total_bytes = rows * cols * dt.itemsize();
        let mut shape = slf.buf_shape;
        let mut strides = slf.buf_strides;
        unsafe {
            fill_py_buffer(
                view,
                obj_ptr,
                ptr as *mut c_void,
                total_bytes,
                dt.itemsize(),
                dt.format_cstr(),
                true,
                ndim,
                &mut shape,
                &mut strides,
                rows,
                cols,
                flags,
            )?;
        }
        slf.buf_shape = shape;
        slf.buf_strides = strides;
        unsafe {
            if !(*view).shape.is_null() {
                (*view).shape = slf.buf_shape.as_mut_ptr();
            }
            if !(*view).strides.is_null() {
                (*view).strides = slf.buf_strides.as_mut_ptr();
            }
        }
        (slf.export_delta_fn)(&slf.owner, py, 1);
        Ok(())
    }

    unsafe fn __releasebuffer__(slf: PyRefMut<'_, Self>, _view: *mut ffi::Py_buffer) {
        let py = slf.py();
        (slf.export_delta_fn)(&slf.owner, py, -1);
    }
}

#[pyclass(unsendable)]
pub struct NativeArrayViewIter {
    view: Py<NativeArrayView>,
    pos: usize,
}

#[pymethods]
impl NativeArrayViewIter {
    fn __iter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    fn __next__(&mut self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        let borrow = self.view.borrow(py);
        let (ptr, rows, cols, ndim, dt) = (borrow.resolve_fn)(&borrow.owner, py, borrow.field_id);
        if self.pos >= rows {
            return Err(PyStopIteration::new_err(()));
        }
        let val = borrow.read_row(py, ptr, rows, cols, ndim, dt, self.pos as isize)?;
        self.pos += 1;
        Ok(val)
    }
}

// ---------------------------------------------------------------------------
// Submodule init
// ---------------------------------------------------------------------------

#[pyfunction]
fn version() -> &'static str {
    "1.0.0-buffer"
}

pub fn init_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeBuffer>()?;
    m.add_class::<NativeBufferIter>()?;
    m.add_class::<NativeArrayView>()?;
    m.add_class::<NativeArrayViewIter>()?;
    m.add_function(wrap_pyfunction!(version, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn f16_to_f32_converts_zero_one_and_negative_two() {
        assert_eq!(f16_to_f32(0x0000), 0.0);
        assert!((f16_to_f32(0x3C00) - 1.0).abs() < 1e-6);
        assert!((f16_to_f32(0xC000) - (-2.0)).abs() < 1e-6);
        assert!(f16_to_f32(0x7C00).is_infinite());
        assert!(f16_to_f32(0x7E00).is_nan());
    }

    #[test]
    fn dtype_parse_name_and_itemsize() {
        let f32_dt = DType::parse("f32").expect("f32 should parse");
        assert_eq!(f32_dt.name(), "f32");
        assert_eq!(f32_dt.itemsize(), 4);

        let u8_dt = DType::parse("u8").expect("u8 should parse");
        assert_eq!(u8_dt.name(), "u8");
        assert_eq!(u8_dt.itemsize(), 1);

        let i32_dt = DType::parse("i32").expect("i32 should parse");
        assert_eq!(i32_dt.name(), "i32");
        assert_eq!(i32_dt.itemsize(), 4);

        assert!(DType::parse("unknown_dtype").is_err());
    }
}
