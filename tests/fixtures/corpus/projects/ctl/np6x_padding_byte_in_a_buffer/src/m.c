#include "m.h"
#include <string.h>
size_t message_write(uint8_t *out, size_t size, uint8_t kind, uint16_t length, uint32_t id)
{
    struct message m = { kind, length, id };
    if (size < sizeof m) return 0;
    memcpy(out, &m, sizeof m);
    return sizeof m;
}
int message_read(struct message *out, const uint8_t *in, size_t size)
{
    if (size < sizeof *out) return -1;
    memcpy(out, in, sizeof *out);
    return 0;
}
