import pickle

import npyodbc


def all_classes() -> set[type]:
    """Return every class that exists in this process."""
    classes = set()
    stack = [object]
    while stack:
        for subclass in type.__subclasses__(stack.pop()):
            if subclass not in classes:
                classes.add(subclass)
                stack.append(subclass)
    return classes


def test_no_class_has_pyodbc_as_its_module():
    """Test that the pyodbc classes compiled into npyodbc report npyodbc as their module.

    A class that pyodbc adds in a new release keeps "pyodbc." in its name until
    npyodbc renames it, and pickle then looks for it in the pyodbc package.
    """
    names = sorted(c.__qualname__ for c in all_classes() if c.__module__ == "pyodbc")
    assert names == []


def test_row_pickle_round_trip():
    """Test that a Row survives pickling, which looks up its class by module name."""
    description = (("a", int, None, 10, 10, 0, True),)
    row = npyodbc.Row(description, {"a": 0}, 42)

    restored = pickle.loads(pickle.dumps(row))

    assert type(restored) is npyodbc.Row
    assert tuple(restored) == (42,)
