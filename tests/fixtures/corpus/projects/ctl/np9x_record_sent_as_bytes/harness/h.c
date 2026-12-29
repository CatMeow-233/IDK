#include "leanc.h"
#include "m.h"
#include <assert.h>
#include <string.h>
unsigned short nondet_ushort(void);
int main(void)
{
    struct message sent = { .kind = nondet_uchar(), .length = (uint16_t)nondet_ushort(), .id = nondet_uint32_t() };
    uint8_t bytes[sizeof(struct message)];
    memcpy(bytes, &sent, sizeof sent);
    struct message got = { 0 };
    int r = message_read(bytes, sizeof bytes, &got);
    LEANC_REACH("read");
    if (r == 0) {
        LEANC_REACH("accepted");
        assert(got.kind == sent.kind && got.length == sent.length && got.id == sent.id);
    }
    return 0;
}
