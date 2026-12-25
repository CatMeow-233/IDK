#include "w.h"
#include <string.h>
void w_clear(struct w_packet *packet)
{
    unsigned char *key = packet->key;
    packet->seen[0] = 1;
    memset(key, 0, sizeof key);
}
