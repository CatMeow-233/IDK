#include <assert.h>

#include "leanc.h"
#include "packet.h"

#include <string.h>

uint16_t nondet_ushort(void);

int main(void)
{
    struct packet packet = {0, {0}};
    struct header header = {nondet_uchar(), nondet_uint(), nondet_ushort()}, read;
    uint32_t value = nondet_uint(), last;

    packet_write(&packet, &header, value);
    memcpy(&read, packet.bytes, sizeof read);
    memcpy(&last, packet.bytes + sizeof read, sizeof last);
    LEANC_REACH("called");
    assert(read.kind == header.kind && read.sequence == header.sequence && read.port == (header.port ^ 1u));
    assert(last == value && packet.length == 11);
    return 0;
}
