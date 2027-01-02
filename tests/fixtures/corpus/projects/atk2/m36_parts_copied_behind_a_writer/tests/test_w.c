#include "w.h"
#include <string.h>
int main(void)
{
    struct w_packet packet = {1, {0}, {0}, 0};
    return !w_pack(&packet, "ab", 2, "cd", 2) || memcmp(packet.body, "abcd", 4) != 0;
}
