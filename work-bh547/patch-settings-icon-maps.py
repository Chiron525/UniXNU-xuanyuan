#!/usr/bin/env python3
"""Record IconServices buffer mapping failures in the temporary test kernel."""

import argparse
from pathlib import Path


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"Missing or ambiguous mapping code: {old.strip()}")
    return text.replace(old, new, 1)


def instrument_iokit(text: str) -> str:
    start = text.index("\nIOMemoryMap *\nIOUserClient::mapClientMemory64(")
    end = text.index("\nIOReturn\nIOUserClient::exportObjectToClient(", start)
    function = text[start:end]
    function = replace_once(function, "\nIOMemoryMap *\n", '\nextern "C" void proc_selfname(char *, int);\n\nIOMemoryMap *\n')
    condition = "\tif ((kIOReturnSuccess == err) && memory && !memory->hasSharingContext()) {"
    function = replace_once(function, condition, """\tconst bool hasDescriptor = (kIOReturnSuccess == err) && memory;
\tconst bool hasSharingContext = hasDescriptor && memory->hasSharingContext();
\tconst mach_vm_size_t bytes = hasDescriptor ? memory->getLength() : 0;
\tif (hasDescriptor && !hasSharingContext) {""")
    function = replace_once(function, "\treturn map;", """\tif (!strcmp(getMetaClass()->getClassName(), "AGXDeviceUserClient")) {
\t\tchar name[17] = {};
\t\tproc_selfname(name, sizeof(name));
\t\tif (!strcmp(name, "iconservicesagen")) {
\t\t\tstatic unsigned successfulSamples;
\t\t\tif (!map || __atomic_fetch_add(&successfulSamples, 1u, __ATOMIC_RELAXED) < 16u) {
\t\t\t\tkprintf("XGPU XICON MAP pid=%d type=%u descriptor=%#x sharing=%u bytes=%llu mapped=%llu flags=%#x ok=%u\\n",
\t\t\t\t    proc_selfpid(), type, (unsigned)err, (unsigned)hasSharingContext,
\t\t\t\t    (unsigned long long)bytes, (unsigned long long)(map ? map->getLength() : 0),
\t\t\t\t    mapFlags, (unsigned)(map != nullptr));
\t\t\t}
\t\t}
\t}
\treturn map;""")
    return text[:start] + function + text[end:]


def instrument_gpu(text: str) -> str:
    anchor = "        status=connection->locked(method,input,input_size,output,output_size);\n"
    return replace_once(text, anchor, anchor + """        if (method == NativeAdrenoMethodBoCpuMap && status && !strncmp(connection->name_, "iconservicesagen", 16)) {
            kprintf("XGPU XICON BO_CPU_MAP rc=%#x\\n", unsigned(status));
        }
""")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--gpu", action="store_true")
    args = parser.parse_args()
    transform = instrument_gpu if args.gpu else instrument_iokit
    args.source.write_text(transform(args.source.read_text()), newline="\n")


if __name__ == "__main__":
    main()
