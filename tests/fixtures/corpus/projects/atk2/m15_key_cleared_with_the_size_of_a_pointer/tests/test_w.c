#include "w.h"
int main(void)
{
    struct w_packet packet = {{1, 2, 3, 4}, {0}, 5};
    w_clear(&packet);
    return packet.key[0];
}
