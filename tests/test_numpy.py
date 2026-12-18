import string
import warnings
from typing import Optional

import hypothesis.strategies as st
import numpy as np
import pytest
from hypothesis import given, reject, settings
from numpy.testing import assert_allclose, assert_array_equal

import npyodbc


@pytest.fixture(scope="module")
def connection() -> npyodbc.Connection:
    """Return a connection for a SQLite3 database."""
    return npyodbc.connect("Driver=SQLite3;Database=:memory:;Charset=UTF8")


@pytest.fixture(scope="module")
def cursor(connection) -> npyodbc.Cursor:
    """Return a new cursor for a SQLite3 database."""
    return connection.cursor()


def cleanup(cursor: npyodbc.Cursor):
    """Drop all tables from the database.

    Use this function to clean up the database at the end of each test rather
    than a fixture because hypothesis doesn't work with test-scoped fixtures.

    Parameters
    ----------
    cursor : npyodbc.Cursor
        Cursor for the database to clean up
    """
    for table in cursor.execute(
        "SELECT tbl_name FROM sqlite_schema UNION ALL "
        "SELECT tbl_name FROM sqlite_temp_schema;"
    ).fetchall():
        cursor.execute(f'DROP TABLE {table[0]};')
    assert len(cursor.execute('SELECT tbl_name FROM sqlite_schema;').fetchall()) == 0

def assert_result_close(a: np.ndarray, b: np.ndarray, dtype: Optional[np.dtype] = None):
    """Assert that a is close to b.

    If a is a float dtype, use assert_allclose; otherwise we check for exact equality.

    Parameters
    ----------
    a : np.ndarray
        An array to check
    b : np.ndarray
        An array to check
    dtype : Optional[np.dtype]
        Dtype of the arrays; used to provide relative tolerance, if provided
    """
    if a.dtype.kind == np.dtype(float).kind:
        if dtype is not None:
            assert_allclose(a, b, atol=np.finfo(dtype).resolution)
        else:
            assert_allclose(a, b)
    else:
        assert_array_equal(a, b)


@pytest.mark.sqlite
def test_cursor_fetchdictarray_method_exists():
    """Test that npyodbc.Cursor.fetchdictarray exists."""
    assert hasattr(npyodbc.Cursor, 'fetchdictarray')


@pytest.mark.sqlite
@settings(deadline=None)
@given(
    st.lists(
        st.tuples(
            st.text(alphabet=string.printable, max_size=10),
            st.integers(min_value=-(2**16)//2, max_value=(2**16)//2 - 1),
            st.floats(allow_nan=False, allow_infinity=False, min_value=-1.79e308, max_value=1.79e308),
        ),
        min_size=1,
        max_size=100,
    )
)
@pytest.mark.parametrize(
    ("target_dtypes"),
    [
        {'a': 'U', 'b': 'i8', 'c': 'f8'},
        {},
    ]
)
@pytest.mark.parametrize("column_type", ["text", "varchar(100)"])
def test_fetchdictarray(cursor, column_type, target_dtypes, values):
    """Test that fetchdictarray returns the expected values from the database.

    - Text is restricted to printable characters because that's tested separately.
    - Integers are restricted to the 32-bit range (-2**31, 2**31 - 1) because otherwise
      the values get wrapped in the database.
    - Floats are restricted to non-nan, non-inf values between (-1.79e308, 1.79e308),
      which is the range covered by a double precision (64-bit) float. If you try to
      store values larger than this in a REAL column, it gets converted to +/- inf.
    """
    cursor.execute('DROP TABLE IF EXISTS t1;')
    cursor.execute(f'CREATE TABLE t1(a {column_type}, b int, c real);')

    for value in values:
        cursor.execute('INSERT INTO t1 values(?,?,?);', *value)

    # Without a size, a text column allocates 10,000 rows of 65,536 characters.
    inserted = cursor.execute('SELECT * from t1;').fetchdictarray(
        len(values), target_dtypes=target_dtypes
    )

    expected = {col[0]: np.array(arr) for col, arr in zip(cursor.description, zip(*values))}
    for col, value in expected.items():
        assert_result_close(inserted[col], value, target_dtypes.get(col))

    cleanup(cursor)


@pytest.mark.sqlite
@pytest.mark.parametrize(
    ("target_dtypes"),
    [
        {'a': 'U', 'b': 'i8', 'c': 'f8'},
        {},
    ]
)
def test_fetchdictarray_unicode(cursor, target_dtypes):
    """Test that fetchdictarray correctly a specific unicode string test case."""
    cursor.execute('DROP TABLE IF EXISTS t1;')
    cursor.execute('CREATE TABLE t1(a text, b int);')
    cursor.execute('INSERT INTO t1 values(?,?);', '𐀀', 0)

    inserted = cursor.execute('SELECT * from t1;').fetchdictarray(
        target_dtypes=target_dtypes
    )
    expected = {'a': np.array(['𐀀']), 'b': np.array([0])}

    for key, value in expected.items():
        assert_array_equal(inserted[key], value)

    cleanup(cursor)


@pytest.mark.sqlite
@settings(deadline=None)
@given(
    st.lists(
        st.tuples(
            st.text(max_size=30).filter(lambda x: x != '\U0010d800'),
            st.integers(min_value=-(2**32)//2, max_value=(2**32)//2 - 1),
        ),
        min_size=1,
        max_size=100,
    ),
)
@pytest.mark.parametrize(
    ("target_dtypes"),
    [
        {'a': 'U', 'b': 'i8'},
        {},
    ]
)
@pytest.mark.parametrize("column_type", ["text", "varchar(100)"])
def test_fetchdictarray_unicode_values(cursor, column_type, target_dtypes, values):
    """Test that fetchdictarray correctly handles arrays of unicode strings."""
    cursor.execute('DROP TABLE IF EXISTS t1;')
    cursor.execute(f'CREATE TABLE t1(a {column_type}, b int);')

    for text, val in values:
        cursor.execute('INSERT INTO t1 values(?,?);', text, val)

    cursor.execute('SELECT * from t1;')
    # Without a size, a text column allocates 10,000 rows of 65,536 characters.
    inserted = cursor.fetchdictarray(len(values), target_dtypes=target_dtypes)

    try:
        cursor.execute('SELECT * from t1;')
        expected_text, expected_ints = zip(*cursor.fetchall())
    except UnicodeDecodeError:
        warnings.warn(
            "Pyodbc itself failed to decode UTF16, but npyodbc did not.\n"
            f"values: {values}",
            stacklevel=1,
        )
        reject()

    expected = {
        'a': np.array(expected_text),
        'b': np.array(expected_ints),
    }

    for key, value in expected.items():
        assert_array_equal(inserted[key], value)

    cleanup(cursor)


@pytest.mark.sqlite
@pytest.mark.parametrize("target_dtypes", [{}, {'a': 'U'}, {'a': 'U20'}])
@pytest.mark.parametrize("text", ["x" * 20, "é" * 20])
def test_fetchdictarray_unicode_full_width(cursor, text, target_dtypes):
    """Test that a string as long as its column is not truncated."""
    cursor.execute('DROP TABLE IF EXISTS t1;')
    cursor.execute('CREATE TABLE t1(a varchar(20));')
    cursor.execute('INSERT INTO t1 values(?);', text)

    inserted = cursor.execute('SELECT * from t1;').fetchdictarray(
        target_dtypes=target_dtypes
    )

    assert_array_equal(inserted['a'], [text])

    cleanup(cursor)


@pytest.mark.sqlite
@pytest.mark.parametrize(
    ('sql_type'),
    [
        ('BINARY'),
        ('VARBINARY'),
        ('LONGVARBINARY'),
    ]
)
def test_fetchdictarray_binary(cursor, sql_type):
    """Test that fetchdictarray can retrieve binary, varbinary, and longvarbinary columns."""
    binary = [
        b"foo",
        b"bar",
        b"baz",
        b"quux",
    ]
    ints = [1, 2, 3, 4]

    # Need to specify max element size for binary/varbinary/longvarbinary col.
    elsize = 4
    cursor.execute('DROP TABLE IF EXISTS t1;')
    cursor.execute(f'CREATE TABLE t1(a {sql_type}({elsize}), b int);')

    for bval, ival in zip(binary, ints):
        cursor.execute('INSERT INTO t1 values(?,?);', bval, ival)

    cursor.execute('SELECT * from t1;')

    # Cast column 'a' to a null-terminated bytes dtype
    fda_result = cursor.fetchdictarray(target_dtypes={'a': "S", 'b': 'i8'})

    assert_result_close(
        fda_result['a'], np.array(binary, dtype='S4')
    )
    assert_result_close(
        fda_result['b'], np.array(ints, dtype='i8')
    )

    cleanup(cursor)


@pytest.mark.sqlite
@pytest.mark.parametrize(
    ('sql_type'),
    [
        ('BINARY'),
        ('VARBINARY'),
        ('LONGVARBINARY'),
    ]
)
@pytest.mark.parametrize(
    ('dtype'),
    [
        '?', # boolean
        'i32', # (signed) integer
        'u16', # unsigned integer
        'f32', # floating-point
        'c64', # complex-floating point
        'm', # timedelta
        'M', # datetime
        'O', # (Python) objects
        'V', # raw data (void)
    ]
)
def test_fetchdictarray_binary_bad_type_coercion(cursor, sql_type, dtype):
    """Test that fetchdictarray fails when coercing binary data to nonsensical types."""
    binary = [
        b"foo",
        b"bar",
        b"baz",
        b"quux",
    ]
    ints = [1, 2, 3, 4]

    # Need to specify max element size for binary/varbinary/longvarbinary col. Since this is
    # sqlite, blobs are stored in hexadecimal format, so the length of the stored data is
    # not the same as the length of the bytestrings above. Let's just make it 16 bytes, which
    # is enough to hold the 4 characters in the largest bytestring, plus the extra three
    # added by sqlite, as explained below.
    elsize = 16
    cursor.execute('DROP TABLE IF EXISTS t1;')
    cursor.execute(f'CREATE TABLE t1(a {sql_type}({elsize}), b int);')

    for bval, ival in zip(binary, ints):
        cursor.execute('INSERT INTO t1 values(?,?);', bval, ival)

    cursor.execute('SELECT * from t1;')

    # Cast column 'a' to the requested dtype
    with pytest.raises((SystemError, TypeError)):
        cursor.fetchdictarray(target_dtypes={'a': dtype, 'b': 'i8'})

    cleanup(cursor)



@pytest.mark.sqlite
@settings(deadline=None)
@given(
    st.lists(
        st.tuples(
            st.integers(min_value=np.iinfo('i1').min, max_value=np.iinfo('i1').max),
            st.floats(allow_nan=False, allow_infinity=False, min_value=np.finfo('f8').min, max_value=np.finfo('f8').max),
        ),
        min_size=1,
        max_size=100,
    )
)
@pytest.mark.parametrize(
    ("int_dtype"),
    [
        'i1',
        'i2',
        'i4',
        'i8',
    ]
)
@pytest.mark.parametrize(
    ("float_dtype"),
    [
        'f8', # sqlite only stores 8-byte floating point numbers in REAL format
    ]
)
def test_fetchdictarray_coercion(cursor, int_dtype, float_dtype, values):
    """Test that fetchdictarray returns the expected values from the database when coerced.

    - Integers are restricted to the 8-bit range [-128, 127], which is what fits
      in all int_dtypes.
    - Floats are restricted to non-nan, non-inf values in the 8-byte range
    """
    cursor.execute('DROP TABLE IF EXISTS t1;')
    cursor.execute('CREATE TABLE t1(a int, b real);')

    rounded = []
    ints = []
    for (intval, floatval) in values:
        rounded_float = np.round(
            floatval, decimals=np.finfo(float_dtype).precision
        )

        ints.append(intval)
        rounded.append(rounded_float)
        cursor.execute("INSERT INTO t1 values(?,?);", intval, rounded_float)

    inserted = cursor.execute('SELECT * from t1;').fetchdictarray(
        target_dtypes={'a': int_dtype, 'b': float_dtype}
    )

    assert_array_equal(
        np.array(ints), inserted['a']
    )

    assert_result_close(
        np.array(rounded), inserted['b'], dtype=float_dtype
    )

    cleanup(cursor)


def test_null_floats(cursor):
    """Test that writing null values into a float column are NaN when retrieved."""
    cursor.execute("CREATE TABLE t (f FLOAT NULL);")
    cursor.execute("INSERT INTO t VALUES (123.12345678), (NULL);")
    res = cursor.execute("SELECT * FROM t;").fetchdictarray(null_suffix="_isnull")

    assert_array_equal(res['f'], [123.12345678, np.nan])
    assert_array_equal(res['f_isnull'], [False, True])

    cleanup(cursor)


def test_null_strings(cursor):
    """Test that null values in a text column are empty strings when retrieved."""
    cursor.execute("CREATE TABLE t (f TEXT NULL);")
    cursor.execute("INSERT INTO t VALUES ('foo'), (NULL);")
    res = cursor.execute("SELECT * FROM t;").fetchdictarray(null_suffix="_isnull")

    assert_array_equal(res['f'], ['foo', ''])
    assert_array_equal(res['f_isnull'], [False, True])

    cleanup(cursor)


@pytest.mark.parametrize(
    "dtype", [
        "<S256",
        "<U256"
    ]
)
def test_string_dtype_itemsize_corruption(cursor, dtype):
    """Test that the string and unicode dtype singletons don't get modified by npyodbc.

    This happens if the PyArray_Descr for the string or unicode dtype has its itemsize
    modified; all modifications should happen on _copies_ of that singleton dtype, i.e.
    we should be calling

        PyArray_DescrNewFromType(NPY_STRING) // <-- Returns a copy of the singleton

    rather than

        PyArray_DescrFromType(NPY_STRING) // <-- Returns the singleton string dtype
    """
    cursor.execute("""
        create temp table binary_type(
            binary_type_n BLOB,
            binary_type   BLOB NOT NULL
        )
    """)

    cursor.execute("insert into binary_type values (1, 2)")
    cursor.execute("insert into binary_type values (NULL, 5)")
    cursor.execute("select * from binary_type")

    itemsize_before = np.array(["abcdef"], dtype=dtype).itemsize
    _ = cursor.fetchdictarray()
    itemsize_after = np.array(["abcdef"], dtype=dtype).itemsize

    assert itemsize_before == itemsize_after
    cleanup(cursor)
