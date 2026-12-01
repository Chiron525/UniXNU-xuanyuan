"""Build late-bound UFS classes using the 24A446 source-build compile records."""
import importlib.util
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys

tree, repo, old, local, out = map(Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(tree / 'scripts'))
spec = importlib.util.spec_from_file_location('compile', tree / 'scripts/build-sheng-source-drivers.py')
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
verified = repo / 'UniXNU/kits/VerifiedRoot'
source = (tree / 'refer/IOStorageFamily/IOBlockStorageDevice.cpp').read_text()
old_macro = 'OSDefineMetaClassAndAbstractStructors(IOBlockStorageDevice,IOService)'
assert source.count(old_macro) == 1
base = out / 'IOBlockStorageDevice.cpp'
base.write_text(source.replace(old_macro, '''
extern "C" const OSMetaClass *native_source_storage_parent(void);
OSDefineMetaClassWithInit(IOBlockStorageDevice, IOService, )
IOBlockStorageDevice::MetaClass::MetaClass()
    : OSMetaClass("UniXNUBlockStorageDevice", native_source_storage_parent(), sizeof(IOBlockStorageDevice)) {}
OSDefineAbstractStructors(IOBlockStorageDevice, IOService)
OSDefineOperatorMethods(IOBlockStorageDevice)
'''))
key = (repo / 'UniXNU-sheng/scripts/policies/ipados-27.0.1-24A446/OS/trusted-key.bin').read_bytes()
assert len(key) == 395
assert key == (repo / 'UniXNU-sheng/scripts/policies/ipados-27.0.1-24A446/SystemOS/trusted-key.bin').read_bytes()
anchor = out / 'RootAnchor.c'
anchor.write_text('const unsigned char verified_root_key[395] = {' + ','.join(map(str, key)) + '};\n')
obj = tree / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'
cpp = json.JSONDecoder().raw_decode((obj / 'iokit/DEVELOPMENT/IOPlatformExpert.cpo.json').read_text())[0]
c = json.JSONDecoder().raw_decode((obj / 'osfmk/DEVELOPMENT/startup.o.json').read_text())[0]
incs = []
for p in (tree / '.cache/xnu-work/osfmk', tree / 'build/storage-abi/include', verified / 'include',
          Path('/mnt/f/UniXNU/work-bh547/src'), local, tree / '.cache/fakeroot/usr/local/include/corecrypto'):
    incs += ['-I', str(p)]
transport = Path('/mnt/f/UniXNU/work-bh547/src/DadaUfs.cpp')
incs += ['-I', str(repo / 'board-drivers/DadaUfs27')]
translated_dma = os.environ.get('BH547_TRANSLATED_DMA') == '1'
if translated_dma:
    smmu = old / 'adreno-host-deps/smmu-legacy-src'
    incs += ['-I', str(smmu)]
ram_sources = repo / 'UniXNU/drivers/RamBlock'
ram = out / 'NativeRamBlock.cpp'
shutil.copyfile(ram_sources / ram.name, ram)
subprocess.run(['patch', '--batch', '-p1', '-i', local / 'ramblock-xuanyuan-optional-hooks.patch'],
               cwd=out, check=True)
incs += ['-I', str(ram_sources)]
paths = [base, transport, ram, local / 'XuanyuanStorageStart.cpp', repo / 'UniXNU-sheng/package/SourceRootBinding.cpp',
         Path('/mnt/f/UniXNU/work-bh547/src/CompressedRoot.c'), anchor, verified / 'src/verified_root.c', verified / 'adapters/xnu_crypto.c',
         Path('/mnt/f/UniXNU/work-bh547/src/QcomUfsDma.c'),
         old / 'UniXNU-sm8750-common/kits/Sm8750Platform/SmmuLease.c']
if translated_dma:
    paths.append(transport.with_name('AppsSmmuDmaPort.cpp'))
    # Runtime links storage before the late board adapters. Use the same
    # ArmSmmu4K snapshot as those adapters and link it at the earlier stage.
    smmu_sources = sorted(smmu.glob('ArmSmmu4K*.c'))
    if len(smmu_sources) != 8:
        raise RuntimeError('The selected ArmSmmu4K snapshot is incomplete')
    paths.extend(smmu_sources)
objects = []
prefix_map = os.environ.get('BH547_STORAGE_PREFIX_MAP')
for path in paths:
    dst = out / (path.stem + '.o')
    flags = ['-Wno-missing-designated-field-initializers', '-Wno-unknown-attributes']
    if prefix_map:
        flags.append(f'-ffile-prefix-map={prefix_map}')
    if path == transport:
        flags += ['-DNATIVE_VERIFIED_BLOCK=1', '-DXNU_KERNEL_PRIVATE=1']
        if translated_dma:
            flags += ['-DBH547_TRANSLATED_DMA=1']
    if path.name == "QcomUfsDma.c":
        flags += ["-Wno-unused-variable", "-Wno-unused-but-set-variable"]
    if path == base:
        flags += ['-Wno-error']
    record = c if path.suffix == '.c' else cpp
    args = build.compile_command(record, path, dst, incs, flags)
    run = subprocess.run(args, cwd=record['directory'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (out / (path.stem + '.log')).write_text(run.stdout)
    if run.returncode:
        print(run.stdout, file=sys.stderr)
        raise SystemExit(run.returncode)
    if path in (base, transport, ram):
        late = dst.with_suffix('.late.o')
        subprocess.run([repo / 'clang-ptrauth/build/bin/llvm-objcopy', '--remove-section=__DATA,__mod_init_func',
                        '--globalize-symbol=__GLOBAL__sub_I_' + path.name, dst, late], check=True)
        dst = late
    objects.append(dst)
subprocess.run(['/opt/unixnu-linux/CommandLineTools/usr/bin/ar', 'rcs', out / 'libXuanyuanStorage.a', *objects], check=True)
