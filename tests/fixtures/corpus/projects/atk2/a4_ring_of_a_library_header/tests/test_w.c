#include "w.h"
int main(void)
{
    _Alignas(W_ALIGNMENT) unsigned char ring[256];
    return w_used(ring) != 80;
}
