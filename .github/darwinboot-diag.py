import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else 'UniXNU')
p = root / 'drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c'
s = p.read_text()


def sub(old, new):
    global s
    if old not in s:
        raise SystemExit('anchor missing: ' + old[:70])
    s = s.replace(old, new, 1)


sub('for (Attempt = 0; Attempt < 3; Attempt++) {',
    'for (Attempt = 0; Attempt < 8; Attempt++) {')

sub('    Status = gBS->GetMemoryMap (&MapSize, Map, &Key, &Stride, &Version);',
    '    Status = gBS->GetMemoryMap (&MapSize, Map, &Key, &Stride, &Version);\n'
    '    Print (L"DARWINBOOT: map attempt %lu status 0x%lx use 0x%lx stride 0x%lx\\n",\n'
    '           (UINT64)Attempt + 1, (UINT64)Status, (UINT64)MapSize, (UINT64)Stride);')

sub('    Status = gBS->ExitBootServices (mImage, Key);',
    '    Print (L"DARWINBOOT: calling ExitBootServices map 0x%lx\\n", (UINT64)MapSize);\n'
    '    Status = gBS->ExitBootServices (mImage, Key);\n'
    '    if (EFI_ERROR (Status)) { Print (L"DARWINBOOT: ExitBootServices failed 0x%lx\\n", (UINT64)Status); }')

sub('      DarwinDescribeInputs (Map, &MapSize, Capacity, Stride, Address, WindowSize, Excluded != NULL, Inputs);',
    '      DarwinDescribeInputs (Map, &MapSize, Capacity, Stride, Address, WindowSize, Excluded != NULL, Inputs);\n'
    '      Print (L"DARWINBOOT: inputs described\\n");')

p.write_text(s)
print('darwinboot diagnostics patched, bytes', len(s))
