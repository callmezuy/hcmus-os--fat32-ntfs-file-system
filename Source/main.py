from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QTreeWidget, QTreeWidgetItem,
    QWidget, QVBoxLayout, QLabel, QTextEdit, QFileDialog, QSplitter
)
from PyQt5.QtCore import Qt
from FAT32 import FAT32
from NTFS import NTFS
import sys

class DiskExplorer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Disk Explorer (FAT32 & NTFS)")
        self.setGeometry(300, 400, 2100, 1200)

        self.disk_tree = QTreeWidget()
        self.disk_tree.setHeaderLabels(["Tên", "Loại", "Size", "Ngày", "Giờ"])
        self.disk_tree.setColumnWidth(0, 680)  # Cột "Tên"
        self.disk_tree.setColumnWidth(1, 150)  # "Loại"
        self.disk_tree.setColumnWidth(2, 160)  # "Size"
        self.disk_tree.setColumnWidth(3, 170)  # "Ngày"
        self.disk_tree.setColumnWidth(4, 140)  # "Giờ"
        self.disk_tree.itemClicked.connect(self.on_item_clicked)

        self.info_label = QLabel("Thông tin:")
        self.content_box = QTextEdit()
        self.content_box.setReadOnly(True)

        right_panel = QWidget()
        right_layout = QVBoxLayout()
        right_layout.addWidget(self.info_label)
        right_layout.addWidget(self.content_box)
        right_panel.setLayout(right_layout)

        splitter = QSplitter()
        splitter.addWidget(self.disk_tree)
        splitter.addWidget(right_panel)
        splitter.setSizes([1300, 800]) 
        self.setCentralWidget(splitter)

        self.load_disks()

    def load_disks(self):

        #Quét ổ đĩa từ A đến Z
        for letter in map(chr, range(ord('A'), ord('Z') + 1)):
            path = f"\\\\.\\{letter}:"
            try:
                fat = FAT32(path)
                if fat.is_fat32():
                    item = QTreeWidgetItem([f"{letter}:", "FAT32"])
                    item.setData(0, Qt.UserRole, {"type": "FAT32", "path": path, "fat": fat, "cluster": fat.root_cluster})
                    self.disk_tree.addTopLevelItem(item)
                    self.add_fat_directory(fat, fat.root_cluster, item)
                    continue
            except Exception as e:
                pass

            try:
                ntfs = NTFS(path)
                ntfs.read_boot_sector()
                ntfs.read_all_entries()
                item = QTreeWidgetItem([f"{letter}:", "NTFS"])
                item.setData(0, Qt.UserRole, {"type": "NTFS", "path": path, "ntfs": ntfs, "root": 5})
                self.disk_tree.addTopLevelItem(item)
                self.add_ntfs_directory(ntfs, 5, item)
            except Exception as e:
                continue

    def add_fat_directory(self, fat, cluster, parent_item):
        try:
            entries = fat.read_directory(cluster)
            for entry in entries:
                entry_type = "Thư mục" if entry['is_dir'] else "Tập tin"
                size = str(entry['size']) if not entry['is_dir'] else ""
                item = QTreeWidgetItem([
                    entry['name'], entry_type, size, entry['date'], entry['time']
                ])
                item.setData(0, Qt.UserRole, {"type": "FAT32", "entry": entry, "fat": fat})
                parent_item.addChild(item)
                if entry['is_dir']:
                    dummy = QTreeWidgetItem(["..."])
                    item.addChild(dummy)
        except Exception as e:
            print(f"[FAT32 Load Error] {e}")

    def add_ntfs_directory(self, ntfs, parent_id, parent_item, visited_entries=None):
        if visited_entries is None:
            visited_entries = set()

        try:
            tree = ntfs.build_directory_tree()
        except Exception as e:
            print(f"[NTFS Error] Lỗi khi build cây thư mục: {e}")
            return

        if parent_id not in tree:
            print(f"[NTFS Error] Không tìm thấy entry nào có parent_id = {parent_id}")
            return

        for entry in tree[parent_id]:
            try:
                if entry.record_number in visited_entries:
                    continue

                visited_entries.add(entry.record_number)

                entry_type = "Thư mục" if entry.entry_type == "Folder" else "Tập tin"
                size = str(entry.size) if hasattr(entry, 'size') and entry.entry_type != "Folder" else ""
                date = entry.created_time.strftime("%Y-%m-%d") if entry.created_time else ""
                time_str = entry.created_time.strftime("%H:%M:%S") if entry.created_time else ""

                item = QTreeWidgetItem([
                    entry.filename, entry_type, size, date, time_str
                ])
                item.setData(0, Qt.UserRole, {"type": "NTFS", "entry": entry, "ntfs": ntfs})
                parent_item.addChild(item)

                if entry.entry_type == "Folder":
                    dummy = QTreeWidgetItem(["..."])
                    item.addChild(dummy)
            except Exception as e:
                print(f"[NTFS Error] Lỗi khi xử lý entry ID {getattr(entry, 'record_number', '?')}: {e}")

    def on_item_clicked(self, item, column):
        data = item.data(0, Qt.UserRole)
        if not data:
            return

        fs_type = data.get("type")
        fs = data.get("fat") if fs_type == "FAT32" else data.get("ntfs")
        entry = data.get("entry")

        if fs_type == "FAT32":
            if entry:
                if entry.get("is_dir") and item.childCount() == 1 and item.child(0).text(0) == "...":
                    item.removeChild(item.child(0))
                    self.add_fat_directory(fs, entry.get("cluster"), item)
                info = (
					f"Tên: {entry.get('name', '')}\n"
					f"Loại: {'Thư mục' if entry.get('is_dir') else 'Tập tin'}\n"
					f"Kích thước: {entry.get('size', '')} bytes\n"
					f"Ngày tạo: {entry.get('date', '')}\n"
					f"Giờ tạo: {entry.get('time', '')}\n"
				)
                self.info_label.setText(info)
                if not entry.get("is_dir") and entry.get("name", "").lower().endswith(".txt"):
                    try:
                        content = fs.read_file(entry.get("cluster"), entry.get("size"))
                        self.content_box.setPlainText(content)
                    except Exception as e:
                        self.content_box.setPlainText(f"[Lỗi khi đọc file]: {e}")
                else:
                    self.content_box.setPlainText("")

        elif fs_type == "NTFS":
            if entry:
				#xu li dummy node
                if entry.entry_type == "Folder" and item.childCount() == 1 and item.child(0).text(0) == "...":
                    item.removeChild(item.child(0))
                    self.add_ntfs_directory(fs, entry.record_number, item)

                try:
                    filename = getattr(entry, "filename", "")
                    entry_type = getattr(entry, "entry_type", "")
                    size = getattr(entry, "size", "")
                    created_time = getattr(entry, "created_time", None)
                    date = created_time.strftime("%Y-%m-%d") if created_time else ""
                    time_str = created_time.strftime("%H:%M:%S") if created_time else ""
                    info = (
						f"Tên: {filename}\n"
						f"Loại: {entry_type}\n"
						f"Kích thước: {size} bytes\n"
						f"Ngày tạo: {date}\n"
						f"Giờ tạo: {time_str}\n"
					)
                    self.info_label.setText(info)
                    if entry_type == "File" and filename.lower().endswith(".txt"):
                        try:
                            content = fs.extract_txt_content(entry)
                            self.content_box.setPlainText(content if content else "")
                        except Exception as e:
                            self.content_box.setPlainText(f"[Lỗi khi đọc file NTFS]: {e}")
                    else:
                        self.content_box.setPlainText("")
                except Exception as e:
                    self.content_box.setPlainText(f"[Lỗi khi xử lý thông tin NTFS]: {e}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = DiskExplorer()
    window.show()
    sys.exit(app.exec_())
