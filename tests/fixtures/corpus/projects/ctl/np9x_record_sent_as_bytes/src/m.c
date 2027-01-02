#include "m.h"
#include <string.h>
int message_read(const uint8_t *bytes, size_t size, struct message *out)
{
    struct message m;
    if (size < sizeof m) return -1;
    memcpy(&m, bytes, sizeof m);
    if (m.kind > 3 || m.length > 512) return -2;
    *out = m;
    return 0;
}
