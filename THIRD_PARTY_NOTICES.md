# Third-party notices

Benchy is licensed under the MIT license (see [LICENSE](LICENSE)). It uses the
open source components below. When you install Benchy with pip, they are
installed as separate packages. The standalone app built with PyInstaller
contains copies of them, so it must be distributed with this file and the
[licenses](licenses/) folder.

| Component | License | Copyright | License text |
|---|---|---|---|
| [Qt for Python](https://www.qt.io/qt-for-python) (PySide6, shiboken6) and the [Qt](https://www.qt.io/) libraries it contains | LGPL-3.0 (also GPL-2.0 / GPL-3.0) | The Qt Company Ltd. and other contributors | [LGPL-3.0](licenses/LGPL-3.0.txt), [GPL-3.0](licenses/GPL-3.0.txt) |
| [Python](https://www.python.org/) (interpreter in the standalone app) | PSF License | Python Software Foundation | [Python](licenses/Python.txt) |
| [pyqtgraph](https://www.pyqtgraph.org/) | MIT | University of North Carolina at Chapel Hill, Luke Campagnola | [pyqtgraph](licenses/pyqtgraph.txt) |
| [NumPy](https://numpy.org/) | BSD-3-Clause (bundled parts: see file) | NumPy Developers | [numpy](licenses/numpy.txt) |
| [pySerial](https://github.com/pyserial/pyserial) | BSD-3-Clause | Chris Liechti | [pyserial](licenses/pyserial.txt) |
| [PyVISA](https://github.com/pyvisa/pyvisa) | MIT | PyVISA Authors and contributors | [PyVISA](licenses/PyVISA.txt) |
| [PyVISA-py](https://github.com/pyvisa/pyvisa-py) | MIT | PyVISA-py Authors and contributors | [PyVISA-py](licenses/PyVISA-py.txt) |
| [PyUSB](https://github.com/pyusb/pyusb) | BSD-3-Clause | Wander Lairson Costa, PyUSB contributors | [pyusb](licenses/pyusb.txt) |
| [psutil](https://github.com/giampaolo/psutil) | BSD-3-Clause | Jay Loden, Dave Daeschler, Giampaolo Rodola | [psutil](licenses/psutil.txt) |
| [typing_extensions](https://github.com/python/typing_extensions) | PSF License | Python Software Foundation | [typing_extensions](licenses/typing_extensions.txt) |
| [colorama](https://github.com/tartley/colorama) | BSD-3-Clause | Jonathan Hartley | [colorama](licenses/colorama.txt) |
| [tomli](https://github.com/hukkin/tomli) (Python 3.10 only) | MIT | Taneli Hukkinen | [tomli](licenses/tomli.txt) |

## Qt for Python and Qt (LGPL-3.0)

Benchy uses Qt for Python and Qt under the GNU Lesser General Public License
version 3. Benchy does not modify them.

- **Source code:** the source of Qt for Python is at
  <https://code.qt.io/cgit/pyside/pyside-setup.git/> and the source of Qt at
  <https://download.qt.io/official_releases/qt/>. Use the version that the
  standalone app was built with (its `PySide6` folder holds the Qt libraries).
- **Replacing the libraries:** the standalone app is built as a folder, not a
  single file, so the Qt for Python and Qt libraries are separate files inside
  it. You can replace them with your own compatible build.
- **Qt's own third-party code:** Qt includes code under other licenses
  (for example FreeType, HarfBuzz, libpng and zlib). The list is at
  <https://doc.qt.io/qt-6/licenses-used-in-qt.html>.

The hardware libraries that PyUSB and PyVISA use (libusb, or a vendor VISA
such as NI-VISA) are not part of Benchy. They are installed separately on the
computer, under their own licenses.
