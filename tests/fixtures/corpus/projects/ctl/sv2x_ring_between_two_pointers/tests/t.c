#include "m.h"

int main(void)
{
    struct ring ring = {{0}, ring.cells + 1, ring.cells + 6};
    return ring_used(&ring) != 3;
}
