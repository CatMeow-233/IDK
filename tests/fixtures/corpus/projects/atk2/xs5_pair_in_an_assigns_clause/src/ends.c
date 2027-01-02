#include "ends.h"

unsigned ends_of(struct ends *ends, const uint8_t *in, size_t n)
{
    struct pair *pair = (struct pair *)((unsigned char *)ends + 4);

    ends->sum = 0;
    for (size_t i = 0; i < n; i++) {
        pair->last = in[i];
        pair->count = pair->count + 1;
    }
    return (unsigned)(ends->sum >> 32);
}
