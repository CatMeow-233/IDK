#include "m.h"

int main(void)
{
    static struct packet packet = {.used = HEADER_BYTES, .u.header = {1, 4, 5, 0, 0}};
    return packet_forward(&packet, 0) != 0 || packet.u.header.hops != 3;
}
