#![allow(clippy::too_many_arguments)]

mod batch;
mod buffer;
mod fb;
#[cfg(feature = "imgui")]
mod imgui;
mod mesh;
mod particle;
#[cfg(feature = "rapier")]
mod physics;
mod transform;

use pyo3::prelude::*;

#[pyfunction]
fn version() -> &'static str {
    "1.0.0-rust"
}

fn register_submodule(
    parent: &Bound<'_, PyModule>,
    name: &str,
    init: fn(&Bound<'_, PyModule>) -> PyResult<()>,
) -> PyResult<()> {
    let py = parent.py();
    let full_name = format!("plyunit._native.{name}");
    let sub = PyModule::new(py, name)?;
    init(&sub)?;
    sub.setattr("__name__", &full_name)?;
    parent.add_submodule(&sub)?;
    py.import("sys")?
        .getattr("modules")?
        .set_item(full_name, &sub)?;
    Ok(())
}

#[pymodule(name = "_native")]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(version, m)?)?;
    register_submodule(m, "buffer", buffer::init_module)?;
    register_submodule(m, "batch", batch::init_module)?;
    register_submodule(m, "fb", fb::init_module)?;
    register_submodule(m, "mesh", mesh::init_module)?;
    register_submodule(m, "particle", particle::init_module)?;
    register_submodule(m, "transform", transform::init_module)?;
    #[cfg(feature = "rapier")]
    register_submodule(m, "physics", physics::init_module)?;
    #[cfg(feature = "imgui")]
    register_submodule(m, "imgui", imgui::init_module)?;
    Ok(())
}
