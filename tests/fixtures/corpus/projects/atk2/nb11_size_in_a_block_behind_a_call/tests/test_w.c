#include "w.h"
int main(void)
{
    uint32_t low = 0;
    if (w_store(0, &low) != 1 || low != 0) return 1;
    return w_store(4096, &low) != 4096 || low != 4096;
}
