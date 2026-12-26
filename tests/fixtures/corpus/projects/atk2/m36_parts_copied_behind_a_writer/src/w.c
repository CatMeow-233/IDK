#include "w.h"
int w_pack(struct w_packet *packet, const char *one, size_t first, const char *two, size_t second)
{
    struct w_writer to = {packet->body, packet->body + sizeof packet->body};
    if (!w_put(&to, one, first) || !w_put(&to, two, second)) {
        return 0;
    }
    packet->used = first + second;
    return 1;
}
