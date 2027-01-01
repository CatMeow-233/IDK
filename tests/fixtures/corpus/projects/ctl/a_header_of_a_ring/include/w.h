#ifndef W_H
#define W_H
#include <linux/virtio_ring.h>
int w_due(unsigned short event, unsigned short next, unsigned short old);
#endif
