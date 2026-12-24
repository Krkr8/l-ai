"""Downloads the Python that small programs run in, for the tests: `python scripts/fetch-python.py FOLDER`."""

import hashlib
import io
import sys
import urllib.request
import zipfile

from l_ai.own.programs import PYTHON

with urllib.request.urlopen(PYTHON.url, timeout=120) as answer:
    content = answer.read()
if hashlib.sha256(content).hexdigest() != PYTHON.sha256:
    sys.exit("This isn't the expected file.")
zipfile.ZipFile(io.BytesIO(content)).extractall(sys.argv[1])
