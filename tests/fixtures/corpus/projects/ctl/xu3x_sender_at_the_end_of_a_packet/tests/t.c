#include "w.h"
int main(void)
{
    struct packet packet = {0};
    return packet_sign(&packet, "abcd", 0x4142) == 65536u + 0x4142 ? 0 : 1;
}
