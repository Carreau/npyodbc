#include <Python.h>
#include "methodobject.h"
#include "modsupport.h"
#include "pyodbc.h"
#include "wrapper.h"
#include "textenc.h"
#include "connection.h"
#include "pyodbcmodule.h"
#include "cnxninfo.h"

#include "numpy/numpyconfig.h"
#include <sql.h>
#include <sqlext.h>

// pyodbc defines NullParamType in params.cpp but does not declare it in a header.
extern PyTypeObject NullParamType;

// Static types compute __module__ and __name__ from tp_name whenever they are read.
static void
set_type_names(void)
{
    ConnectionType.tp_name = "npyodbc.Connection";
    CursorType.tp_name = "npyodbc.Cursor";
    RowType.tp_name = "npyodbc.Row";
    CnxnInfoType.tp_name = "npyodbc.CnxnInfo";
    NullParamType.tp_name = "npyodbc.NullParam";
}

// PyErr_NewException stores the module name in the class dict, so it can be replaced afterwards.
static int
set_exception_modules(void)
{
    PyObject *exceptions[] = {Error, Warning, InterfaceError, DatabaseError, DataError,
                              OperationalError, IntegrityError, InternalError, ProgrammingError,
                              NotSupportedError};
    PyObject *name = PyUnicode_FromString("npyodbc");
    if (name == NULL) {
        return -1;
    }
    int result = 0;
    for (PyObject *exception : exceptions) {
        if (PyObject_SetAttrString(exception, "__module__", name) < 0) {
            result = -1;
            break;
        }
    }
    Py_DECREF(name);
    return result;
}

PyMODINIT_FUNC
PyInit__npyodbc(void)
{
    set_type_names();
    PyObject *mod = initialize_pyodbc();
    if (mod == NULL) {
        PyErr_SetString(PyExc_ImportError, "Error initializing pyodbc.");
        return NULL;
    }
    if (set_exception_modules() < 0) {
        Py_DECREF(mod);
        return NULL;
    }

    // Add the numpy ABI version this package was compiled against
    PyModule_AddIntConstant(
        mod,
        "numpy_abi_version",
        NPY_VERSION
    );

    return mod;
}
