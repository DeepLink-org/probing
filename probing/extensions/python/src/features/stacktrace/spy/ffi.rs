#![cfg_attr(not(unix), allow(dead_code))]

use core::ffi::c_int;

use pyo3::ffi::PyFrameObject;
use pyo3::ffi::PyInterpreterState;
use pyo3::ffi::PyObject;
use pyo3::ffi::PyThreadState;

pub type _PyFrameEvalFunction =
    unsafe extern "C" fn(*mut PyThreadState, *mut PyFrameObject, c_int) -> *mut pyo3::ffi::PyObject;

extern "C" {
    /// Get the frame evaluation function.
    pub fn _PyInterpreterState_GetEvalFrameFunc(
        interp: *mut PyInterpreterState,
    ) -> _PyFrameEvalFunction;

    ///Set the frame evaluation function.
    pub fn _PyInterpreterState_SetEvalFrameFunc(
        interp: *mut pyo3::ffi::PyInterpreterState,
        eval_frame: _PyFrameEvalFunction,
    );

    pub fn PyInterpreterState_Get() -> *mut PyInterpreterState;

    pub fn _PyEval_EvalFrameDefault(
        ts: *mut PyThreadState,
        frame: *mut PyFrameObject,
        extra: c_int,
    ) -> *mut PyObject;
}

/// Default eval-frame hook used to initialise the thread-local spy state.
///
/// Windows Python import libraries do not export the private eval-frame
/// symbols, so the VM tracer is Unix-only; the stub is never invoked there.
pub fn default_eval_frame() -> _PyFrameEvalFunction {
    #[cfg(unix)]
    {
        _PyEval_EvalFrameDefault
    }
    #[cfg(not(unix))]
    {
        unsupported_eval_frame
    }
}

#[cfg(not(unix))]
unsafe extern "C" fn unsupported_eval_frame(
    _ts: *mut PyThreadState,
    _frame: *mut PyFrameObject,
    _extra: c_int,
) -> *mut PyObject {
    std::ptr::null_mut()
}
