# Third-party notices

## makeDHexaMesh

- Author and copyright holder: Yoshiya Usui, © 2021.
- Upstream: [makeDHexaMesh v2.0](https://github.com/yoshiya-usui/makeDHexaMesh/tree/v2.0).
- License: [MIT](mtvis/bin/makeDHexaMesh.LICENSE), copied from the upstream v2.0 tag.
- Bundled file: `mtvis/bin/makeDHexaMesh.exe`. Its embedded version string is `v2.0.0`.
- Binary SHA-256: `c3df0525ae8a886e46e13bbf9c650208cb8774aaf6c564f77018563e6ecd904b`.

The source revision and build process for this specific executable remain unverified.

## MSYS2 UCRT64 runtime for makeDHexaMesh

The following unmodified Windows x64 DLLs are distributed alongside the
executable in `mtvis/bin/`.

| File | MSYS2 package | SHA-256 |
| --- | --- | --- |
| `libgcc_s_seh-1.dll` | `mingw-w64-ucrt-x86_64-gcc-libs` `16.2.0-3` | `80940372431cc76224dfda06e2d33f01e49af3b4e7c499c535be856ebcadd273` |
| `libstdc++-6.dll` | `mingw-w64-ucrt-x86_64-gcc-libs` `16.2.0-3` | `69200d6d96b903dac4c873031813485a0455828be8101479efc56008862420cc` |
| `libwinpthread-1.dll` | `mingw-w64-ucrt-x86_64-libwinpthread` `14.0.0.r262.g5ea8e9fac-1` | `ed858c25be05f072fe6dc08bd9b9fc799afe8201b3575bb572b670b9c551184c` |

- [GCC runtime binary package](https://mirror.msys2.org/mingw/ucrt64/mingw-w64-ucrt-x86_64-gcc-libs-16.2.0-3-any.pkg.tar.zst) with SHA-256 `5763fabf86fa13a4449ee765006d3446384ed66af7bf827459710eb777e0b11c`.
- [winpthreads binary package](https://mirror.msys2.org/mingw/ucrt64/mingw-w64-ucrt-x86_64-libwinpthread-14.0.0.r262.g5ea8e9fac-1-any.pkg.tar.zst) with SHA-256 `320c204dc7d91988037c61cac93b513ce65504ab9d6f8a841e9f8782997a5c7a`.

### Licenses

- `libgcc_s_seh-1.dll` and `libstdc++-6.dll` are licensed under
  GPL-3.0-or-later with the GCC Runtime Library Exception 3.1.
  [GPL version 3](mtvis/bin/licenses/GCC-GPL-3.0.txt) ·
  [GCC Runtime Library Exception 3.1](mtvis/bin/licenses/GCC-Runtime-Library-Exception-3.1.txt)
- `libwinpthread-1.dll` is licensed under MIT and BSD-3-Clause-Clear.
  [winpthreads copyright and license notices](mtvis/bin/licenses/winpthreads-COPYING.txt)
- MinGW-w64 runtime notices for the CRT revision recorded in the MSYS2 build
  metadata and the MinGW-w64 11.0.1 toolchain associated with the original
  Windows executable are included.
  [MinGW-w64 revision 5ea8e9fac](mtvis/bin/licenses/MinGW-w64-5ea8e9fac-runtime.txt) ·
  [MinGW-w64 11.0.1](mtvis/bin/licenses/MinGW-w64-11.0.1-runtime.txt)

### Source code

The release-specific MSYS2 source packages contain the upstream sources,
`PKGBUILD` recipes and MSYS2 patches for these versions.

- [GCC 16.2.0-3 source package](https://mirror.msys2.org/mingw/sources/mingw-w64-gcc-16.2.0-3.src.tar.zst) with SHA-256 `eb3479a8b0b23810fbbbc25ef76879e867e88d09960a40145d73f5505fda4da0`.
- [winpthreads 14.0.0.r262.g5ea8e9fac-1 source package](https://mirror.msys2.org/mingw/sources/mingw-w64-winpthreads-14.0.0.r262.g5ea8e9fac-1.src.tar.zst) with SHA-256 `f9d48635e026a46416bf6ffd6dbfbb78e961d5007ccf181bf30dfb8fdeb46058`.

For online publication of the GCC DLLs, GPLv3 section 6(d) requires equivalent
access to their complete Corresponding Source at no additional charge. The
release maintainer must confirm that the exact source inputs, patches and build
scripts are complete and remain available for as long as the DLLs are offered.
If any required item is missing or an upstream link stops working, provide a
complete source copy through an equivalent download before distributing those
DLLs.
