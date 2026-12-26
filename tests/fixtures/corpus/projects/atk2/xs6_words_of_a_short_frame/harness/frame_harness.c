#include <assert.h>

#include "leanc.h"
#include "frame.h"

int main(void)
{
    struct packet packet = {{1, 2, 3, 4, 5, 6}, 80, nondet_uint()};
    uint32_t checksum = checksum_of(&packet);

    LEANC_REACH("called");
    assert(checksum == 0 || checksum == (0x04030201u ^ 0x00500605u));
    return 0;
}
