import struct
from collections import defaultdict
import datetime

SECTOR_SIZE = 512

def ntfs_time_to_datetime(ntfs_time):
    return datetime.datetime(1601, 1, 1) + datetime.timedelta(microseconds=ntfs_time // 10)

class BootSector:
    def __init__(self, data):
        self.bytes_per_sector = struct.unpack_from("<H", data, 11)[0]
        self.sectors_per_cluster = data[13]
        self.mft_cluster = struct.unpack_from("<Q", data, 48)[0]
        self.mft_record_size_raw = data[64]
        self.mft_record_size = self.calculate_record_size(self.mft_record_size_raw, self.bytes_per_sector)

    def calculate_record_size(self, size_raw, bytes_per_sector):
        if size_raw < 0x80:
            return size_raw * bytes_per_sector
        else:
            return 2 ** (256 - size_raw)

class NTFSFileEntry:
    def __init__(self, record_number, record_data):
        self.record_number = record_number
        self.valid = record_data[0:4] == b'FILE'
        self.entry_type = "Unknown"
        self.filename = None
        self.parent_id = None
        self.created_time = None
        self.size = None     
        self.content = None  
        self.childs = []    

        if not self.valid:
            return


        offset = struct.unpack_from("<H", record_data, 20)[0]
        while offset < len(record_data):
            attr_type = struct.unpack_from("<I", record_data, offset)[0]
            if attr_type == 0x30:  #FILE_NAME attribute
                attr_len = struct.unpack_from("<I", record_data, offset + 4)[0]
                if attr_len < 50:
                    break
                content_offset = struct.unpack_from("<H", record_data, offset + 20)[0]
                content_start = offset + content_offset

                created_raw = struct.unpack_from("<Q", record_data, content_start + 8)[0]
                self.created_time = ntfs_time_to_datetime(created_raw)

                parent_ref_bytes = record_data[content_start: content_start + 6]
                self.parent_id = int.from_bytes(parent_ref_bytes, byteorder="little")

                if self.parent_id == 0:
                    self.parent_id = 5

                # Parse Flags từ FILE_NAME content
                flags = struct.unpack_from("<I", record_data, content_start + 56)[0]
                self.entry_type = "Folder" if (flags & 0x10000000) else "File"

                # Parse file name
                name_len = record_data[content_start + 64]
                name_offset = content_start + 66
                try:
                    self.filename = record_data[name_offset:name_offset + name_len * 2].decode('utf-16le')
                except Exception:
                    self.filename = None
                break
            elif attr_type == 0xFFFFFFFF:
                break
            else:
                attr_len = struct.unpack_from("<I", record_data, offset + 4)[0]
                if attr_len == 0:
                    break
                offset += attr_len

        # Parse DATA attribute, lấy kích thước và nội dung nếu có
        data_info = self._parse_data_attribute(record_data)
        if data_info:
            if data_info.get("non_res_flag") == 0:
                self.size = data_info.get("content_size")
                self.content = data_info.get("content")
            else:
                self.size = data_info.get("real_size")

    def _parse_data_attribute(self, record_data):
        offset = struct.unpack_from("<H", record_data, 20)[0]
        data_info = None
        while offset < len(record_data):
            attr_type = struct.unpack_from("<I", record_data, offset)[0]
            if attr_type == 0x80:
                attr_len = struct.unpack_from("<I", record_data, offset + 4)[0]
                if attr_len < 20:
                    break
                non_res_flag = record_data[offset + 8]
                if non_res_flag == 0x00:
                    content_size = struct.unpack_from("<I", record_data, offset + 16)[0]
                    content_offset = struct.unpack_from("<H", record_data, offset + 20)[0]
                    content_start = offset + content_offset
                    content = record_data[content_start: content_start + content_size]
                    data_info = {"non_res_flag": 0, "content_size": content_size, "content": content}
                else:
                    #non-resident
                    real_size = struct.unpack_from("<Q", record_data, offset + 48)[0]
                    data_info = {"non_res_flag": 1, "real_size": real_size}
                break
            elif attr_type == 0xFFFFFFFF:
                break
            else:
                attr_len = struct.unpack_from("<I", record_data, offset + 4)[0]
                if attr_len == 0:
                    break
                offset += attr_len
        return data_info

    def __repr__(self):
        return f"<{self.entry_type} {self.filename} (ID: {self.record_number})>"

class NTFS:
    def __init__(self, path):
        self.path = path
        self.disk = open(path, 'rb')
        self.boot_sector = None
        self.bytes_per_cluster = None
        self.entries = {}

    def read_boot_sector(self):
        self.disk.seek(0)
        data = self.disk.read(SECTOR_SIZE)
        if data[3:11] != b'NTFS    ':
            raise Exception("Not an NTFS partition")
        self.boot_sector = BootSector(data)
        self.bytes_per_cluster = self.boot_sector.bytes_per_sector * self.boot_sector.sectors_per_cluster

    def read_mft_record(self, record_number):
        try:
            mft_offset = self.boot_sector.mft_cluster * self.bytes_per_cluster
            record_offset = record_number * self.boot_sector.mft_record_size
            absolute_offset = mft_offset + record_offset
            self.disk.seek(absolute_offset)
            data = self.disk.read(self.boot_sector.mft_record_size)
            if data[0:4] != b'FILE':
                return None
            return data
        except Exception:
            return None

    def read_all_entries(self, max_empty=50):
        empty_count = 0
        i = 0
        while empty_count < max_empty:
            data = self.read_mft_record(i)
            if data and data[0:4] == b'FILE':
                entry = NTFSFileEntry(i, data)
                if entry.valid and entry.filename:
                    self.entries[i] = entry
                empty_count = 0
            else:
                empty_count += 1
            i += 1

    def build_directory_tree(self):
        tree = defaultdict(list)
        self.orphan_entries = []

        for entry in self.entries.values():
            pid = entry.parent_id if entry.parent_id is not None else 5
            if pid not in self.entries:
                self.orphan_entries.append((pid, entry))
            tree[pid].append(entry)

        if self.orphan_entries:
            print(f"[NTFS] Có {len(self.orphan_entries)} entry không tìm thấy parent_id trong danh sách entry.")

        return tree

    def print_tree(self, parent_id=5, level=0, tree=None, visited_entries=None):
        if tree is None:
            tree = self.build_directory_tree()
        if visited_entries is None:
            visited_entries = set()

        if parent_id not in tree:
            return

        for entry in tree[parent_id]:
            if entry.record_number in visited_entries:
                continue 

            visited_entries.add(entry.record_number)

            indent = '    ' * level
            time_str = f" | Created: {entry.created_time}" if entry.created_time else ""
            size_str = f" | Size: {entry.size} bytes" if entry.entry_type == "File" and entry.size is not None else ""
            print(f"{indent}- [{entry.entry_type}] {entry.filename} (ID: {entry.record_number}){time_str}{size_str}")

            if entry.entry_type == "Folder":
                self.print_tree(entry.record_number, level + 1, tree, visited_entries)



    def parse_data_runs(self, data_runs):
        file_data = b""
        current_cluster = 0
        pos = 0
        while pos < len(data_runs):
            header = data_runs[pos]
            pos += 1
            if header == 0:
                break 
            run_length_size = header & 0x0F
            run_offset_size = (header >> 4) & 0x0F

            if pos + run_length_size > len(data_runs):
                break
            run_length = int.from_bytes(data_runs[pos: pos + run_length_size], byteorder='little', signed=False)
            pos += run_length_size

            if pos + run_offset_size > len(data_runs):
                break
            run_offset = int.from_bytes(data_runs[pos: pos + run_offset_size], byteorder='little', signed=True)
            pos += run_offset_size

            if current_cluster + run_offset < 0:
                break
            current_cluster += run_offset

            offset = current_cluster * self.bytes_per_cluster
            length = run_length * self.bytes_per_cluster

            self.disk.seek(offset)
            chunk = self.disk.read(length)
            file_data += chunk

        return file_data

    def extract_txt_content(self, entry):
        data = self.read_mft_record(entry.record_number)
        if not data:
            return None
        
        offset = struct.unpack_from("<H", data, 20)[0]
        while offset < len(data):
            attr_type = struct.unpack_from("<I", data, offset)[0]
            if attr_type == 0x80: 
                non_res_flag = data[offset + 8]
                if non_res_flag == 0x00:
                    content_size = struct.unpack_from("<I", data, offset + 16)[0]
                    content_offset = struct.unpack_from("<H", data, offset + 20)[0]
                    content_start = offset + content_offset
                    entry.size = content_size
                    return data[content_start: content_start + content_size].decode(errors='ignore')
                else:
                    run_offset = struct.unpack_from("<H", data, offset + 32)[0]
                    run_start = offset + run_offset
                    run_data = data[run_start:]
                    content = self.parse_data_runs(run_data)
                    entry.size = len(content)
                    try:
                        return content.decode(errors='ignore')
                    except:
                        return None
            elif attr_type == 0xFFFFFFFF:
                break
            else:
                attr_len = struct.unpack_from("<I", data, offset + 4)[0]
                if attr_len == 0:
                    break
                offset += attr_len
        return None

    def get_entry_by_name(self, filename):
        for entry in self.entries.values():
            if entry.filename == filename:
                return entry
        return None

    def close(self):
        self.disk.close()