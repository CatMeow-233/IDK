#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct packet packet;
    char sender[5] = {nondet_char(), nondet_char(), nondet_char(), nondet_char(), 0};
    uint16_t length = (uint16_t)nondet_uint();
    uint32_t found = packet_sign(&packet, sender, length);
    LEANC_REACH("signed");
    assert(found == 65536u + length);
    return 0;
}
