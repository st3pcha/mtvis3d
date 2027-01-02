![mtvis3D — MT inversion setup and analysis](docs/mtvis3d.png)

**mtvis3D** is a browser-based GUI for preparing 3D magnetotelluric inversions and analyzing their results.

![Load a model, clip the padding, draw a profile on the map, cut the model along it and show only the conductive cells](docs/demo.gif)

- Import EDI files, resample the data on a common period grid and set error floors and ceilings by component.
- Estimate the starting resistivity from the data, adjust the recommended mesh and add topography. Export inversion inputs for [ModEM](https://github.com/magnetotellurics/ModEM) or [FEMTIC](https://github.com/yoshiya-usui/femtic).
- View 3D resistivity models from ModEM or FEMTIC and clip them to the area of interest.
- Isolate conductive or resistive bodies by showing only cells within selected resistivity ranges.
- Draw a profile on the map to extract a vertical resistivity section and plot observed, modeled and residual pseudosections along the same profile.
- Compare observed and modeled MT response curves and induction arrows at each station.
- Use nRMS maps and plots to assess data fit by station, period and component.
- Track inversion convergence and plot the median and quantiles of absolute residuals by iteration.
- Save high-resolution figures for publication.

**mtvis3D is under active development.** A full user guide is in preparation.

## Install

**Python 3.11 or 3.12** (64-bit) · Windows, macOS or Linux · English and Russian interface

Clone the repository with `git clone https://github.com/st3pcha/mtvis3d.git` or use **Code → Download ZIP** and extract the archive.

Open a terminal in the folder containing `run.py` and run the commands for your system. They create a separate Python 3.12 environment and install the dependencies into it. For Python 3.11, replace `3.12` with `3.11`.

**Windows**

```shell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**macOS and Linux**

```shell
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

**Conda** (any system; on Windows, use Anaconda Prompt)

```shell
conda create -n mtvis3d python=3.12
conda activate mtvis3d
python -m pip install -r requirements.txt
```

Newer Python versions are not supported yet.

FEMTIC mesh generation uses the bundled [makeDHexaMesh](https://github.com/yoshiya-usui/makeDHexaMesh) by Yoshiya Usui and works on Windows only.

## Run

Start mtvis3D from the folder containing `run.py`.

- **Windows** — `.\.venv\Scripts\python.exe run.py`
- **macOS and Linux** — `.venv/bin/python run.py`
- **Conda** — `conda activate mtvis3d`, then `python run.py`

Keep the terminal open and visit <http://127.0.0.1:8050> in your browser. To stop the app, press `Ctrl+C` or close the terminal.

You can also run `run.py` from your IDE with that environment selected as the Python interpreter.

## License

mtvis3D is released under the [MIT License](LICENSE). Bundled third-party components and their licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
