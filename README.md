# maintenance-scripts
contains various scripts for different computer maintenance tasks

# Windows Executable
written with C#
found in folder "windows-LargeFileScanner"

# file-size-scanner.ps1
run in Powershell, requires Administrator privileges
- enter the directory you wish to scan, run:
- C:\path\to\directory\file-size-scanner.ps1

# large-file-scanner.py
run with Python for more accessibility across various OS's.
requires Python 3.10

- REQUIRES THE FOLLOWING MODULES
- Pillow (to show thumbnails)
  pip install Pillow

- send2trash (for Recycle Bin Support)
  pip install send2trash

- enter directory you wish to scan, run
python "C:\path\to\directory\large-file-scanner.py"
  
