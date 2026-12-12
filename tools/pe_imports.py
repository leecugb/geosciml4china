"""List PE DLL imports without loading or executing the inspected binary."""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path


def imports(path: Path) -> list[str]:
    data = path.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("not a PE file")
    section_count = struct.unpack_from("<H", data, pe + 6)[0]
    optional_size = struct.unpack_from("<H", data, pe + 20)[0]
    optional = pe + 24
    magic = struct.unpack_from("<H", data, optional)[0]
    directory = optional + (112 if magic == 0x20B else 96)
    section_table = optional + optional_size
    sections = []
    for index in range(section_count):
        offset = section_table + index * 40
        virtual_size, virtual_address, raw_size, raw_offset = struct.unpack_from("<IIII", data, offset + 8)
        sections.append((virtual_address, max(virtual_size, raw_size), raw_offset))

    def rva(value: int) -> int:
        for address, size, raw in sections:
            if address <= value < address + size:
                return raw + value - address
        raise ValueError(f"RVA outside sections: {value:#x}")

    names = []
    for directory_index in (1,):
        table_rva, table_size = struct.unpack_from("<II", data, directory + directory_index * 8)
        if not table_rva or not table_size:
            continue
        table = rva(table_rva)
        for index in range(4096):
            descriptor = table + index * 20
            fields = struct.unpack_from("<IIIII", data, descriptor)
            if not any(fields):
                break
            name_offset = rva(fields[3])
            end = data.index(b"\0", name_offset)
            name = data[name_offset:end].decode("ascii", "replace")
            if name not in names:
                names.append(name)

    # Delay-load descriptors are 32 bytes and use a different name slot.
    delay_rva, delay_size = struct.unpack_from("<II", data, directory + 13 * 8)
    if delay_rva and delay_size:
        image_base = struct.unpack_from("<Q" if magic == 0x20B else "<I", data, optional + (24 if magic == 0x20B else 28))[0]
        table = rva(delay_rva)
        for index in range(4096):
            fields = struct.unpack_from("<IIIIIIII", data, table + index * 32)
            if not any(fields):
                break
            name_rva = fields[1] if fields[0] & 1 else fields[1] - image_base
            name_offset = rva(name_rva)
            end = data.index(b"\0", name_offset)
            name = data[name_offset:end].decode("ascii", "replace")
            if name not in names:
                names.append(name)
    return names


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--resolve":
        roots = [Path(argument).resolve() for argument in sys.argv[2:]]
        prefix = Path(sys.executable).resolve().parent
        search = [
            roots[0].parent,
            prefix / "Library" / "lib" / "qt6" / "bin",
            prefix / "Library" / "bin",
            Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32",
        ]
        queue = list(roots)
        seen = set()
        missing = set()
        while queue:
            module = queue.pop(0)
            key = str(module).casefold()
            if key in seen:
                continue
            seen.add(key)
            try:
                names = imports(module)
            except Exception as exc:
                print(f"parse error {module}: {exc}")
                continue
            for name in names:
                lowered = name.casefold()
                if lowered.startswith(("api-ms-", "ext-ms-")):
                    continue
                resolved = next((directory / name for directory in search if (directory / name).is_file()), None)
                if resolved is None:
                    missing.add(name)
                elif Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" not in resolved.parents:
                    queue.append(resolved)
        print(f"scanned={len(seen)} modules")
        print("missing:")
        for name in sorted(missing, key=str.casefold):
            print("  " + name)
    else:
        for argument in sys.argv[1:]:
            path = Path(argument)
            print(path)
            for name in imports(path):
                print("  " + name)
