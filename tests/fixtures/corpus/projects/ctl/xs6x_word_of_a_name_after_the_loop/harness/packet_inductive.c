#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "packet.h"

int main(void)
{
    size_t n = nondet_size_t();
    struct packet packet = {{0}, 80, 0};

    LEANC_ASSUME(n <= 100000);
    uint8_t *in = malloc(n);
    LEANC_ASSUME(in != NULL);
    packet_signed(&packet, in, n);
    LEANC_REACH("called");
    assert(packet.port == 80);
    free(in);
    return 0;
}
