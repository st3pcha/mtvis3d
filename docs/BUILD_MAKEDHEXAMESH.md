# Building makeDHexaMesh for Windows x64

## Source and toolchain

- Official upstream [makeDHexaMesh v2.0](https://github.com/yoshiya-usui/makeDHexaMesh/releases/tag/v2.0), commit [`66afbfcaf8fea8c64ddcf686e52e553895559238`](https://github.com/yoshiya-usui/makeDHexaMesh/commit/66afbfcaf8fea8c64ddcf686e52e553895559238).
- [Official v2.0 ZIP](https://codeload.github.com/yoshiya-usui/makeDHexaMesh/zip/refs/tags/v2.0) SHA-256 `6a15c573502b3698f350aec12498363ba6cf8a3aaa0bcd1fffdc9e1a6b021f52`.
- [WinLibs r8](https://sourceforge.net/projects/winlibs-mingw/files/13.2.0posix-18.1.5-11.0.1-ucrt-r8/winlibs-x86_64-posix-seh-gcc-13.2.0-mingw-w64ucrt-11.0.1-r8.zip/download) with GCC 13.2.0, GNU binutils 2.42 and MinGW-w64 11.0.1 UCRT. Use the x86-64 POSIX threads / SEH build targeting `x86_64-w64-mingw32`. The accepted build used this toolchain as installed by Strawberry Perl. Its `g++.exe` SHA-256 is `a30b01810e44edaa465cc51f1dffae6267cb0092cc653d71b881970866039cca`.

## Build and verify

Check the source ZIP with `Get-FileHash -Algorithm SHA256`, then extract it to a clean directory. Open PowerShell in its `src` directory with the selected WinLibs `bin` first on `PATH`. Use a fresh shell without custom compiler search paths. `g++ -v` shows the target, version and thread model.

```powershell
$env:SOURCE_DATE_EPOCH = '0'
g++ -std=c++17 -O3 -DNDEBUG -static '-Wl,--no-insert-timestamp' '-Wl,-Map,link.map' '-Wl,-t' Ellipsoids.cpp Cuboids.cpp main.cpp Lake.cpp MeshGenerationDHexa.cpp ObservationLine.cpp ObservationPoint.cpp ObservingSiteList.cpp TopographyData.cpp Util.cpp -o makeDHexaMesh.exe
```

`-static` selects the static GCC and winpthreads archives supplied by the toolchain. `--no-insert-timestamp` fixes the PE timestamp. The link map records the archive members selected by GNU ld.

```powershell
objdump -p makeDHexaMesh.exe | Select-String 'file format|DLL Name|Delay Import Directory'
Get-FileHash -Algorithm SHA256 makeDHexaMesh.exe
```

Expect `pei-x86-64`, a zero delay-import directory, and imports from `KERNEL32.dll` and the Windows `api-ms-win-crt-*` family only. The accepted executable SHA-256 is `42a0428e9189b9fd9c1df837fda8c76e5641dfd777c4bf1b5d24694565f06eda`. Two independent build directories reproduced this hash on the acceptance machine. See [Third-party notices](../THIRD_PARTY_NOTICES.md) for the accompanying licenses.
