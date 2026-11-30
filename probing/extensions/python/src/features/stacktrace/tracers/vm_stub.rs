//! Windows fallback for the CPython eval-frame tracer.
//!
//! Windows Python import libraries do not export the private eval-frame
//! symbols (`_PyEval_EvalFrameDefault`, `_PyInterpreterState_*`), so the VM
//! tracer is Unix-only. These stubs keep the Python-facing API available and
//! report that no tracer is active.

use probing_proto::prelude::CallFrame;
use pyo3::prelude::*;
use pyo3::types::PyList;

pub fn initialize_globals() -> bool {
    false
}

pub fn is_tracer_enabled() -> bool {
    false
}

#[pyfunction]
pub fn enable_tracer() -> PyResult<()> {
    Ok(())
}

#[pyfunction]
pub fn disable_tracer() -> PyResult<()> {
    Ok(())
}

pub fn copy_pystacks_callee_keys() -> Option<Vec<usize>> {
    None
}

pub fn get_python_stacks_raw() -> Vec<CallFrame> {
    Vec::new()
}

pub fn get_python_frames_raw(_current_frame: Option<usize>) -> Vec<CallFrame> {
    Vec::new()
}

#[pyfunction]
pub fn _get_python_stacks(py: Python) -> PyResult<Py<PyAny>> {
    Ok(PyList::empty(py).into())
}

#[pyfunction]
pub fn _get_python_frames(py: Python) -> PyResult<Py<PyAny>> {
    Ok(PyList::empty(py).into())
}
