import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else 'UniXNU')
p = root / 'drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c'
s = p.read_text()


def sub(old, new):
    global s
    n = s.count(old)
    if n != 1:
        raise SystemExit('anchor count %d for: %s' % (n, old[:70]))
    s = s.replace(old, new, 1)


PAINTER = """STATIC
VOID
DarwinPaint (
  UINT64  Base,
  UINT64  Row,
  UINT64  Width,
  UINT64  Height,
  UINT64  From,
  UINT64  To,
  UINT32  Color
  )
{
  UINT64  Y;
  UINT64  X;
  UINT32  *Pixels;

  if ((Base == 0) || (Row == 0) || (Width == 0) || (Height == 0) || (Width > (Row / 4))) {
    return;
  }
  if (From > Height) { From = Height; }
  if (To > Height) { To = Height; }
  for (Y = From; Y < To; Y++) {
    Pixels = (UINT32 *)(UINTN)(Base + Y * Row);
    for (X = 0; X < Width; X++) {
      Pixels[X] = Color;
    }
  }
}

"""

sub('STATIC\nEFI_STATUS\nEFIAPI\nBoot (',
    PAINTER + 'STATIC\nEFI_STATUS\nEFIAPI\nBoot (')

sub('for (Attempt = 0; Attempt < 3; Attempt++) {\n    MapSize = Capacity;',
    'for (Attempt = 0; Attempt < 8; Attempt++) {\n    MapSize = Capacity;\n'
    '    DarwinPaint (Video[0], Video[2], Video[3], Video[4], 0, Video[4] / 16, 0x00FFFFFFU);')

sub('    Status = gBS->GetMemoryMap (&MapSize, Map, &Key, &Stride, &Version);',
    '    Status = gBS->GetMemoryMap (&MapSize, Map, &Key, &Stride, &Version);\n'
    '    if (!EFI_ERROR (Status)) {\n'
    '      DarwinPaint (Video[0], Video[2], Video[3], Video[4], Video[4] / 16, Video[4] / 16 * 2, 0x0000FFFFU);\n'
    '    }')

sub('    Status = gBS->ExitBootServices (mImage, Key);',
    '    DarwinPaint (Video[0], Video[2], Video[3], Video[4], Video[4] / 16 * 2, Video[4] / 16 * 3, 0x00FFFF00U);\n'
    '    Status = gBS->ExitBootServices (mImage, Key);\n'
    '    DarwinPaint (Video[0], Video[2], Video[3], Video[4], Video[4] / 16 * 3, Video[4],\n'
    '                 EFI_ERROR (Status) ? ((Status == EFI_INVALID_PARAMETER) ? 0x00FF0000U : 0x00FF00FFU) : 0x0000FF00U);\n'
    '    if (EFI_ERROR (Status)) { Print (L"DARWINBOOT: ExitBootServices failed 0x%lx\\n", (UINT64)Status); }')

sub('  Print (L"DARWINBOOT: inputs validated; exiting boot services\\n");',
    '  Print (L"DARWINBOOT: inputs validated; exiting boot services\\n");\n'
    '  Print (L"DARWINBOOT: diag beacons white=map cyan=described yellow=call red=invalid magenta=other green=ok\\n");')

p.write_text(s)
print('darwinboot beacons patched, bytes', len(s))
