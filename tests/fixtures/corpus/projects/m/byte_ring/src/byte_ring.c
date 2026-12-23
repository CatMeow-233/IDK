#include "byte_ring.h"

#include <assert.h>
#include <string.h>

#define MIN(a, b) ((a) < (b) ? (a) : (b))

void ring_init(struct ring *r, uint8_t *buf, size_t cap)
{
    assert(cap != 0 && (cap & (cap - 1)) == 0);
    *r = (struct ring){.buf = buf, .cap = cap};
}

size_t ring_write(struct ring *r, const void *data, size_t len)
{
    const uint8_t *src = data;
    size_t n = MIN(len, r->cap - ring_used(r));
    size_t pos = r->head & (r->cap - 1);
    size_t first = MIN(n, r->cap - pos);

    memcpy(r->buf + pos, src, first);
    memcpy(r->buf, src + first, n - first);
    r->head += n;
    return n;
}

size_t ring_read(struct ring *r, void *data, size_t len)
{
    uint8_t *dst = data;
    size_t n = MIN(len, ring_used(r));
    size_t pos = r->tail & (r->cap - 1);
    size_t first = MIN(n, r->cap - pos);

    memcpy(dst, r->buf + pos, first);
    memcpy(dst + first, r->buf, n - first);
    r->tail += n;
    return n;
}
