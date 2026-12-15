v0.1 not finished yet
## Tests

Pure logic only: layout, colour sampling, grid geometry. Shell icon extraction and
real desktop scanning are never touched, and the log goes to %TEMP%. Standard
library unittest, nothing to install:

    conda activate chromadesk
    cd F:\Py\vibe\chromadesk
    python -m unittest discover -s tests -v
