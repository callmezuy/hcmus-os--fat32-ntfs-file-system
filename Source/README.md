# FAT32 & NTFS Disk Explorer

This is a graphical tool for exploring the content of FAT32 and NTFS file systems on your Windows machine. It allows users to view directory trees and preview `.txt` files stored on accessible drives.

**Installation**

Before running the project, you need to install the required graphical library:

```bash
pip install PyQt5
```

💡 Make sure you have Python 3 installed. You can check by running:
```bash
python --version
```

**Permissions**

- This program requires elevated permissions to access low-level disk data (especially for internal drives). Please:
	+ Run your editor (e.g. VS Code) or terminal with Administrator privileges.
	+ For external disks (e.g. USB), admin access is not required.

**Usage**

Open a terminal in the project directory and run:
```bash
python main.py
```

**Usage Guide**
- The left panel displays the directory structure.
- Double-click on folder names to expand them.
	⚠️ Clicking the small arrow ❯ won't trigger expansion.
- The right panel shows:
	+ File/folder information (name, size, creation time)
	+ Text content (for .txt files only)

**Supported File Systems**
- FAT32
- NTFS

**Authors**
- Bui Minh Duy (23127040)
- Nguyen Thi Khanh Linh (23127082)