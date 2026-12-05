# PDF A4 to A5 converter (livret)

# Usage
Run 

    ./main.py

Ff compiled just run the .exe
# Compilation
Run

    pyInstaller --onefile --windowed --name Livret --add-data "diapo1.png;." --add-data "diapo2.png;." main.py

Or

    py -m PyInstaller --clean --onedir --windowed --name Livret --add-data "diapo1.png;." --add-data "diapo2.png;." main.py
# Releases
Just the .exe