#!/usr/bin/env python3
"""usb-diag: publish the USB role machine's state on the provider for ioreg (diagnostic build only).
Usage: usb-diag.py <device checkout root>"""
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else 'device'
PATH = ROOT + '/drivers/QcomDwc3/QcomDwc3.cpp'

FUNCS = "\nstatic QcomDwc3Nub *gPubNub = nullptr;\nstatic uint32_t gPubTick = 0;\nstatic void usbSet(const char *key, unsigned long long value, unsigned bits) {\n    if (gPubNub) gPubNub->setProperty(key, value, bits);\n}\n// usb=4: what the role machine and the port manager see, published on the provider so the system side can read it with ioreg.\nstatic void publishUsbStats() {\n    if (!gPubNub) return;\n    usbSet(\"usb-stage\", (unsigned long long)(uint32_t)native_usb_stats[0], 32);\n    usbSet(\"usb-role\", (unsigned long long)(native_usb_stats[44] & 0xffu), 32);\n    usbSet(\"usb-wanted\", (unsigned long long)((native_usb_stats[44] >> 8) & 0xffu), 32);\n    usbSet(\"usb-core-role\", (unsigned long long)((native_usb_stats[44] >> 16) & 0xffu), 32);\n    usbSet(\"usb-role-changes\", (unsigned long long)native_usb_stats[45], 32);\n    usbSet(\"usb-vbus\", (unsigned long long)(uint32_t)(gVbusOn + 2), 32);\n    usbSet(\"usb-ucsi-state\", (unsigned long long)(native_usb_stats[40] & 0xffffu), 32);\n    usbSet(\"usb-ucsi-version\", (unsigned long long)(native_usb_stats[40] >> 16), 32);\n    usbSet(\"usb-ucsi-status\", (unsigned long long)native_usb_stats[41], 32);\n    usbSet(\"usb-ucsi-cci\", (unsigned long long)native_usb_stats[42], 32);\n    usbSet(\"usb-ucsi-changes\", (unsigned long long)(native_usb_stats[43] & 0xffffu), 32);\n    usbSet(\"usb-ucsi-errors\", (unsigned long long)(native_usb_stats[43] >> 16), 32);\n    usbSet(\"usb-ucsi-partner\", (unsigned long long)gUcsi.partner, 32);\n    usbSet(\"usb-ucsi-valid\", (unsigned long long)gUcsi.status_valid, 32);\n    usbSet(\"usb-ucsi-connected\", (unsigned long long)gUcsi.connected, 32);\n    usbSet(\"usb-ucsi-srcreq\", (unsigned long long)gUcsi.source_requested, 32);\n    usbSet(\"usb-ucsi-srcerr\", (unsigned long long)gUcsi.source_error, 32);\n    usbSet(\"usb-ucsi-dhreq\", (unsigned long long)gUcsi.data_host_requested, 32);\n    usbSet(\"usb-ucsi-dherr\", (unsigned long long)gUcsi.data_host_error, 32);\n    usbSet(\"usb-host-load\", (unsigned long long)(native_usb_stats[46] & 0xffffu), 32);\n    usbSet(\"usb-host-power\", (unsigned long long)((native_usb_stats[46] >> 8) & 0xffu), 32);\n    usbSet(\"usb-xhci-cmd\", (unsigned long long)native_usb_stats[47], 32);\n    usbSet(\"usb-xhci-sts\", (unsigned long long)native_usb_stats[48], 32);\n    usbSet(\"usb-xhci-portsc\", (unsigned long long)native_usb_stats[49], 32);\n    usbSet(\"usb-xhci-portsc2\", (unsigned long long)native_usb_stats[50], 32);\n    usbSet(\"usb-devices\", (unsigned long long)native_usb_stats[52], 32);\n    usbSet(\"usb-last-device\", (unsigned long long)native_usb_stats[53], 32);\n}\n"

EDITS = [
    ('\nvoid hostStats() {', '\n' + FUNCS + '\nvoid hostStats() {'),
    ('        gDeviceNub = nub;\n        gActiveNub = nub;\n',
     '        gDeviceNub = nub;\n        gActiveNub = nub;\n        gPubNub = nub;\n'),
    ('                hostStats();\n', '                hostStats();\n                publishUsbStats();\n'),
    ('    native_usb_stats[45] = native_usb_stats[45] + 1;\n',
     '    native_usb_stats[45] = native_usb_stats[45] + 1;\n    publishUsbStats();\n'),
    ('    native_usb_stats[43] = gUcsi.changes | gUcsi.errors << 16;\n',
     '    native_usb_stats[43] = gUcsi.changes | gUcsi.errors << 16;\n    if (!(++gPubTick % 50)) publishUsbStats();\n'),
    ('extern "C" void qcom_dwc3_vbus(int online) {\n    gVbusOn = online != 0;\n    cableChanged();\n}',
     'extern "C" void qcom_dwc3_vbus(int online) {\n    gVbusOn = online != 0;\n    cableChanged();\n    publishUsbStats();\n}'),
    ('        cableChanged();\n        stage(12);\n',
     '        cableChanged();\n        publishUsbStats();\n        stage(12);\n'),
]

with open(PATH, 'r', encoding='utf-8') as handle:
    text = handle.read()
for old, new in EDITS:
    if text.count(old) != 1:
        sys.exit('usb-diag: anchor count %d for %r' % (text.count(old), old[:40]))
    text = text.replace(old, new, 1)
with open(PATH, 'w', encoding='utf-8') as handle:
    handle.write(text)
print('usb-diag: patched', PATH)
