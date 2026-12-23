#ifndef BYTE_RING_H
#define BYTE_RING_H

#include <stddef.h>
#include <stdint.h>

struct ring {
    uint8_t *buf;
    size_t cap;   /* power of two */
    size_t head;  /* total bytes written */
    size_t tail;  /* total bytes read */
};

static inline size_t ring_used(const struct ring *r)
{
    return r->head - r->tail;
}

void ring_init(struct ring *r, uint8_t *buf, size_t cap);
/* Copy up to len bytes in / out; return the number copied. */
size_t ring_write(struct ring *r, const void *data, size_t len);
size_t ring_read(struct ring *r, void *data, size_t len);

#endif
