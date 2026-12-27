#ifndef M_H
#define M_H

enum { RING_SIZE = 8 };

struct ring {
    short cells[RING_SIZE];
    short *head, *tail;
};

int ring_used(const struct ring *ring);

#endif
