import os
import struct

class FAT32:
    def __init__(self, file_path):
        self.file_path = file_path
        self.fd = open(file_path, 'rb')  
        self.boot_sector = self._read_boot_sector()
        self._parse_boot_sector() 

    def _read_boot_sector(self):
        self.fd.seek(0)
        return self.fd.read(512) 

    def _parse_boot_sector(self):
        bs = self.boot_sector
        self.bytes_per_sector = struct.unpack_from("<H", bs, 11)[0]
        self.sectors_per_cluster = bs[13]
        self.reserved_sector_count = struct.unpack_from("<H", bs, 14)[0]
        self.num_fats = bs[16]
        self.total_sectors = struct.unpack_from("<I", bs, 32)[0]
        self.fat_size = struct.unpack_from("<I", bs, 36)[0]
        self.root_cluster = struct.unpack_from("<I", bs, 44)[0]
        self.fs_type = bs[82:90].decode('ascii').strip()
        self.fat_offset = self.bytes_per_sector * self.reserved_sector_count
        self.data_region_offset = self.bytes_per_sector * (self.reserved_sector_count + self.num_fats * self.fat_size)

    def is_fat32(self):
        return self.fs_type == "FAT32"

    def get_cluster_offset(self, cluster_num):
        return self.data_region_offset + (cluster_num - 2) * self.sectors_per_cluster * self.bytes_per_sector

    def _get_short_name(self, entry):
        raw_name = entry[:11]
        name = raw_name[:8].decode('ascii', errors='ignore').rstrip()
        ext = raw_name[8:11].decode('ascii', errors='ignore').rstrip()
        
        case_flags = entry[12]
        name_is_lower = (case_flags & 0x08) != 0
        ext_is_lower = (case_flags & 0x10) != 0

        if name_is_lower:
            name = name.lower()
        if ext_is_lower:
            ext = ext.lower()

        if ext:
            return f"{name}.{ext}"
        return name

    def read_directory(self, cluster):
        entries = []
        offset = self.cluster_to_offset(cluster)
        self.fd.seek(offset)

        lfn_entries = []

        while True:
            entry = self.fd.read(32)
            if len(entry) < 32:
                break
            if entry[0] == 0x00:
                break  
            if entry[0] == 0xE5:
                lfn_entries.clear()
                continue  

            attr = entry[11]

            if attr == 0x0F:
                lfn_entries.append(entry)
                continue

            if lfn_entries:
                long_name = self._parse_lfn_entries(lfn_entries)
                lfn_entries.clear()
            else:
                long_name = self._get_short_name(entry)

            is_directory = (attr & 0x10) != 0
            first_cluster_hi = struct.unpack_from("<H", entry, 20)[0]
            first_cluster_lo = struct.unpack_from("<H", entry, 26)[0]
            first_cluster = (first_cluster_hi << 16) | first_cluster_lo
            file_size = struct.unpack_from("<I", entry, 28)[0]
            created_date = self._parse_date(entry[16:18])
            created_time = self._parse_time(entry[14:16])

            entries.append({
                'name': long_name,
                'is_dir': is_directory,
                'cluster': first_cluster,
                'size': file_size,
                'date': created_date,
                'time': created_time,
            })

        return entries

    def _parse_lfn_entries(self, lfn_entries):
        name_chars = []
        for entry in reversed(lfn_entries):
            name_chars.extend(self._get_lfn_part(entry))
        name = ''.join(name_chars)
        return name.strip('\x00').strip()

    def _get_lfn_part(self, entry):
        chars = []
        for i in [1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30]:
            ch = entry[i:i+2]
            if ch == b'\x00\x00' or ch == b'\xff\xff':
                break
            chars.append(struct.unpack('<H', ch)[0])
        return [chr(c) for c in chars]

    def _parse_date(self, date_bytes):
        date = struct.unpack_from("<H", date_bytes)[0]
        year = ((date >> 9) & 0x7F) + 1980
        month = (date >> 5) & 0x0F
        day = date & 0x1F
        return f"{year:04d}-{month:02d}-{day:02d}"

    def _parse_time(self, time_bytes):
        time = struct.unpack_from("<H", time_bytes)[0]
        hour = (time >> 11) & 0x1F
        minute = (time >> 5) & 0x3F
        second = (time & 0x1F) * 2
        return f"{hour:02d}:{minute:02d}:{second:02d}"

    def cluster_to_offset(self, cluster_num):
        first_data_sector = self.reserved_sector_count + (self.num_fats * self.fat_size)
        sector = first_data_sector + (cluster_num - 2) * self.sectors_per_cluster
        return sector * self.bytes_per_sector

    def read_file(self, start_cluster, size):
        data = bytearray()
        cluster_size = self.bytes_per_sector * self.sectors_per_cluster
        cluster = start_cluster

        while cluster < 0x0FFFFFF8 and len(data) < size:
            offset = self.cluster_to_offset(cluster)
            self.fd.seek(offset)
            to_read = min(cluster_size, size - len(data))
            data += self.fd.read(to_read)

            cluster = self._get_next_cluster(cluster)  

        return data.decode('utf-8', errors='replace')  

    def _get_next_cluster(self, cluster):
        entry_offset = self.fat_offset + cluster * 4
        sector_size = self.bytes_per_sector
        sector_start = entry_offset - (entry_offset % sector_size)
        offset_in_sector = entry_offset % sector_size

        print(f"[DEBUG] _get_next_cluster: cluster = {cluster}, entry_offset = {entry_offset}")
        print(f"[DEBUG] Sector start = {sector_start}, offset in sector = {offset_in_sector}")

        try:
            self.fd.seek(sector_start)
        except Exception as e:
            print(f"[DEBUG] Seek error at sector start {sector_start}: {e}")
            raise

        sector_data = self.fd.read(sector_size)
        if len(sector_data) < sector_size:
            raise ValueError(f"Không đọc đủ sector từ offset {sector_start}")

        raw_entry = sector_data[offset_in_sector : offset_in_sector + 4]
        if len(raw_entry) < 4:
            raise ValueError("Không đọc đủ 4 byte từ FAT entry")
        next_cluster = struct.unpack("<I", raw_entry)[0]
        print(f"[DEBUG] Raw next cluster value: {next_cluster}")
        return next_cluster & 0x0FFFFFFF 

    def print_info(self):
        print(f"Số byte/sector        : {self.bytes_per_sector}")
        print(f"Số sector/cluster     : {self.sectors_per_cluster}")
        print(f"Số sector dự trữ      : {self.reserved_sector_count}")
        print(f"Số bảng FAT           : {self.num_fats}")
        print(f"Tổng số sector        : {self.total_sectors}")
        print(f"Kích thước mỗi FAT    : {self.fat_size}")
        print(f"Root cluster          : {self.root_cluster}")
        print(f"FS Type               : {self.fs_type}")
        
        fat_start_sector = self.reserved_sector_count
        data_start_sector = self.reserved_sector_count + (self.num_fats * self.fat_size)
        bytes_per_cluster = self.bytes_per_sector * self.sectors_per_cluster
        fat_start_offset = fat_start_sector * self.bytes_per_sector
        data_start_offset = data_start_sector * self.bytes_per_sector
        root_dir_offset = data_start_offset + (self.root_cluster - 2) * bytes_per_cluster

        print("\n--- Thông tin tính thêm ---")
        print(f"Bắt đầu bảng FAT      : Sector {fat_start_sector} (Offset {fat_start_offset} bytes)")
        print(f"Bắt đầu Data Region   : Sector {data_start_sector} (Offset {data_start_offset} bytes)")
        print(f"Byte/cluster          : {bytes_per_cluster} bytes")
        print(f"Offset thư mục gốc    : {root_dir_offset} bytes (cluster {self.root_cluster})")


