"""WSGI entry point for PythonAnywhere.

In the PythonAnywhere Web tab, edit the WSGI configuration file
(/var/www/<username>_pythonanywhere_com_wsgi.py), delete its contents and paste:

    import sys
    path = '/home/<username>/masjid-signage/backend'
    if path not in sys.path:
        sys.path.insert(0, path)
    from wsgi import application  # noqa

Then press Reload on the Web tab.
"""
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import application  # noqa: E402,F401
