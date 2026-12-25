# everyday-objects-sensing

ME 470 senior design project at the University of Illinois Urbana-Champaign, Fall 2026, sponsored by the UbiHealth Lab.

We hid a small vibration sensor inside household objects like vases and plant bases so it can pick up footsteps and toilet use at home. This repo has the firmware, recording dashboard, detection code, CAD, test data, and reports.

The enclosure catalog is live at https://lucaslombanaarias.github.io/everyday-objects-sensing/

## Results

- Footsteps with the sensor in the plant base: 100% detected on wood at 1, 2 and 3 m. On carpet it was 100%, 83% and 70%.
- The sensor module by itself stays within 3.2 dB of the bare sensor from 100 to 200 Hz. Putting it in the vase adds up to 20 dB on carpet.
- A logistic regression tells ice drops from poured water. It got 100% accuracy on trials from a different day than the ones it was trained on.
- With the sensor on the toilet base we detected 6 of 6 sit-downs, 5 of 6 stand-ups and 4 of 4 flushes.

Ice and water stand in for stool and urine. They were recorded in separate trials, so we haven't tested both at once.

![Ice drops against a water pour](docs/figures/poster_toilet_model.png)

Methods and full numbers are in [docs/analysis/results.md](docs/analysis/results.md).

## What's here

| Folder | Contents |
|---|---|
| `firmware/` | Arduino code for the XIAO ESP32-C6. `vpu_pcm_stream` is the one we used |
| `tools/dashboard/` | Windows app that shows the live signal and records trials |
| `src/everyday_sensing/` | Filters, event detection, transfer functions, classifier |
| `scripts/` | Scripts that make the figures and result tables |
| `matlab/wavelet/` | Morlet wavelet code from Prof. Vakakis's lab |
| `data/controlled/` | Recordings and analysis from each test session |
| `cad/` | STEP files and drawings for the module, enclosures and test stand |
| `prototype/ai-design-catalog/` | The catalog website |
| `docs/` | Test procedures, reports, presentations, poster |

## Running the dashboard

You need Windows, Python 3.14 or newer, Git, and the sensor board plugged in over USB.

### Setting up a new laptop

```
winget install Python.Python.3.14
winget install Git.Git
```

Open a new PowerShell window after that so both are on your PATH.

```
git clone https://github.com/lucaslombanaarias/everyday-objects-sensing.git
cd everyday-objects-sensing
```

Double-click `dashboard.bat`. The first run installs the requirements and can take a few minutes. After that it opens in under a minute and finds the board on its own.

If it doesn't open, read the error in the black window. If `python` opens the Microsoft Store, use `py`.

To try it without a board:

```
python tools/dashboard/vpu_pcm_dashboard.py --port SIM
```

The [dashboard README](tools/dashboard/README.md) covers recording and sharing trials.

## Working on the code

```
pip install -r requirements.txt
ruff check .
pytest -q
```

To analyze a day of recordings:

```
python -m everyday_sensing.impacts data/raw/<date>
```

Other docs:

- [Floor test procedure](docs/testing/floor_procedure.md)
- [Transfer function procedure](docs/testing/transfer_function_procedure.md)
- [Recording options, output files and detection settings](docs/testing/recording_reference.md)
- [Course reports](docs/reports/README.md)

## Team

Zedong Hao, Elsa Hasbrook, Ahad Khan, Lucas Lombana Arias, Danny Shannon

Sponsors: Prof. Yiwen Dong and Jinsi Guo, UbiHealth Lab. Faculty adviser: Prof. Alexander Vakakis.
