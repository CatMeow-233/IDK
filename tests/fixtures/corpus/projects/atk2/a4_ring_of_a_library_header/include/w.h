#ifndef W_H
#define W_H
#include <linux/virtio_ring.h>
#define W_ENTRIES 4
#define W_ALIGNMENT 16
unsigned w_used(unsigned char *ring);
#endif
