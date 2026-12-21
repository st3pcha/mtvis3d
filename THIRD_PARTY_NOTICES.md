# Third-party notices

## makeDHexaMesh

- Author and copyright holder: Yoshiya Usui, © 2021.
- Upstream: [makeDHexaMesh v2.0](https://github.com/yoshiya-usui/makeDHexaMesh/releases/tag/v2.0), commit `66afbfcaf8fea8c64ddcf686e52e553895559238`.
- License: [MIT](mtvis/bin/makeDHexaMesh.LICENSE).
- Bundled file: `mtvis/bin/makeDHexaMesh.exe` for Windows x64, reporting `v2.0.0`.
- Binary SHA-256: `42a0428e9189b9fd9c1df837fda8c76e5641dfd777c4bf1b5d24694565f06eda`.

See the [build instructions](docs/BUILD_MAKEDHEXAMESH.md) for the source archive, toolchain and verification commands.

## Components linked into makeDHexaMesh

The executable statically links the following runtime components from WinLibs r8.
Its DLL imports are Windows system APIs and the Universal CRT.

| Component | Linked code | Notices |
| --- | --- | --- |
| GCC 13.2.0 runtime | `libstdc++.a`, `libgcc.a`, `libgcc_eh.a` and GCC startup/termination objects | GPL-3.0-or-later with the GCC Runtime Library Exception 3.1. [GPL version 3](mtvis/bin/licenses/GCC-GPL-3.0.txt) · [Runtime Library Exception 3.1](mtvis/bin/licenses/GCC-Runtime-Library-Exception-3.1.txt) |
| MinGW-w64 11.0.1 CRT | `crt2.o`, code from `libmingw32.a`, `libmingwex.a` (including gdtoa) and UCRT compatibility objects from `libmsvcrt.a` | [MinGW-w64 runtime copyright and license notices](mtvis/bin/licenses/MinGW-w64-11.0.1-runtime.txt) |
| MinGW-w64 11.0.1 winpthreads | winpthreads objects from `libpthread.a` | [MIT and Lockless redistribution notices](mtvis/bin/licenses/winpthreads-COPYING.txt) |

makeDHexaMesh is an independent MIT-licensed module. This build used GCC and GNU
binutils, which qualify as an Eligible Compilation Process under the GCC Runtime
Library Exception 3.1. The exception permits distribution of the combined
executable under terms consistent with the independent module's MIT license.

## Historical MSYS2 UCRT64 DLLs

The [historical Windows bundle](https://github.com/st3pcha/mtvis3d/blob/0f552d11916bb2ea5752ee0051db6e1775d69c85/THIRD_PARTY_NOTICES.md#msys2-ucrt64-runtime-for-makedhexamesh)
included three unmodified MSYS2 UCRT64 DLLs. The table applies only to
historical Git revisions containing those DLLs. The current mtvis3D 0.7
distribution uses the static build described above.

| Historical files | MSYS2 binary package | Matching MSYS2 source package |
| --- | --- | --- |
| `libgcc_s_seh-1.dll`, `libstdc++-6.dll` | `mingw-w64-ucrt-x86_64-gcc-libs` `16.2.0-3` | [GCC 16.2.0-3](https://mirror.msys2.org/mingw/sources/mingw-w64-gcc-16.2.0-3.src.tar.zst) |
| `libwinpthread-1.dll` | `mingw-w64-ucrt-x86_64-libwinpthread` `14.0.0.r262.g5ea8e9fac-1` | [winpthreads 14.0.0.r262.g5ea8e9fac-1](https://mirror.msys2.org/mingw/sources/mingw-w64-winpthreads-14.0.0.r262.g5ea8e9fac-1.src.tar.zst) |

The GCC DLLs are covered by [GPLv3](mtvis/bin/licenses/GCC-GPL-3.0.txt)
or later with the [GCC Runtime Library Exception 3.1](mtvis/bin/licenses/GCC-Runtime-Library-Exception-3.1.txt).
The historical bundle preserves the original
[winpthreads copyright and license notices](https://github.com/st3pcha/mtvis3d/blob/0f552d11916bb2ea5752ee0051db6e1775d69c85/mtvis/bin/licenses/winpthreads-COPYING.txt)
and [MinGW-w64 runtime notices](https://github.com/st3pcha/mtvis3d/blob/0f552d11916bb2ea5752ee0051db6e1775d69c85/mtvis/bin/licenses/MinGW-w64-5ea8e9fac-runtime.txt).

## Visualization data and interoperability

### vtk.js color presets

The `_PRESETS` dictionary in [`mtvis/vtk_color_maps.py`](mtvis/vtk_color_maps.py)
contains nine `RGBPoints` arrays copied from
[`Sources/Rendering/Core/ColorTransferFunction/ColorMaps.json`](https://github.com/Kitware/vtk-js/blob/7981542fd4cb57e7ad3733ce6162905af1e7e92a/Sources/Rendering/Core/ColorTransferFunction/ColorMaps.json).
All values match vtk.js 17.8.0 and the browser bundle distributed with
`dash-vtk` 0.0.9. The [dash-vtk release lockfile](https://github.com/plotly/dash-vtk/blob/v0.0.9/package-lock.json)
resolves `react-vtk-js` 1.5.1 and `@kitware/vtk.js` 17.8.0. The revision used
for the original copy into mtvis3D is unknown.

The presets are `Rainbow Desaturated`, `jet`, `Cool to Warm (Extended)`, `BuRd`,
`nic_Edge`, `Rainbow Blended Grey`, `erdc_rainbow_bright`,
`erdc_rainbow_dark` and `Spectral_lowBlue`. The upstream file credits
Francesca Samsel as the creator of `Cool to Warm (Extended)`.

#### vtk.js 17.8.0 BSD-3-Clause license

```text
Copyright (c) 2016, Kitware Inc.
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:
    * Redistributions of source code must retain the above copyright
      notice, this list of conditions and the following disclaimer.
    * Redistributions in binary form must reproduce the above copyright
      notice, this list of conditions and the following disclaimer in the
      documentation and/or other materials provided with the distribution.
    * Neither the name of the <organization> nor the
      names of its contributors may be used to endorse or promote products
      derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL <COPYRIGHT HOLDER> BE LIABLE FOR ANY
DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### D3 tick step selection

In [`mtvis/vtk_render.py`](mtvis/vtk_render.py), `create_native_axes_frame`
uses `_vtk_js_axis_ticks` to align the wall grid with vtk.js cube-axis
labels. The vtk.js [cube-axes actor](https://github.com/Kitware/vtk-js/blob/7981542fd4cb57e7ad3733ce6162905af1e7e92a/Sources/Rendering/Core/CubeAxesActor/index.js)
calls `scaleLinear().ticks(5)` through `d3-scale` 3.2.4, resolved with
`d3-array` 2.12.1 in the same dash-vtk lockfile.

The Python function shares the step-selection sequence and thresholds
(√2, √10 and √50) of `tickStep` and `tickIncrement` in
[`d3-array/src/ticks.js`](https://github.com/d3/d3-array/blob/6fda2773d31c2b3377d8b2dbd11a3e334a7cbc9e/src/ticks.js).
It generates the grid positions with NumPy and uses its own endpoint
tolerance and handling of degenerate ranges. The step selection is treated
as a probable adaptation for attribution. The available source establishes
compatibility with D3's algorithm. Direct source copying and independent
derivation both remain unverified.

#### d3-array 2.12.1 BSD-3-Clause license

```text
Copyright 2010-2020 Mike Bostock
All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

* Neither the name of the author nor the names of contributors may be used to
  endorse or promote products derived from this software without specific prior
  written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON
ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
