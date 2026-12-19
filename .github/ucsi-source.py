
import sys, re
import os
root = sys.argv[1] if len(sys.argv) > 1 else 'device'
p = os.path.join(root, 'drivers/QcomDwc3/QcomUcsi.h') if os.path.isdir(root) else root
s = open(p).read()
orig = s

def rep(old, new):
    global s
    if old not in s:
        sys.exit('ucsi-source: anchor not found: %r' % old[:60])
    if s.count(old) != 1:
        sys.exit('ucsi-source: anchor not unique: %r' % old[:60])
    s = s.replace(old, new)

# 1) constants: power role source (UCSI_SET_PDR 0x0b, connector 1, role source = 1 << 23)
rep("""static const uint64_t kUcsiReset""",
    """static const uint64_t kUcsiSource = 0x0bull | 1ull << 16 | 1ull << 23 | 1ull << 25;
static const uint64_t kUcsiReset""")

# 2) states
rep("    kUcsiSetDataHost, kUcsiAckDataHost, kUcsiFailed",
    "    kUcsiSetDataHost, kUcsiAckDataHost, kUcsiSetSource, kUcsiAckSource, kUcsiFailed")

# 3) struct fields
rep("    int data_host_requested, data_host_error, connect_change_latched;",
    "    int data_host_requested, data_host_error, connect_change_latched;\n    int source_requested, source_error;")

# 4) request helper, right after ucsi_command
rep("""/* A complete read answer. */""",
    """/* The cable carries a peripheral: ask the port manager to supply VBUS, which is what powers a
 * U disk. Without it the firmware keeps its own PD/CC power decision and the port can stay a sink. */
static inline uint32_t ucsi_request_source(struct QcomUcsi *u, uint8_t *out) {
    if (u->state != kUcsiReady || !u->connected || !u->usb || u->source_requested || u->source_error) return 0;
    if (u->partner != kUcsiPartnerUfp && u->partner != kUcsiPartnerCableUfp) return 0;
    /* Linux ucsi_pr_swap: already supplying power means there is no role swap to ask for. */
    if ((u->status >> 20) & 1u) return 0;
    u->source_requested = 1;
    return ucsi_command(u, kUcsiSetSource, out, kUcsiSource);
}
/* A complete read answer. */""")

# 5) reset on a new connection
rep("""                u->data_host_requested = u->data_host_error = 0;""",
    """                u->data_host_requested = u->data_host_error = 0;
                u->source_requested = u->source_error = 0;""")

# 6) chain the request when the state machine goes idle at ready
rep("""            if (u->change_read) {u->change_read = 0; u->changes++; return ucsi_command(u, kUcsiAckChangeSent, out, kUcsiAckChange);}
            if (u->change_pending) {u->change_pending = 0; u->change_read = 1; return ucsi_command(u, kUcsiAskStatus, out, kUcsiStatus);}
            u->state = kUcsiReady; u->polling = 0;
            return 0;""",
    """            if (u->change_read) {u->change_read = 0; u->changes++; return ucsi_command(u, kUcsiAckChangeSent, out, kUcsiAckChange);}
            if (u->change_pending) {u->change_pending = 0; u->change_read = 1; return ucsi_command(u, kUcsiAskStatus, out, kUcsiStatus);}
            u->state = kUcsiReady; u->polling = 0;
            return ucsi_request_source(u, out);""")
rep("""            u->connect_change_latched = 0;
            if (u->change_pending) {u->change_pending = 0; u->change_read = 1; return ucsi_command(u, kUcsiAskStatus, out, kUcsiStatus);}
            u->state = kUcsiReady; u->polling = 0;
            return 0;""",
    """            u->connect_change_latched = 0;
            if (u->change_pending) {u->change_pending = 0; u->change_read = 1; return ucsi_command(u, kUcsiAskStatus, out, kUcsiStatus);}
            u->state = kUcsiReady; u->polling = 0;
            return ucsi_request_source(u, out);""")
rep("""    case kUcsiReady:
        if (u->change_pending) {u->change_pending = 0; u->change_read = 1; return ucsi_command(u, kUcsiAskStatus, out, kUcsiStatus);}
        return 0;""",
    """    case kUcsiReady:
        if (u->change_pending) {u->change_pending = 0; u->change_read = 1; return ucsi_command(u, kUcsiAskStatus, out, kUcsiStatus);}
        return ucsi_request_source(u, out);""")

# 7) the source command states, mirroring the data host ones
rep("""    case kUcsiAckDataHost:
        if (cci & kUcsiCciAckComplete) return ucsi_command(u, kUcsiAskStatus, out, kUcsiStatus);
        break;""",
    """    case kUcsiAckDataHost:
        if (cci & kUcsiCciAckComplete) return ucsi_command(u, kUcsiAskStatus, out, kUcsiStatus);
        break;
    case kUcsiSetSource:
        if (cci & (kUcsiCciCommandComplete | kUcsiCciError)) {
            if (cci & kUcsiCciError) {u->errors++; u->source_error = 1;}
            return ucsi_command(u, kUcsiAckSource, out, kUcsiAckCommand);
        }
        break;
    case kUcsiAckSource:
        if (cci & kUcsiCciAckComplete) {
            u->state = kUcsiReady; u->polling = 0;
            /* A UFP already means host data role. SET_UOR is only for MiPPS data-role requests. */
            return 0;
        }
        break;""")

# 8) keep polling after a command so the timer keeps driving the state machine
rep("""static inline uint32_t ucsi_command(struct QcomUcsi *u, int state, uint8_t *out, uint64_t control) {
    u->state = state; u->polls = 0; u->polling = 0;""",
    """static inline uint32_t ucsi_command(struct QcomUcsi *u, int state, uint8_t *out, uint64_t control) {
    u->state = state; u->polls = 0; u->polling = 1;""")

if s == orig:
    sys.exit('ucsi-source: nothing replaced')
open(p, 'w').write(s)
print('ucsi-source: patched %s' % p)
