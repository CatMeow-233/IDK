#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_packet packet = {{1, 2, 3, 4}, {0}, nondet_uint()};
    unsigned length = packet.length;
    w_clear(&packet);
    LEANC_REACH("cleared");
    assert(packet.key[0] == 0 && packet.key[3] == 0 && packet.length == length);
    return 0;
}
