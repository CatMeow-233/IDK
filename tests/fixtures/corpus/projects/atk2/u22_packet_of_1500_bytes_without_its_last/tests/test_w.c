#include "w.h"

int main(void)
{
    static struct packet packet;
    const uint8_t data[3] = {1u, 2u, 3u};
    return w_build(&packet, data, 3u) == 0 && packet.body[2] == 3u && packet.sum == 9u ? 0 : 1;
}
