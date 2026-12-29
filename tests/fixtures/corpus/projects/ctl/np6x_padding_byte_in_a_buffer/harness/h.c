#include "leanc.h"
#include "m.h"
#include <assert.h>
int main(void)
{
    uint8_t bytes[sizeof(struct message)];
    uint8_t kind = nondet_uchar();
    uint32_t id = nondet_uint32_t();
    size_t n = message_write(bytes, sizeof bytes, kind, 7, id);
    LEANC_REACH("written");
    struct message got;
    assert(n == sizeof got && message_read(&got, bytes, n) == 0);
    assert(got.kind == kind && got.length == 7 && got.id == id);
    return 0;
}
